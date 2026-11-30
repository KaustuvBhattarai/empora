"""
HR data import jobs (docs/rigo-parity EV-1): Rigo's three steps, Upload, Verify, Import.

1. upload(): the sheet (CSV or .xlsx, up to 5 MB) is read, its headers matched to the kind's columns, and every row
   checked against Empora's rules. The job keeps each row with its issues (PAN and bank account encrypted); the file
   itself is not kept. One job per kind can be open; a second upload is refused until it is imported or cancelled.
2. get_job(): Total, OK and Issues, and the rows, all or only the OK ones or only those with issues.
3. apply(): the rows are checked again (what changed since the upload counts) and the valid ones written (the pay
   import takes all rows or none). Where a second approval is needed (maker-checker, or pay already locked), the
   uploader's apply sends the job for approval and another user applies it. cancel() ends an open job.

Every step is audited; applied rows are audited by what they write (employee, salary assignment).
"""
from __future__ import annotations

import hashlib
import json

from django.db import IntegrityError, transaction
from django.db.models import F
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module, has_role
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.safeguards import no_one_else
from empora.core.validation import parse_uuid
from empora.db.models import ImportJob, ImportRow
from empora.files.store import clean_filename
from empora.notifications.service import notify, user_ids_with_role

from .base import Checked, Kind, checked_rows
from .address import AddressKind
from .basic import BasicKind
from .pay import PayKind, csv_text
from .sheets import match_headers, raw_rows, read_table
from .family import FamilyKind
from .records import EducationKind, ReferenceKind, TrainingKind
from .history import GradeHistoryKind, LevelHistoryKind, StatusHistoryKind, TransferHistoryKind
from .pay_history import PayHistoryKind
from .structure import BranchKind, DepartmentKind, JobTitleKind, LevelKind
from .updates import AccountsKind, SelectiveKind
from .xlsx import SheetError, write_xlsx

# In Rigo's order (HR Data Import): employees, then history, then structure.
KINDS: dict[str, Kind] = {k.key: k for k in (
    BasicKind(), AccountsKind(), PayKind(), SelectiveKind(), AddressKind(),
    TransferHistoryKind(), StatusHistoryKind(), LevelHistoryKind(), GradeHistoryKind(), PayHistoryKind(), FamilyKind(),
    EducationKind(), TrainingKind(), ReferenceKind(),
    BranchKind(), DepartmentKind(), LevelKind(), JobTitleKind(),
)}
OPEN = (ImportJob.Status.UPLOADED, ImportJob.Status.VERIFIED, ImportJob.Status.SUBMITTED)
MAX_BYTES = 5 * 1024 * 1024
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
JOB_FIELDS = ('id', 'company_id', 'kind', 'status', 'options', 'filename', 'file_bytes', 'notes', 'total', 'ok', 'unchanged',
              'issues', 'applied', 'created_by_id', 'created_at', 'submitted_at', 'decided_by_id', 'applied_at', 'cancelled_at')
# Who uploaded and who decided, read with the job (a join, so no separate read of accounts).
JOB_NAMES = {'created_by_name': F('created_by__name'), 'decided_by_name': F('decided_by__name')}


def kind_of(key: str) -> Kind:
    k = KINDS.get(str(key or ''))
    if not k:
        raise NotFoundError('unknown import kind')
    return k


def resolve(key: str, raw: dict) -> tuple[Kind, dict]:
    """Rigo's Selective "Fixed Income" is the pay import with the chosen heads."""
    if key == 'selective' and (raw or {}).get('category') == 'fixed_income':
        rest = {k: v for k, v in raw.items() if k != 'category'}
        return KINDS['pay'], {**rest, 'heads': raw.get('fields') or raw.get('heads') or []}
    return kind_of(key), dict(raw or {})


def _require_any(user: AuthUser) -> None:
    if not (has_role(user, 'hr') or has_module(user, 'payroll')):
        raise ForbiddenError('requires role hr or payroll_admin')


