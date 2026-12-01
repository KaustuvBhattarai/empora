"""
Mass events (EV-16), as RigoHR's Mass Events: one career event, a position change or a transfer, for many employees at
once. HR picks the event, its reason and the effective date, adds the employees row by row (each with the event's new
values, a note and a document) or from a CSV file, and saves the batch as a draft (RigoHR's Drafts) or submits it.

Submitting checks every row as a single event is checked and refuses the batch with a message on each row that cannot
go: someone who has left, someone with a career change already waiting, the HR user's own record, a missing value.
With people.policy.makerChecker on, the batch is one approval request (object type 'career_batch') that a different HR
user decides, never one of the people in it; approving it records every row through career.record_career_event against
the approver, applied on the effective date (at once when it is due, otherwise by the daily job). With maker-checker
off it is applied when submitted. A submitted batch's rows are in the events register (EV-9) as Waiting, Declined or
Cancelled; applied rows are listed there as the events they became.
"""
from __future__ import annotations

import csv
import io

from django.db import transaction
from django.db.models import Count, F
from django.db.models.functions import Now
from django.http import HttpResponse
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role, is_self
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, HttpError, NotFoundError, ValidationError
from empora.core.safeguards import no_one_else
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Branch, CareerBatch, CareerBatchRow, CareerEvent, Designation, Employee, OrgUnit,
                              ProfileChangeRequest, WorkerCategory)
from empora.notifications.service import notify, user_ids_with_role

from . import career as career_mod
from .events import CATEGORIES, CATEGORY_OF
from .serializers import EMPLOYMENT_TYPES, CareerDetailsIn, StrictSerializer, choice, iso_date, opt_text

OBJECT_TYPE = 'career_batch'
LABEL = 'Mass event'
Status = CareerBatch.Status
Kind = CareerEvent.Kind
# RigoHR's Mass Events offer two categories: Position Change and Transfer.
MASS_CATEGORIES = ('position', 'transfer')
MASS_KINDS = tuple(str(k) for c in MASS_CATEGORIES for k in CATEGORIES[c][1])
MAX_ROWS = 500
STATUS_LABEL = {Status.DRAFT: 'Draft', Status.PENDING: 'Waiting for approval', Status.APPLIED: 'Applied',
                Status.DECLINED: 'Declined', Status.CANCELLED: 'Cancelled'}
EMPLOYMENT_LABEL = career_mod.EMPLOYMENT

# The CSV columns of each event after the employee code (and before the note), and the detail each one fills.
CSV_FIELDS = {
    'promotion': (('Designation', 'designationId'), ('Grade', 'grade')),
    'designation_change': (('Designation', 'designationId'),),
    'grade_change': (('Grade', 'grade'),),
    'employment_type_change': (('Employment type', 'employmentType'),),
    'confirmation': (),
    'transfer': (('Branch', 'branchId'), ('Department', 'orgUnitId'), ('Manager code', 'managerId')),
    'manager_change': (('Manager code', 'managerId'),),
    # Rigo's single-change events (AD-13).
    'level_change': (('Level', 'jobLevel'),),
    'functional_title_change': (('Functional title', 'functionalTitle'),),
    'status_change': (('Job status', 'workerCategoryId'),),
    'unit_transfer': (('Unit', 'businessUnit'),),
    'location_transfer': (('Location', 'workLocation'),),
}
# The longest text each typed CSV value may be (the event form's limits).
_TEXT_MAX = {'grade': 40, 'jobLevel': 80, 'functionalTitle': 120, 'businessUnit': 120, 'workLocation': 120}


class BatchRowIn(StrictSerializer):
    employeeId = serializers.UUIDField()
    details = CareerDetailsIn(default=dict)
    note = opt_text(1000)
    fileId = serializers.UUIDField(required=False, allow_null=True)