def _aad(job_id, row: int) -> str:
    return f'import_row:{job_id}:{row}'


# ---------------------------------------------------------------- reading jobs

def _job_out(j: dict, user: AuthUser) -> dict:
    kind = KINDS[j['kind']]
    maker = str(j['created_by_id']) if j['created_by_id'] else None
    open_ = j['status'] in OPEN
    return {
        'id': str(j['id']), 'kind': j['kind'], 'kindLabel': kind.label, 'status': j['status'],
        'statusLabel': ImportJob.Status(j['status']).label, 'options': j['options'], 'optionText': kind.option_text(j['options']),
        'filename': j['filename'], 'fileBytes': j['file_bytes'], 'notes': j['notes'] or [],
        'total': j['total'], 'ok': j['ok'], 'unchanged': j['unchanged'], 'issues': j['issues'], 'applied': j['applied'],
        'partial': kind.partial, 'createdBy': {'id': maker, 'name': j['created_by_name']} if maker else None,
        'createdAt': j['created_at'], 'submittedAt': j['submitted_at'],
        'decidedBy': {'id': str(j['decided_by_id']), 'name': j['decided_by_name']} if j['decided_by_id'] else None,
        'appliedAt': j['applied_at'], 'cancelledAt': j['cancelled_at'],
        'mine': maker == str(user.id),
        'canApply': open_ and not (j['status'] == ImportJob.Status.SUBMITTED and maker == str(user.id)),
        'canCancel': open_,
        'columns': kind.display_columns(j['options']),
    }


def _job(user: AuthUser, id_: str, *, lock: bool = False) -> dict:
    jid = parse_uuid(str(id_))
    qs = ImportJob.objects.for_company(company_id_of(user)).filter(pk=jid)
    if lock:
        qs = qs.select_for_update(of=('self',))
    j = qs.values(*JOB_FIELDS, **JOB_NAMES).first()
    if not j:
        raise NotFoundError('import not found')
    kind_of(j['kind']).require(user)
    return j


ROW_FILTERS = {'all': None, 'ok': ('ok', 'applied'), 'issues': ('issue', 'skipped'), 'unchanged': ('unchanged',)}


def get_job(user: AuthUser, id_: str, rows: str = 'all') -> dict:
    j = _job(user, id_)
    if rows not in ROW_FILTERS:
        raise BadRequestError('rows must be all, ok, issues or unchanged')
    qs = ImportRow.objects.for_company(company_id_of(user)).filter(job_id=j['id'])
    if ROW_FILTERS[rows]:
        qs = qs.filter(status__in=ROW_FILTERS[rows])
    out = [{'row': r['row_no'], 'status': r['status'], 'statusLabel': ImportRow.Status(r['status']).label,
            'display': (r['data'] or {}).get('display') or {}, 'issues': r['issues'], 'warnings': r['warnings'],
            'changes': r['changes'], 'employeeId': str(r['employee_id']) if r['employee_id'] else None}
           for r in qs.order_by('row_no').values('row_no', 'status', 'data', 'issues', 'warnings', 'changes', 'employee_id')]
    return {'job': _job_out(j, user), 'rows': out}


def list_kinds(user: AuthUser) -> dict:
    _require_any(user)
    cid = company_id_of(user)
    open_jobs = {j['kind']: j for j in ImportJob.objects.for_company(cid).filter(status__in=OPEN)
                 .values(*JOB_FIELDS, **JOB_NAMES)}
    return {'kinds': [{'key': k.key, 'label': k.label, 'description': k.description, 'partial': k.partial, 'group': k.group,
                       'openJob': _job_out(open_jobs[k.key], user) if k.key in open_jobs else None}
                      for k in KINDS.values() if k.allowed(user)]}


def list_jobs(user: AuthUser, kind: str | None = None) -> dict:
    _require_any(user)
    allowed = [k.key for k in KINDS.values() if k.allowed(user)]
    if kind:
        kind_of(kind).require(user)
        allowed = [kind]
    rows = list(ImportJob.objects.for_company(company_id_of(user)).filter(kind__in=allowed).order_by('-created_at')
                .values(*JOB_FIELDS, **JOB_NAMES)[:30])
    return {'jobs': [_job_out(j, user) for j in rows]}


# ---------------------------------------------------------------- templates

def template(user: AuthUser, key: str, query: dict) -> tuple[str, bytes, str]:
    """(filename, bytes, content type) of a kind's template: .xlsx with the instructions and the lookup sheets, or the
    data sheet alone as CSV (?format=csv). Templates listing people (and their pay) are audited as exports."""
    kind, raw = resolve(key, query)
    kind.require(user)
    options = kind.parse_options(company_id_of(user), raw)
    sheets = kind.template(user, options)
    people = max(len(sheets[0].rows) - 1, 0)
    if kind.key != 'basic':
        with transaction.atomic():
            audit('export', 'import_template', actor_id=user.id, after={'kind': kind.key, 'rows': people, 'options': options})
    if query.get('format') == 'csv':
        return f'{kind.key}-import.csv', csv_text(sheets[0].rows).encode('utf-8-sig'), 'text/csv; charset=utf-8'
    return f'{kind.key}-import.xlsx', write_xlsx(sheets), XLSX


# ---------------------------------------------------------------- upload, check, apply

def read_rows(kind: Kind, company_id: str, options: dict, filename: str, data: bytes) -> tuple[list[Checked], list[str]]:
    """The sheet's data rows, ready for kind.check, and the notes about it (columns not imported)."""
    try:
        table = read_table(filename, data, kind.sheet)
        cols = kind.columns(company_id, options)
        mapping = match_headers(table.header, cols, kind.extra_header(company_id, options))
        raws = raw_rows(table, mapping)
    except SheetError as e:
        raise BadRequestError(str(e))
    keys = {c.key for c in mapping.columns.values()}
    missing = [c.label for c in cols if c.required and not c.info and c.key not in keys]
    if kind.key == 'basic' and 'name' not in keys and not {'first_name', 'last_name'} & keys:
        missing.append('Name (or First name and Last name)')
    if missing:
        raise BadRequestError(f"the sheet has no {', '.join(missing)} column{'s' if len(missing) > 1 else ''}; download the "
                              'template to see the columns')
    if not raws:
        raise BadRequestError('the sheet has no data rows')
    notes = []
    if mapping.unknown:
        notes.append('Not imported (Empora has no such column): ' + ', '.join(f'"{h}"' for h in mapping.unknown))
    return checked_rows(raws, kind.secret_keys()), notes


def _row_models(job_id, rows: list[Checked]) -> list[ImportRow]:
    c = field_cipher()
    return [ImportRow(job_id=job_id, row_no=r.row, status=r.status, employee_id=r.employee_id,
                      data={'raw': r.raw, 'num': r.num, 'date1904': r.date1904, 'display': r.display},
                      secret_enc=(c.encrypt(json.dumps(r.secrets, ensure_ascii=False), _aad(job_id, r.row)) if r.secrets else None),
                      issues=r.issues, warnings=r.warnings, changes=r.changes) for r in rows]


def _counts(rows: list[Checked]) -> dict:
    return {'total': len(rows), 'ok': sum(r.status == 'ok' for r in rows), 'unchanged': sum(r.status == 'unchanged' for r in rows),
            'issues': sum(r.status == 'issue' for r in rows)}