class BatchIn(StrictSerializer):
    kind = choice(MASS_KINDS)
    # The reason, from the events and reasons catalogue when it has reasons for the event (AD-13): by id or its text.
    reasonId = serializers.UUIDField(required=False, allow_null=True)
    reason = opt_text(500)
    effectiveDate = iso_date()
    rows = BatchRowIn(many=True, required=False)


class CsvIn(serializers.Serializer):
    csv = serializers.CharField(max_length=2_000_000, trim_whitespace=False)


class CancelIn(serializers.Serializer):
    note = opt_text(500)


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def kinds() -> list[dict]:
    """The events a mass event offers, with their category (RigoHR: Position Change, Transfer)."""
    return [{'value': k, 'label': Kind(k).label, 'category': CATEGORY_OF[k], 'categoryLabel': CATEGORIES[CATEGORY_OF[k]][0]}
            for k in MASS_KINDS]


def _batch(cid: str, id_, *, lock: bool = False) -> CareerBatch:
    if not isinstance(id_, str) or not id_:
        raise NotFoundError('mass event not found')
    qs = CareerBatch.objects.for_company(cid)
    if lock:
        qs = qs.select_for_update()
    b = qs.filter(pk=parse_uuid(str(id_))).first()
    if b is None:
        raise NotFoundError('mass event not found')
    return b


def _rows_of(cid: str, batch_id) -> list[dict]:
    return list(CareerBatchRow.objects.for_company(cid).filter(batch_id=batch_id).order_by('id').values(
        'id', 'employee_id', 'details', 'note', 'file_id', 'event_id'))


# ---------------------------------------------------------------- reading

def _out(b: dict, rows: list[dict] | None = None, count: int | None = None) -> dict:
    kind = b['kind']
    out = {'id': str(b['id']), 'kind': kind, 'kindLabel': Kind(kind).label if kind in Kind.values else kind,
           'category': CATEGORY_OF.get(kind), 'categoryLabel': CATEGORIES.get(CATEGORY_OF.get(kind), ('',))[0] or None,
           'reason': b['reason'] or None, 'effectiveDate': b['effective_date'], 'status': b['status'],
           'statusLabel': STATUS_LABEL.get(b['status'], b['status']), 'createdBy': b['created_by_name'],
           'createdAt': b['created_at'], 'updatedAt': b['updated_at'], 'submittedBy': b['submitted_by_name'],
           'submittedById': str(b['submitted_by_id']) if b['submitted_by_id'] else None, 'submittedAt': b['submitted_at'],
           'decidedBy': b['decided_by_name'], 'decidedAt': b['decided_at'], 'decisionReason': b['decision_reason']}
    if count is not None:
        out['employees'] = count
    if rows is not None:
        out['rows'] = rows
        out['employees'] = len(rows)
    return out


_BATCH_FIELDS = ('id', 'kind', 'reason', 'effective_date', 'status', 'created_at', 'updated_at', 'submitted_by_id',
                 'submitted_at', 'decided_at', 'decision_reason')
_BATCH_NAMES = {'created_by_name': F('created_by__name'), 'submitted_by_name': F('submitted_by__name'),
                'decided_by_name': F('decided_by__name')}