def upload(user: AuthUser, key: str, options_raw: dict, f) -> dict:
    kind, raw = resolve(key, options_raw)
    kind.require(user)
    cid = company_id_of(user)
    options = kind.parse_options(cid, raw)
    if f is None:
        raise BadRequestError('attach the sheet as "file"')
    data = f.read(MAX_BYTES + 1)
    if not data:
        raise BadRequestError('The file is empty.')
    if len(data) > MAX_BYTES:
        raise BadRequestError('The file is larger than 5 MB. Split it into smaller files.')
    filename = clean_filename(getattr(f, 'name', None) or 'sheet')
    rows, notes = read_rows(kind, cid, options, filename, data)
    kind.check(user, rows, options)
    counts = _counts(rows)
    with transaction.atomic():
        try:
            with transaction.atomic():
                job = ImportJob.objects.create(company_id=cid, kind=kind.key, status=ImportJob.Status.VERIFIED, options=options,
                                               filename=filename, file_bytes=len(data), file_sha256=hashlib.sha256(data).hexdigest(),
                                               notes=notes, created_by_id=user.id, **counts)
        except IntegrityError:
            raise ConflictError(_open_message(cid, kind))
        ImportRow.objects.bulk_create(_row_models(job.pk, rows))
        audit('upload', 'import_job', actor_id=user.id, row_id=str(job.pk),
              after={'kind': kind.key, 'filename': filename, 'options': options, **counts})
    return get_job(user, str(job.pk))


def _open_message(company_id: str, kind: Kind) -> str:
    j = (ImportJob.objects.for_company(company_id).filter(kind=kind.key, status__in=OPEN)
         .values('created_at', by=F('created_by__name')).first())
    who = f" by {j['by']}" if j and j['by'] else ''
    return (f'an import of {kind.label.lower()} is already in progress{who}: open it to import or cancel it before uploading '
            'another sheet')


def _reload(job: dict) -> tuple[list[Checked], list[ImportRow]]:
    c = field_cipher()
    stored = list(ImportRow.objects.for_company(job['company_id']).filter(job_id=job['id']).order_by('row_no'))
    rows = []
    for s in stored:
        d = s.data or {}
        secrets = json.loads(c.decrypt(bytes(s.secret_enc), _aad(job['id'], s.row_no))) if s.secret_enc else {}
        rows.append(Checked(row=s.row_no, raw=dict(d.get('raw') or {}), num=list(d.get('num') or []), secrets=secrets,
                            date1904=bool(d.get('date1904'))))
    return rows, stored


def _save_rows(stored: list[ImportRow], rows: list[Checked], *, applied: bool = False) -> None:
    for s, r in zip(stored, rows):
        status = r.status
        if applied:
            status = 'applied' if (status == 'ok' and r.employee_id) else 'skipped' if status in ('ok', 'issue') else status
            if s.status == 'unchanged' or r.status == 'unchanged':
                status = 'unchanged'
        s.status, s.issues, s.warnings, s.changes = status, r.issues, r.warnings, r.changes
        s.employee_id = r.employee_id
        s.data = {**(s.data or {}), 'display': r.display or (s.data or {}).get('display') or {}}
        if applied:
            s.secret_enc = None
            if status == 'applied':
                s.applied_at = Now()
    ImportRow.objects.bulk_update(stored, ['status', 'issues', 'warnings', 'changes', 'employee_id', 'data', 'secret_enc',
                                           'applied_at'])


def _approvers(company_id: str, kind: Kind, maker: str) -> list[str]:
    roles = ('hr', 'payroll_admin') if kind.key == 'pay' else ('hr',)
    ids = {u for r in roles for u in user_ids_with_role(company_id, r)}
    return sorted(u for u in ids if u != str(maker))


def apply(user: AuthUser, id_: str) -> dict:
    """Import the job's valid rows (or, where a second approval is needed and the caller uploaded it, send it for that
    approval). The rows are checked again first; for the pay import one row with an issue stops the whole batch."""
    blocked = None
    with transaction.atomic():
        j = _job(user, id_, lock=True)
        kind = KINDS[j['kind']]
        if j['status'] not in OPEN:
            raise ConflictError(f"this import is {ImportJob.Status(j['status']).label.lower()}")
        cid = str(j['company_id'])
        options = j['options']
        rows, stored = _reload(j)
        kind.check(user, rows, options)
        counts = _counts(rows)
        _save_rows(stored, rows)
        ImportJob.objects.for_company(cid).filter(pk=j['id']).update(**counts, updated_at=Now())
        maker = str(j['created_by_id']) if j['created_by_id'] else None
        if not kind.partial and counts['issues']:
            n = counts['issues']
            blocked = (f"{n} {'row has an issue' if n == 1 else 'rows have issues'}; {kind.label.lower()} is imported all rows "
                       'or none: correct the sheet and upload it again (cancel this import first)')
        elif not counts['ok']:
            blocked = 'nothing to import: every row has an issue or changes nothing'
        else:
            reason = kind.second_approval(cid, rows, options)
            if reason and maker == str(user.id):
                if j['status'] == ImportJob.Status.SUBMITTED:
                    raise ForbiddenError(f'you uploaded this import, and {reason}: another user must approve it')
                approvers = _approvers(cid, kind, maker)
                if not approvers:
                    raise ConflictError(no_one_else('makerChecker', 'approve this import'))
                ImportJob.objects.for_company(cid).filter(pk=j['id']).update(status=ImportJob.Status.SUBMITTED,
                                                                             submitted_at=Now(), updated_at=Now())
                audit('submit', 'import_job', actor_id=user.id, row_id=str(j['id']), after={'kind': kind.key, 'why': reason, **counts})
                for uid in approvers:
                    notify(company_id=cid, user_id=uid, template='imports.approval', title='Import waiting for your approval',
                           body=f"{user.name or 'An HR user'} uploaded {kind.label.lower()} ({counts['ok']} "
                                f"{'row' if counts['ok'] == 1 else 'rows'}) and {reason}: open it to check and import it.",
                           payload={'jobId': str(j['id']), 'kind': kind.key})
            else:
                job = {'id': str(j['id']), 'createdBy': maker}
                kind.apply(user, job, rows, options)
                _save_rows(stored, rows, applied=True)
                applied = ImportRow.objects.for_company(cid).filter(job_id=j['id'], status='applied').count()
                skipped = ImportRow.objects.for_company(cid).filter(job_id=j['id'], status='skipped').count()
                ImportJob.objects.for_company(cid).filter(pk=j['id']).update(
                    status=ImportJob.Status.IMPORTED, applied=applied, applied_at=Now(),
                    decided_by_id=user.id if maker != str(user.id) else None, updated_at=Now())
                audit('import', 'import_job', actor_id=user.id, row_id=str(j['id']),
                      after={'kind': kind.key, 'applied': applied, 'skipped': skipped, 'unchanged': counts['unchanged'],
                             **({'approvedFor': maker, 'why': reason} if reason else {})})
                if maker and maker != str(user.id):
                    notify(company_id=cid, user_id=maker, template='imports.applied', title='Import done',
                           body=f'{user.name or "Another user"} imported your {kind.label.lower()} sheet: {applied} '
                                f"{'row' if applied == 1 else 'rows'}.", payload={'jobId': str(j['id']), 'kind': kind.key})
    if blocked:
        raise ConflictError(blocked)
    return get_job(user, id_)


def cancel(user: AuthUser, id_: str) -> dict:
    with transaction.atomic():
        j = _job(user, id_, lock=True)
        if j['status'] not in OPEN:
            raise ConflictError(f"this import is {ImportJob.Status(j['status']).label.lower()}")
        cid = str(j['company_id'])
        ImportJob.objects.for_company(cid).filter(pk=j['id']).update(status=ImportJob.Status.CANCELLED, cancelled_at=Now(),
                                                                     decided_by_id=user.id, updated_at=Now())
        ImportRow.objects.for_company(cid).filter(job_id=j['id']).update(secret_enc=None)
        audit('cancel', 'import_job', actor_id=user.id, row_id=str(j['id']), after={'kind': j['kind']})
    return get_job(user, id_)