def list_batches(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/career-batches?status=: mass events, newest first (drafts are RigoHR's Drafts tab)."""
    _hr(user)
    cid = company_id_of(user)
    status = (query or {}).get('status')
    qs = CareerBatch.objects.for_company(cid)
    if status:
        if status not in Status.values:
            raise BadRequestError(f"status must be one of {', '.join(Status.values)}")
        qs = qs.filter(status=status)
    rows = list(qs.annotate(n=Count('rows')).order_by('-updated_at', '-id').values(*_BATCH_FIELDS, 'n', **_BATCH_NAMES)[:200])
    from .service import people_policy
    return {'batches': [_out(r, count=r['n']) for r in rows], 'kinds': kinds(),
            'makerChecker': bool(people_policy(cid)['makerChecker'])}


def _row_out(cid: str, rows: list[dict]) -> list[dict]:
    people = {r['id']: r for r in Employee.objects.for_company(cid).filter(pk__in={r['employee_id'] for r in rows})
              .values('id', 'name_en', 'emp_code', 'status')}
    from empora.db.models import StoredFile
    files = {r['id']: r['filename'] for r in StoredFile.objects.for_company(cid).filter(
        pk__in=[r['file_id'] for r in rows if r['file_id']]).values('id', 'filename')}
    events = {r['id']: r['status'] for r in CareerEvent.objects.for_company(cid).filter(
        pk__in=[r['event_id'] for r in rows if r['event_id']]).values('id', 'status')}
    names: dict = {}
    out = []
    for r in rows:
        p = people.get(r['employee_id']) or {}
        d = r['details'] or {}
        out.append({'id': str(r['id']), 'employeeId': str(r['employee_id']), 'name': p.get('name_en'), 'code': p.get('emp_code'),
                    'employeeStatus': p.get('status'), 'details': d, 'note': r['note'] or '',
                    'lines': [{'label': x['label'], 'value': x['to']} for x in career_mod.detail_changes(d, None, names)
                              if x['field'] != 'reason'],
                    'file': {'id': str(r['file_id']), 'filename': files.get(r['file_id'])} if r['file_id'] else None,
                    'eventId': str(r['event_id']) if r['event_id'] else None, 'eventStatus': events.get(r['event_id'])})
    return out


def batch(user: AuthUser, id_) -> dict:
    """GET /people/career-batches/<id>: the mass event and its rows."""
    _hr(user)
    cid = company_id_of(user)
    b = _batch(cid, id_)
    head = CareerBatch.objects.for_company(cid).filter(pk=b.pk).values(*_BATCH_FIELDS, **_BATCH_NAMES).get()
    out = _out(head, _row_out(cid, _rows_of(cid, b.pk)))
    if b.status == Status.PENDING:
        from empora.workflow.services import instance_for_object
        inst = instance_for_object(OBJECT_TYPE, str(b.pk))
        out['instanceId'] = inst['id'] if inst else None
    return out


# ---------------------------------------------------------------- drafts

def _attach(user: AuthUser, cid: str, batch_id: str, file_id: str) -> None:
    """A row's document: the HR user's own career_event upload, kept with the batch (already there when re-saved)."""
    from empora.files.store import attach_file, file_meta
    target = f'career_batch:{batch_id}'
    meta = file_meta(cid, file_id)
    if meta and meta.get('attached_to') == target:
        return
    attach_file(company_id=cid, file_id=file_id, user_id=user.id, purpose='career_event', attached_to=target)


def _put_rows(user: AuthUser, cid: str, batch_id: str, rows: list[dict]) -> None:
    """Replace the draft's rows (an employee once; employees of this company only)."""
    if len(rows) > MAX_ROWS:
        raise BadRequestError(f'a mass event takes at most {MAX_ROWS} employees')
    ids = [str(r['employeeId']) for r in rows]
    known = {str(e) for e in Employee.objects.for_company(cid).filter(pk__in=ids).values_list('id', flat=True)}
    issues, seen = [], set()
    for i, e in enumerate(ids):
        if e not in known:
            issues.append({'path': ['rows', i, 'employeeId'], 'message': 'not an employee of this company', 'employeeId': e})
        elif e in seen:
            issues.append({'path': ['rows', i, 'employeeId'], 'message': 'listed twice', 'employeeId': e})
        seen.add(e)
    if issues:
        raise ValidationError(issues)
    for r in rows:
        if r.get('fileId'):
            _attach(user, cid, batch_id, str(r['fileId']))
    CareerBatchRow.objects.for_company(cid).filter(batch_id=batch_id).delete()
    CareerBatchRow.objects.bulk_create([
        CareerBatchRow(batch_id=batch_id, employee_id=r['employeeId'], details=r.get('details') or {}, note=r.get('note') or None,
                       file_id=r.get('fileId') or None) for r in rows])


def _reason(cid: str, b: dict) -> str | None:
    """The batch's reason as the text kept on it: a reason of the catalogue for the event when it has any (a draft may
    have none yet; submitting asks for it), else as typed."""
    from .event_catalogue import pick_reason
    return pick_reason(cid, b['kind'], reason_id=b.pop('reasonId', None), text=b.get('reason'))


def create_batch(user: AuthUser, body: dict) -> dict:
    """POST /people/career-batches: a new draft {kind, reason, effectiveDate, rows: [{employeeId, details, note, fileId}]}."""
    _hr(user)
    cid = company_id_of(user)
    b = plain(validate(BatchIn, body or {}))
    b['reason'] = _reason(cid, b)
    with transaction.atomic():
        created = CareerBatch.objects.create(company_id=cid, kind=b['kind'], reason=b.get('reason') or None,
                                             effective_date=b['effectiveDate'], created_by_id=user.id)
        _put_rows(user, cid, str(created.pk), b.get('rows') or [])
        audit('create', 'career_batch', actor_id=user.id, row_id=str(created.pk),
              after={'kind': b['kind'], 'effectiveDate': b['effectiveDate'], 'rows': len(b.get('rows') or [])})
    return batch(user, str(created.pk))


def update_batch(user: AuthUser, id_, body: dict) -> dict:
    """PUT /people/career-batches/<id>: a draft is edited until it is submitted (the rows are replaced when given)."""
    _hr(user)
    cid = company_id_of(user)
    b = plain(validate(BatchIn, body or {}))
    b['reason'] = _reason(cid, b)
    with transaction.atomic():
        row = _batch(cid, id_, lock=True)
        if row.status != Status.DRAFT:
            raise ConflictError('only a draft can be edited; this mass event has been submitted')
        CareerBatch.objects.for_company(cid).filter(pk=row.pk).update(kind=b['kind'], reason=b.get('reason') or None,
                                                     effective_date=b['effectiveDate'], updated_at=Now())
        if 'rows' in b:
            _put_rows(user, cid, str(row.pk), b['rows'])
        audit('update', 'career_batch', actor_id=user.id, row_id=str(row.pk),
              after={'kind': b['kind'], 'effectiveDate': b['effectiveDate'], 'rows': len(b['rows']) if 'rows' in b else None})
    return batch(user, str(row.pk))


# ---------------------------------------------------------------- CSV

def template_csv(user: AuthUser, kind: str) -> HttpResponse:
    """GET /people/career-batches/template.csv?kind=: the upload template of an event (RigoHR's Excel template)."""
    _hr(user)
    if kind not in MASS_KINDS:
        raise BadRequestError(f"kind must be one of {', '.join(MASS_KINDS)}")
    buf = io.StringIO()
    csv.writer(buf).writerow(['Employee code', *(c for c, _k in CSV_FIELDS[kind]), 'Note'])
    resp = HttpResponse('﻿' + buf.getvalue(), content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="mass-event-{kind.replace("_", "-")}.csv"'
    return resp


def _by_name(qs) -> dict:
    """{lower(code) or lower(name): id} for a company's designations, branches or units."""
    out = {}
    for r in qs.values('id', 'code', 'name_en'):
        for v in (r['name_en'], r['code']):
            if v:
                out.setdefault(v.strip().lower(), str(r['id']))
    return out


def upload_rows(user: AuthUser, id_, body: dict) -> dict:
    """
    POST /people/career-batches/<id>/rows.csv {csv}: add the employees of a CSV file (the template's columns) to a draft.
    A line for an employee already in the draft replaces their row. Lines that cannot be read are skipped and listed.
    """
    _hr(user)
    cid = company_id_of(user)
    text = validate(CsvIn, body or {})['csv'].lstrip('﻿')
    with transaction.atomic():
        b = _batch(cid, id_, lock=True)
        if b.status != Status.DRAFT:
            raise ConflictError('only a draft can be edited; this mass event has been submitted')
        lines = [r for r in csv.reader(io.StringIO(text, newline='')) if any(f.strip() for f in r)]
        if not lines:
            raise BadRequestError('the file is empty')
        head = [h.strip().lower() for h in lines[0]]
        if 'employee code' not in head:
            raise BadRequestError('the first line must be the template’s headings, starting with "Employee code"')
        fields = CSV_FIELDS[b.kind]
        col = {h: i for i, h in enumerate(head)}
        employees = {code.strip().lower(): (str(i), st) for i, code, st in
                     Employee.objects.for_company(cid).values_list('id', 'emp_code', 'status')}
        lookups = {
            'designationId': _by_name(Designation.objects.for_company(cid).filter(active=True)),
            'branchId': _by_name(Branch.objects.for_company(cid)),
            'orgUnitId': _by_name(OrgUnit.objects.for_company(cid)),
            'workerCategoryId': _by_name(WorkerCategory.objects.for_company(cid).filter(active=True)),
        }
        employment = {**{v.lower(): v for v in EMPLOYMENT_TYPES}, **{lbl.lower(): v for v, lbl in EMPLOYMENT_LABEL.items()}}
        problems, parsed = [], {}
        for n, line in enumerate(lines[1:], start=2):
            def cell(name: str) -> str:
                i = col.get(name.lower())
                return line[i].strip() if i is not None and i < len(line) else ''
            code = cell('Employee code')
            emp = employees.get(code.lower())
            if not code or emp is None:
                problems.append({'line': n, 'message': f'no employee with code "{code}"' if code else 'the employee code is missing'})
                continue
            details, bad = {}, None
            for heading, key in fields:
                v = cell(heading)
                if not v:
                    continue
                if key in lookups:
                    found = lookups[key].get(v.lower())
                    if found is None:
                        bad = f'no {heading.lower()} "{v}"'
                        break
                    details[key] = found
                elif key == 'managerId':
                    m = employees.get(v.lower())
                    if m is None:
                        bad = f'no employee with manager code "{v}"'
                        break
                    details[key] = m[0]
                elif key == 'employmentType':
                    if v.lower() not in employment:
                        bad = f'no employment type "{v}"'
                        break
                    details[key] = employment[v.lower()]
                else:
                    details[key] = v[:_TEXT_MAX.get(key, 40)]
            if bad:
                problems.append({'line': n, 'message': bad})
                continue
            parsed[emp[0]] = {'employeeId': emp[0], 'details': details, 'note': cell('Note')[:1000] or None}
        current = {str(r['employee_id']): r for r in _rows_of(cid, b.pk)}
        for e, r in parsed.items():
            old = current.get(e)
            if old:
                CareerBatchRow.objects.for_company(cid).filter(pk=old['id']).update(details=r['details'], note=r['note'] or old['note'])
            else:
                current[e] = r
                CareerBatchRow.objects.create(batch_id=b.pk, employee_id=e, details=r['details'], note=r['note'])
        if len(current) > MAX_ROWS:
            raise BadRequestError(f'a mass event takes at most {MAX_ROWS} employees')
        CareerBatch.objects.for_company(cid).filter(pk=b.pk).update(updated_at=Now())
        audit('upload', 'career_batch', actor_id=user.id, row_id=str(b.pk), after={'rows': len(parsed), 'skipped': len(problems)})
    return {'batch': batch(user, str(b.pk)), 'added': len(parsed), 'problems': problems}


# ---------------------------------------------------------------- submitting, deciding

def _waiting_elsewhere(cid: str, batch_id, employee_ids: list) -> set[str]:
    """Employees with a career change already waiting: a single request or a row of another submitted mass event."""
    single = ProfileChangeRequest.objects.for_company(cid).filter(
        section='career', status=ProfileChangeRequest.Status.PENDING, employee_id__in=employee_ids).values_list('employee_id', flat=True)
    other = CareerBatchRow.objects.for_company(cid).filter(
        batch__status=Status.PENDING, employee_id__in=employee_ids).exclude(batch_id=batch_id).values_list('employee_id', flat=True)
    return {str(e) for e in single} | {str(e) for e in other}


def _problems(cid: str, b: CareerBatch, rows: list[dict], user: AuthUser | None = None) -> list[dict]:
    """The message of each row that cannot go, as a single event would be refused (RigoHR shows them on the row)."""
    ids = [r['employee_id'] for r in rows]
    people = {str(r['id']): r for r in Employee.objects.for_company(cid).filter(pk__in=ids)
              .values('id', 'name_en', 'status', 'join_date')}
    waiting = _waiting_elsewhere(cid, b.pk, ids)
    out = []
    for i, r in enumerate(rows):
        e = str(r['employee_id'])
        p = people.get(e)
        msg = None
        if p is None:
            msg = 'not an employee of this company'
        elif p['status'] == Employee.Status.EXITED:
            msg = f"{p['name_en']} has left the company"
        elif user is not None and is_self(user, e):
            msg = 'this is your own record: another HR user must record events in your career history'
        elif e in waiting:
            msg = 'a career change for them is already waiting for approval'
        elif p['join_date'] and b.effective_date < p['join_date']:
            msg = 'the effective date is before they joined'
        else:
            try:
                d = career_mod.parse_details(r['details'])
                career_mod._check_refs(cid, e, b.kind, d)
                career_mod._check_blocks(cid, e, b.kind, d, b.effective_date)
            except HttpError as err:
                msg = err.message
        if msg:
            out.append({'path': ['rows', i], 'message': msg, 'rowId': str(r['id']), 'employeeId': e})
    return out


def _accounts(employee_ids) -> set[str]:
    from .change_requests import accounts_of
    out: set[str] = set()
    for e in employee_ids:
        out |= accounts_of(str(e))
    return out


def _apply(b: CareerBatch, actor_id: str, requested_by: str) -> int:
    """Record every row as a career event (applied now when due, else on its date by the daily job)."""
    cid = str(b.company_id)
    rows = _rows_of(cid, b.pk)
    problems = _problems(cid, b, rows)
    if problems:
        p = problems[0]
        name = Employee.objects.for_company(cid).filter(pk=p['employeeId']).values_list('name_en', flat=True).first()
        raise ConflictError(f"{name or 'an employee'}: {p['message']}. Decline this mass event and submit it again without them")
    for r in rows:
        details = dict(r['details'] or {})
        if b.reason:
            details['reason'] = b.reason
        ev = career_mod.record_career_event(company_id=cid, employee_id=str(r['employee_id']), kind=b.kind,
                                            effective_date=b.effective_date, details=details, note=r['note'], actor_id=actor_id,
                                            file_id=str(r['file_id']) if r['file_id'] else None)
        CareerBatchRow.objects.for_company(cid).filter(pk=r['id']).update(event_id=ev['id'])
        audit('create', 'career_event', actor_id=actor_id, row_id=ev['id'],
              after={'employeeId': str(r['employee_id']), 'kind': b.kind, 'effectiveDate': b.effective_date.isoformat(),
                     'status': ev['status'], 'batchId': str(b.pk), 'requestedBy': requested_by})
    return len(rows)


def submit(user: AuthUser, id_) -> dict:
    """
    POST /people/career-batches/<id>/submit: every row is checked (a row that cannot go is refused with its message,
    {'error': 'validation', 'issues': [{path, message, rowId, employeeId}]}); with maker-checker on the batch waits for a
    different HR user, otherwise it is applied now.
    """
    from empora.workflow.services import start_workflow

    from .service import people_policy
    _hr(user)
    cid = company_id_of(user)
    with transaction.atomic():
        b = _batch(cid, id_, lock=True)
        if b.status != Status.DRAFT:
            raise ConflictError('this mass event has already been submitted')
        rows = _rows_of(cid, b.pk)
        if not rows:
            raise BadRequestError('add at least one employee')
        from .event_catalogue import has_reasons
        if not b.reason and has_reasons(cid, b.kind):
            # As a single event (CH-6): when the catalogue has reasons for the event, one must be chosen.
            raise BadRequestError('a reason must be chosen')
        problems = _problems(cid, b, rows, user)
        if problems:
            raise ValidationError(problems)
        maker_checker = bool(people_policy(cid)['makerChecker'])
        label = Kind(b.kind).label
        if maker_checker:
            subjects = _accounts([r['employee_id'] for r in rows])
            if not [u for u in user_ids_with_role(cid, 'hr') if u != str(user.id) and u not in subjects]:
                raise ConflictError(no_one_else('makerChecker', 'approve this mass event'))
            CareerBatch.objects.for_company(cid).filter(pk=b.pk).update(status=Status.PENDING, submitted_by_id=user.id, submitted_at=Now(),
                                                       updated_at=Now())
            start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=str(b.pk), employee_id=None,
                           title='Second approval needed',
                           body=f'{LABEL}: {label.lower()} for {len(rows)} employees, effective {b.effective_date.isoformat()}')
        else:
            CareerBatch.objects.for_company(cid).filter(pk=b.pk).update(status=Status.APPLIED, submitted_by_id=user.id, submitted_at=Now(),
                                                       decided_by_id=user.id, decided_at=Now(), updated_at=Now())
            _apply(b, str(user.id), str(user.id))
        audit('submit', 'career_batch', actor_id=user.id, row_id=str(b.pk),
              after={'kind': b.kind, 'rows': len(rows), 'pending': maker_checker})
    return batch(user, str(b.pk))


def cancel(user: AuthUser, id_, body: dict | None = None) -> dict:
    """POST /people/career-batches/<id>/cancel {note}: discard a draft, or withdraw a batch waiting for approval."""
    from empora.workflow.services import cancel_workflow
    _hr(user)
    cid = company_id_of(user)
    note = (validate(CancelIn, body or {}).get('note') or '').strip() or None
    with transaction.atomic():
        b = _batch(cid, id_, lock=True)
        if b.status not in (Status.DRAFT, Status.PENDING):
            raise ConflictError(f'this mass event is already {STATUS_LABEL[b.status].lower()}')
        was = b.status
        CareerBatch.objects.for_company(cid).filter(pk=b.pk).update(status=Status.CANCELLED, decision_reason=note, updated_at=Now(),
                                                   **({'decided_by_id': user.id, 'decided_at': Now()} if was == Status.PENDING else {}))
        if was == Status.PENDING:
            cancel_workflow(OBJECT_TYPE, str(b.pk))
        audit('cancel', 'career_batch', actor_id=user.id, row_id=str(b.pk), after={'was': was, 'note': note})
    return batch(user, str(b.pk))


def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision handler (inside the decision's transaction): approving applies every row. The batch is read by
    the id of the approval being decided (its company is the approval's); everything after is scoped to it."""
    b = CareerBatch.objects.select_for_update().filter(pk=object_id).first()
    if b is None:
        raise NotFoundError('mass event not found')
    if b.status != Status.PENDING:
        raise ConflictError(f'this mass event is already {STATUS_LABEL[b.status].lower()}')
    actor, maker = str(ctx.actor_id), str(b.submitted_by_id) if b.submitted_by_id else None
    cid = str(b.company_id)
    if state == 'approved':
        # The WP3 rules again where it is applied: never whoever submitted it, only HR, never one of the people in it.
        if actor == maker:
            raise ForbiddenError('a different HR person must approve this mass event')
        if actor not in user_ids_with_role(cid, 'hr'):
            raise ForbiddenError('only HR or an administrator may approve this mass event')
        if actor in _accounts(CareerBatchRow.objects.for_company(cid).filter(batch_id=b.pk).values_list('employee_id', flat=True)):
            raise ForbiddenError('you are one of the employees in this mass event, so another HR user must approve it')
        n = _apply(b, actor, maker or actor)
        new = Status.APPLIED
    else:
        n = CareerBatchRow.objects.for_company(cid).filter(batch_id=b.pk).count()
        new = Status.CANCELLED if actor == maker else Status.DECLINED
    CareerBatch.objects.for_company(cid).filter(pk=b.pk).update(status=new, decided_by_id=actor, decided_at=Now(), decision_reason=ctx.reason,
                                               updated_at=Now())
    audit(str(new), 'career_batch', actor_id=actor, row_id=str(b.pk), after={'rows': n, 'reason': ctx.reason})
    if maker and maker != actor:
        label = f'{LABEL}: {Kind(b.kind).label.lower()} for {n} employees'
        notify(company_id=cid, user_id=maker, template=f'{OBJECT_TYPE}.{state}',
               title=f'{LABEL} approved' if new == Status.APPLIED else f'{LABEL} not approved',
               body=(f'{label} was approved and recorded.' if new == Status.APPLIED
                     else f"{label} was not approved: {ctx.reason or 'no reason given'}"),
               payload={'batchId': str(b.pk)})


def summarise(inst: dict) -> dict:
    """The approval inbox card: the event, how many people, the date and reason, and the first rows."""
    b = (CareerBatch.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .values('id', 'company_id', 'kind', 'reason', 'effective_date', submitted_by_name=F('submitted_by__name')).first())
    if not b:
        return {}
    rows = _rows_of(str(b['company_id']), b['id'])
    label = Kind(b['kind']).label
    shown = _row_out(str(b['company_id']), rows[:10])
    return {'headline': f'{label} for {len(rows)} employee{"" if len(rows) == 1 else "s"}',
            'detail': f"Effective {b['effective_date'].isoformat()}{', ' + b['reason'] if b['reason'] else ''}",
            'kind': b['kind'], 'kindLabel': label, 'employees': len(rows), 'effectiveDate': b['effective_date'].isoformat(),
            'reason': b['reason'], 'requestedBy': b['submitted_by_name'], 'batchId': str(b['id']),
            'rows': [{'name': r['name'], 'code': r['code'], 'lines': r['lines']} for r in shown]}


def makers(inst: dict) -> set[str]:
    r = (CareerBatch.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .values_list('submitted_by_id', flat=True).first())
    return {str(r)} if r else set()


def parties(inst: dict) -> set[str]:
    """The employees in the batch (workflow register_parties turns them into their accounts)."""
    return {str(e) for e in CareerBatchRow.objects.for_company(inst['company_id']).filter(batch_id=inst['object_id'])
            .values_list('employee_id', flat=True)}


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    extra = [s['detail']] if s.get('detail') else []
    extra += [f"{r.get('name')}: {', '.join(str(x.get('value')) for x in r.get('lines') or [] if x.get('value'))}".rstrip(': ')
              for r in (s.get('rows') or [])[:4]]
    return {'main': f"{s.get('headline') or LABEL} (second approval)", 'extra': extra}


def register() -> None:
    """Wire the decision handler, inbox summary, makers and parties (called from PeopleConfig.ready). A mass event is HR's
    alone: the employees in it and their managers never see it while it waits."""
    from empora.workflow.services import (register_card, register_handler, register_makers, register_parties,
                                          register_restricted, register_summariser)
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_makers(OBJECT_TYPE, makers)
    register_parties(OBJECT_TYPE, parties)
    register_restricted(OBJECT_TYPE, lambda _inst: True)
    register_card(OBJECT_TYPE, _card)