def check_only(user: AuthUser, key: str, options_raw: dict, filename: str, data: bytes) -> tuple[Kind, dict, list[Checked], list[str]]:
    """Read and check a sheet without keeping a job (the older CSV endpoints' dry run)."""
    kind, raw = resolve(key, options_raw)
    kind.require(user)
    cid = company_id_of(user)
    options = kind.parse_options(cid, raw)
    rows, notes = read_rows(kind, cid, options, filename, data)
    kind.check(user, rows, options)
    return kind, options, rows, notes


def selective_fields(user: AuthUser, category: str) -> dict:
    from .pay import _components
    from .updates import selective_fields as fields
    if category == 'fixed_income':
        KINDS['pay'].require(user)
        comps = _components(company_id_of(user))
        return {'fields': [{'key': c['code'], 'label': c['name_en'] or c['code']}
                           for c in sorted(comps.values(), key=lambda c: (c['sort_order'], c['code']))
                           if c['active'] and not c['formula'] and c['type'] in ('earning', 'deduction')]}
    KINDS['selective'].require(user)
    return {'fields': fields(category)}


# ---------------------------------------------------------------- the payroll CSV endpoints (docs/rigo-parity PS-7)

def _report(counts: dict, notes: list, rows: list[dict]) -> dict:
    """Each row's result for the CSV API: the counts, the errors by row number, and each row's changes."""
    return {**counts, 'notes': notes, 'errors': [{'row': r['row'], 'message': m} for r in rows for m in r['issues']],
            'rows': rows}


def _row_report(r: Checked) -> dict:
    return {'row': r.row, 'status': r.status, 'employeeCode': r.display.get('emp_code'), 'name': r.display.get('name'),
            'changes': r.changes, 'warnings': r.warnings, 'issues': r.issues}


def import_pay_csv(user: AuthUser, text: str | None, query: dict) -> tuple[int, dict]:
    """POST /payroll/assignments/import: the pay import (employee code, structure, from date, wage basis and rate, one
    column per head) as a CSV body. ?dryRun=true checks only and keeps nothing. Otherwise the sheet becomes an import job
    applied at once: imported (200), or sent for its one second approval (202 with the job). One row with an issue
    stops the whole batch: 400 with every row's result, and no job is kept."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    KINDS['pay'].require(user)
    if not text:
        raise BadRequestError('send the CSV as a text/csv body or {"csv": "..."}')
    options = {k: query[k] for k in ('dateSystem', 'reason') if query.get(k)}
    data = text.encode('utf-8')
    if str(query.get('dryRun', '')).lower() in ('1', 'true', 'yes'):
        _, _, rows, notes = check_only(user, 'pay', options, 'pay.csv', data)
        report = _report(_counts(rows), notes, [_row_report(r) for r in rows])
        return (400 if report['issues'] else 200), {'dryRun': True, **report}
    job = upload(user, 'pay', options, SimpleUploadedFile('pay.csv', data, 'text/csv'))
    j = job['job']
    if j['issues'] or not j['ok']:
        rows = [{'row': r['row'], 'status': r['status'], 'employeeCode': r['display'].get('emp_code'),
                 'name': r['display'].get('name'), 'changes': r['changes'], 'warnings': r['warnings'], 'issues': r['issues']}
                for r in job['rows']]
        report = _report({k: j[k] for k in ('total', 'ok', 'unchanged', 'issues')}, j['notes'], rows)
        cancel(user, j['id'])
        if not j['issues']:       # every row is what is on file
            return 200, {'dryRun': False, 'message': 'No changes', **report}
        return 400, {'dryRun': False, **report}
    out = apply(user, j['id'])
    return (202 if out['job']['status'] == ImportJob.Status.SUBMITTED else 200), out


def export_pay_csv(user: AuthUser, query: dict) -> tuple[str, bytes]:
    """GET /payroll/assignments.csv: the current amounts in the layout the import takes (the pay template's data sheet)."""
    _, body, _ = template(user, 'pay', {**query, 'format': 'csv'})
    return 'salaries.csv', body
