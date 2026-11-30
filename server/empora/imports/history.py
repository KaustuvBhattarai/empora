"""
Career history from Rigo (docs/rigo-parity EV-4): Transfer History, Status Change History, Level Change History and
Employee Grade Change. One row per change: the employee (EID), the date it took effect and what it changed to.

- Each row becomes a career event that is already applied, in date order, under Rigo's event name ("Branch Transfer",
  "Status Change", ...). Nobody is notified: these changes happened long ago.
- Branch, department, job status and employment type are effective-dated (employee_assignment): the value of a row
  holds from its date until the next change of the same thing, so three transfers give three periods with those dates.
  Level, job title and grade are kept on the employee: the latest change is the one in force.
- Re-running a sheet adds nothing: a row is keyed by employee, kind and date. The same change on the same date is "No
  change"; another value on that date is an issue (correct it on the employee's record).
- Where the latest row changes what is in force today (Rigo's history ending somewhere other than the Basic Info), the
  preview says so before anything is imported. Values are kept exactly as Rigo has them (the owner's rule).
"""
from __future__ import annotations

from datetime import date

from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.db.models import CareerEvent, Designation, Employee, EmployeeAssignment
from empora.people.career import TEMPORARY_KINDS, _snapshot
from empora.people.history import record_field_changes

from .base import Checked, Kind, Refs, employees_by_code, instructions, key_of, lookup_sheet
from .basic import EMPLOYMENT
from .sheets import CellError, Col, code_text, parse_date
from .xlsx import Sheet

CK = CareerEvent.Kind
_ET_LABEL = dict(EmployeeAssignment.EmploymentType.choices)

CODE = Col('emp_code', 'EID', ('eid', 'emp code', 'employee id', 'employee code', 'code', 'id'), 'code', required=True,
           note="The employee code (Rigo's employee ID)", width=12)
NAME = Col('name', 'Employee Name', ('name', 'employee name', 'full name'), info=True, width=28)
DATE_ALIASES = ('effective date', 'event date', 'date', 'from date', 'start date', 'change date', 'transfer date', 'effective from',
                'with effect from', 'applicable from', 'date ad', 'date bs')
TAIL = [
    Col('event', 'Event', ('event name', 'event type'), note="Rigo's event name, e.g. Branch Transfer; blank for the usual one"),
    Col('reason', 'Reason', ('event reason',), note='e.g. Appointment, Promotion, Transfer'),
    Col('letter_no', 'Letter No', ('letter number', 'letter no', 'reference no', 'ref no')),
    Col('note', 'Note', ('remarks', 'remark', 'comment', 'notes')),
]

# Effective-dated columns of employee_assignment that history sets, and the career detail that carries each.
ASSIGNMENT_DIMS = {'branchId': 'branch_id', 'orgUnitId': 'org_unit_id', 'workerCategoryId': 'worker_category_id',
                   'employmentType': 'employment_type'}
# Columns of the employee that history sets (the latest change is in force), with the detail that carries each.
EMPLOYEE_DIMS = {'level': 'job_level', 'designation': 'designation', 'grade': 'grade'}
DIM_LABEL = {'branchId': 'Branch', 'orgUnitId': 'Department', 'workerCategoryId': 'Job status', 'employmentType': 'Employment type',
             'level': 'Level', 'designation': 'Job title', 'grade': 'Grade'}


def _assignment_cols() -> list[str]:
    return [f.attname for f in EmployeeAssignment._meta.local_concrete_fields
            if f.attname not in ('employee_id', 'valid') and not f.attname.startswith('pk')]


# ---------------------------------------------------------------- effective-dated periods

def _split_at(company_id: str, employee_id: str, d: date, cols: list[str]) -> None:
    """Cut the period covering d in two at d (both keep every value)."""
    periods = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    p = periods.filter(valid__contains=d).values('valid', *cols).first()
    if not p or p['valid'].lower == d:
        return
    periods.filter(valid=p['valid']).update(valid=DateRange(p['valid'].lower, d))
    EmployeeAssignment.objects.create(employee_id=employee_id, valid=DateRange(d, p['valid'].upper), **{c: p[c] for c in cols})


def _merge(company_id: str, employee_id: str, cols: list[str]) -> None:
    """Join neighbouring periods that hold the same values, so a change to what was already there leaves no extra period."""
    periods = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    rows = list(periods.order_by('valid__startswith').values('valid', *cols))
    i = 1
    while i < len(rows):
        a, b = rows[i - 1], rows[i]
        if a['valid'].upper == b['valid'].lower and all(str(a[c]) == str(b[c]) for c in cols):
            periods.filter(valid=b['valid']).delete()
            joined = DateRange(a['valid'].lower, b['valid'].upper)
            periods.filter(valid=a['valid']).update(valid=joined)
            a['valid'] = joined
            rows.pop(i)
        else:
            i += 1


def set_period(company_id: str, employee_id: str, start: date, end: date | None, sets: dict) -> None:
    """Give `sets` (assignment columns) to the employee's periods from `start` up to `end` (open when None), cutting the
    periods at both dates; other columns keep their own values. Before the first period, one is opened like it."""
    cols = _assignment_cols()
    periods = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    first = periods.order_by('valid__startswith').values('valid', *cols).first()
    if first is None:
        EmployeeAssignment.objects.create(employee_id=employee_id, valid=DateRange(start, end),
                                          **{'employment_type': EmployeeAssignment.EmploymentType.REGULAR, **sets})
        return
    if first['valid'].lower is not None and start < first['valid'].lower:
        EmployeeAssignment.objects.create(employee_id=employee_id, valid=DateRange(start, first['valid'].lower),
                                          **{c: first[c] for c in cols})
    _split_at(company_id, employee_id, start, cols)
    if end is not None:
        _split_at(company_id, employee_id, end, cols)
    qs = periods.filter(valid__startswith__gte=start)
    if end is not None:
        qs = qs.filter(valid__startswith__lt=end)
    qs.update(**sets)
    _merge(company_id, employee_id, cols)


# ---------------------------------------------------------------- the kinds

class HistoryKind(Kind):
    """What the four history imports share. A kind names its columns (`cols`), the career kinds its events may be
    (`career_kinds`), Rigo's event name (`event`), and reads a row's change (`read`)."""
    group = 'History'
    event = ''
    career_kinds: tuple[str, ...] = ()
    cols: list[Col] = []
    lines: list[str] = []

    def parse_options(self, company_id: str, raw: dict) -> dict:
        from empora.core.errors import BadRequestError
        ds = raw.get('dateSystem') or 'ad'
        if ds not in ('ad', 'bs'):
            raise BadRequestError('dateSystem must be ad or bs')
        return {'dateSystem': ds}

    def option_text(self, options: dict) -> list[str]:
        return ['BS dates' if options['dateSystem'] == 'bs' else 'AD dates']

    def date_col(self, options: dict) -> Col:
        note = 'A BS date, YYYY-MM-DD (e.g. 2079-04-01)' if options.get('dateSystem') == 'bs' else 'An AD date, YYYY-MM-DD'
        return Col('date', 'Effective Date', DATE_ALIASES, 'date', required=True, note=note, width=14)

    def columns(self, company_id: str, options: dict) -> list[Col]:
        return [CODE, NAME, self.date_col(options), *self.cols, *TAIL]

    def secret_keys(self) -> set[str]:
        return set()

    def second_approval(self, company_id: str, rows: list[Checked], options: dict) -> str | None:
        # As HR's own entry of a transfer or status change (people.service.record_career).
        from empora.people.service import people_policy
        return 'maker-checker is on' if people_policy(company_id)['makerChecker'] else None

    def display_columns(self, options: dict) -> list[dict]:
        return [{'key': 'emp_code', 'label': 'Employee code'}, {'key': 'name', 'label': 'Name'},
                {'key': 'date', 'label': 'Effective date'}, {'key': 'what', 'label': 'Change'}]

    # A kind reads its own cells into career details (or records issues on the row).
    def read(self, r: Checked, refs: Refs, ctx: dict) -> tuple[str, dict]:
        raise NotImplementedError

    def lookups(self, company_id: str) -> list[Sheet]:
        return []

    def template(self, user: AuthUser, options: dict) -> list[Sheet]:
        cols = self.columns(company_id_of(user), options)
        lines = ['One row per change, oldest first or in any order: rows are applied in date order.', *self.lines,
                 'To record where someone started, add a row dated on their join date.',
                 'A row repeated on the same date is "No change", so the sheet can be uploaded again.',
                 'Nobody is notified: these changes are history.']
        data = Sheet(self.sheet, [[c.label for c in cols]], widths=[c.width for c in cols])
        return [data, instructions(self, cols, options, lines), *self.lookups(company_id_of(user))]

    # ------------------------------------------------------------ check

    def check(self, user: AuthUser, rows: list[Checked], options: dict) -> list[Checked]:
        cid = self._cid = company_id_of(user)
        refs = Refs(cid)
        today = npt_today()
        found = employees_by_code(cid, [code_text(r.text('emp_code')) for r in rows])
        joined = dict(Employee.objects.for_company(cid).filter(id__in=[e['id'] for e in found.values()])
                      .values_list('id', 'join_date'))
        existing: dict[tuple, dict] = {}
        for ev in (CareerEvent.objects.for_company(cid).filter(employee_id__in=list(joined), kind__in=self.career_kinds,
                                                               status=CareerEvent.Status.APPLIED)
                   .values('employee_id', 'effective_date', 'details')):
            existing[(str(ev['employee_id']), ev['effective_date'])] = ev['details'] or {}
        ctx = {'company_id': cid, 'designations': None, 'dateSystem': options['dateSystem']}
        seen: dict[tuple, int] = {}
        for r in rows:
            code = code_text(r.text('emp_code'))
            r.display = {'emp_code': code, 'name': '', 'date': r.raw.get('date', ''), 'what': ''}
            if not code:
                r.issue(CODE, 'is required')
                continue
            emp = found.get(code)
            if not emp:
                r.issue(CODE, f'"{code}" is not an employee in Empora')
                continue
            r.display['name'] = emp['name_en']
            eid = r.employee_id = str(emp['id'])
            d = None
            if not r.text('date'):
                r.issue('Effective Date', 'is required')
            else:
                try:
                    d = parse_date(r.text('date'), typed_number=r.typed('date'), date_system=options['dateSystem'],
                                   date1904=r.date1904)
                except CellError as e:
                    r.issue('Effective Date', str(e))
            if d is not None:
                j = joined.get(emp['id'])
                if j and d < j:
                    r.issue('Effective Date', f'is before {emp["name_en"]} joined ({j.isoformat()})')
                if d > today:
                    r.issue('Effective Date', 'is after today: history is for changes that have happened; record a '
                                              'planned change on the employee’s record')
                if (eid, d) in seen:
                    r.issue('', f'{code} has another row on this date (row {seen[(eid, d)]})')
                seen.setdefault((eid, d), r.row)
            career_kind, details = self.read(r, refs, ctx)
            for c in TAIL:
                if r.text(c.key):
                    details[{'letter_no': 'letterNo'}.get(c.key, c.key)] = r.text(c.key)[:500]
            details.setdefault('event', self.event)
            note = details.pop('note', None)
            r.display['what'] = self.describe(details, refs)
            if r.issues or d is None:
                continue
            prior = existing.get((eid, d))
            if prior is not None:
                same = all(str(prior.get(k)) == str(v) for k, v in details.items() if k in DIM_LABEL)
                if same:
                    r.unchanged = True
                    r.value = {'kind': career_kind, 'date': d.isoformat(), 'details': details, 'note': note}
                    continue
                r.issue('', f'{code} already has a {self.label.lower()} entry on {d.isoformat()} with other values; '
                            'correct it on the employee’s record')
                continue
            r.value = {'kind': career_kind, 'date': d.isoformat(), 'details': details, 'note': note}
        self._preview(cid, rows, refs, existing)
        return rows

    def describe(self, details: dict, refs: Refs) -> str:
        parts = []
        for k in DIM_LABEL:
            if details.get(k) is None:
                continue
            v = details[k]
            if k == 'branchId':
                v = next((b['name_en'] for b in refs.branches if str(b['id']) == v), v)
            elif k == 'orgUnitId':
                v = refs.unit_path(v) or v
            elif k == 'workerCategoryId':
                v = details.get('jobStatus') or v
            elif k == 'employmentType':
                v = _ET_LABEL.get(v, v)
            parts.append(f'{DIM_LABEL[k]} {v}')
        return ', '.join(parts)

    def _preview(self, cid: str, rows: list[Checked], refs: Refs, existing: dict) -> None:
        """Each OK row's changes against what was in force on its date, and a warning where the latest row changes what is
        in force today."""
        ok = [r for r in rows if r.status == 'ok']
        if not ok:
            return
        today = npt_today()
        by_emp: dict[str, list[Checked]] = {}
        for r in ok:
            by_emp.setdefault(r.employee_id, []).append(r)
        dated = self._dated(cid, list(by_emp))
        for eid, rs in by_emp.items():
            now = self._values_on(eid, today, refs)
            for r in rs:
                d = date.fromisoformat(r.value['date'])
                then = self._values_on(eid, d, refs)
                r.changes = [{'field': 'effectiveDate', 'label': 'Effective date', 'from': None, 'to': r.value['date']}]
                det = r.value['details']
                for k in DIM_LABEL:
                    if det.get(k) is None:
                        continue
                    shown = self._shown(k, det, refs)
                    # What it was: the sheet's own earlier row for the same thing, else what is on file on that date.
                    prev = max((o for o in rs if o.value['details'].get(k) is not None and o.value['date'] < r.value['date']),
                               key=lambda o: o.value['date'], default=None)
                    was = self._shown(k, prev.value['details'], refs) if prev else then.get(k)
                    r.changes.append({'field': k, 'label': DIM_LABEL[k], 'from': was, 'to': shown})
                    later = [x for x in dated.get((eid, k), []) if x > d] + \
                            [date.fromisoformat(o.value['date']) for o in rs if o is not r and o.value['details'].get(k) is not None
                             and date.fromisoformat(o.value['date']) > d]
                    if not later and now.get(k) != shown:
                        r.warnings.append(f"Changes the current {DIM_LABEL[k].lower()} from {now.get(k) or 'blank'} to {shown}")

    def _shown(self, k: str, det: dict, refs: Refs) -> str | None:
        v = det.get(k)
        if v is None:
            return None
        if k == 'branchId':
            return next((b['name_en'] for b in refs.branches if str(b['id']) == v), v)
        if k == 'orgUnitId':
            return next((u['name_en'] for u in refs.units if str(u['id']) == v), v)
        if k == 'workerCategoryId':
            return det.get('jobStatus') or next((c['name_en'] for c in refs.categories if str(c['id']) == v), v)
        if k == 'employmentType':
            return _ET_LABEL.get(v, v)
        return str(v)

    def _values_on(self, employee_id: str, on: date, refs: Refs) -> dict:
        a = (EmployeeAssignment.objects.for_company(self._cid).filter(employee_id=employee_id, valid__contains=on)
             .values('branch_id', 'org_unit_id', 'worker_category_id', 'employment_type').first()) or {}
        e = (Employee.objects.for_company(self._cid).filter(pk=employee_id).values('job_level', 'designation', 'grade').first()
             or {})
        out = {'level': e.get('job_level'), 'designation': e.get('designation'), 'grade': e.get('grade')}
        det = {'branchId': a.get('branch_id') and str(a['branch_id']), 'orgUnitId': a.get('org_unit_id') and str(a['org_unit_id']),
               'workerCategoryId': a.get('worker_category_id') and str(a['worker_category_id']),
               'employmentType': a.get('employment_type')}
        for k, v in det.items():
            out[k] = self._shown(k, det, refs) if v else None
        return out

    def _dated(self, cid: str, employee_ids: list[str]) -> dict[tuple, list[date]]:
        """The dates of applied (permanent) changes to each thing, per employee, from every source."""
        out: dict[tuple, list[date]] = {}
        q = Q()
        for k in DIM_LABEL:
            q |= Q(details__has_key=k)
        for ev in (CareerEvent.objects.for_company(cid).filter(q, employee_id__in=employee_ids, status=CareerEvent.Status.APPLIED)
                   .exclude(kind__in=list(TEMPORARY_KINDS)).values('employee_id', 'effective_date', 'details')):
            for k in DIM_LABEL:
                if (ev['details'] or {}).get(k) is not None or (k == 'designation' and (ev['details'] or {}).get('designationId')):
                    out.setdefault((str(ev['employee_id']), k), []).append(ev['effective_date'])
        return out

    # ------------------------------------------------------------ apply

    def apply(self, user: AuthUser, job: dict, rows: list[Checked], options: dict) -> None:
        cid = self._cid = company_id_of(user)
        refs = Refs(cid)
        today = npt_today()
        ok = sorted((r for r in rows if r.status == 'ok'), key=lambda r: (r.employee_id, r.value['date']))
        by_emp: dict[str, list[Checked]] = {}
        for r in ok:
            by_emp.setdefault(r.employee_id, []).append(r)
        for eid, rs in by_emp.items():
            before_now = self._values_on(eid, today, refs)
            for r in rs:
                d = date.fromisoformat(r.value['date'])
                snap = _snapshot(eid, d)
                det = {**r.value['details'], 'importJobId': job['id']}
                ev = CareerEvent.objects.create(
                    company_id=cid, employee_id=eid, kind=r.value['kind'], effective_date=d, details=det, note=r.value.get('note'),
                    status=CareerEvent.Status.APPLIED, applied_at=Now(), created_by_id=user.id,
                    before={k: (str(v) if k.endswith('_id') and v is not None else v.isoformat() if isinstance(v, date) else v)
                            for k, v in snap.items()})
                audit('create', 'career_event', actor_id=user.id, row_id=str(ev.pk),
                      after={'employeeId': eid, 'kind': r.value['kind'], 'effectiveDate': r.value['date'], 'details': det,
                             'importJobId': job['id']})
            dated = self._dated(cid, [eid])
            for r in rs:
                d = date.fromisoformat(r.value['date'])
                det = r.value['details']
                # Each column runs to its own next change, so they are set one by one.
                for k, col in ASSIGNMENT_DIMS.items():
                    if det.get(k) is None:
                        continue
                    nxt = min((x for x in dated.get((eid, k), []) if x > d), default=None)
                    set_period(cid, eid, d, nxt, {col: det[k]})
            emp_sets = {}
            for k, col in EMPLOYEE_DIMS.items():
                mine = [r for r in rs if r.value['details'].get(k) is not None]
                if not mine:
                    continue
                last = max(mine, key=lambda r: r.value['date'])
                if max(dated.get((eid, k), []), default=date.min) <= date.fromisoformat(last.value['date']):
                    emp_sets[col] = last.value['details'][k]
                    if k == 'level':
                        emp_sets['job_level_since'] = date.fromisoformat(last.value['date'])
                    if k == 'designation':
                        emp_sets['designation_ref_id'] = last.value['details'].get('designationId')
            if emp_sets:
                Employee.objects.for_company(cid).filter(pk=eid).update(**emp_sets, updated_at=Now())
            after_now = self._values_on(eid, today, refs)
            changes = [{'field': k, 'label': DIM_LABEL[k], 'from': before_now.get(k), 'to': after_now.get(k)}
                       for k in DIM_LABEL if before_now.get(k) != after_now.get(k)]
            if changes:
                record_field_changes(company_id=cid, employee_id=eid, changes=changes, source='import', ref_id=job['id'],
                                     actor_id=user.id)


# ---------------------------------------------------------------- Rigo's four history imports

class TransferHistoryKind(HistoryKind):
    key = 'transfer_history'
    label = 'Transfer history'
    description = 'Branch, department and sub-department transfers from Rigo, each with the date it took effect.'
    sheet = 'Transfer history'
    event = 'Transfer'
    career_kinds = (CK.TRANSFER,)
    cols = [
        Col('branch', 'Branch', ('branch name', 'branch code', 'to branch', 'new branch'), note='The branch code or name', width=24),
        Col('department', 'Department', ('department name', 'to department', 'new department'),
            note="The department's code or name, or its path like 'Production › Maida Mill'", width=24),
        Col('sub_department', 'Sub Department', ('sub department', 'subdepartment', 'to sub department'),
            note='A unit below that department'),
    ]
    lines = ['Give the branch, the department, or both, as they were from that date. Blank keeps what was there.']

    def lookups(self, company_id: str) -> list[Sheet]:
        refs = Refs(company_id)
        return [lookup_sheet('Branches', ['Name', 'Code'], [[b['name_en'], b['code']] for b in refs.branches]),
                lookup_sheet('Departments', ['Path', 'Code'], sorted([[refs.unit_path(u['id']), u['code']] for u in refs.units]))]

    def read(self, r: Checked, refs: Refs, ctx: dict) -> tuple[str, dict]:
        det: dict = {}
        if r.text('branch'):
            try:
                det['branchId'] = refs.branch(r.text('branch'))
            except CellError as e:
                r.issue('Branch', str(e))
        dep = None
        if r.text('department'):
            try:
                dep = refs.department(r.text('department'))
                det['orgUnitId'] = dep
            except CellError as e:
                r.issue('Department', str(e))
        if r.text('sub_department'):
            try:
                det['orgUnitId'] = refs.sub_department(dep, r.text('sub_department'))
            except CellError as e:
                r.issue('Sub Department', str(e))
        if not (r.text('branch') or r.text('department') or r.text('sub_department')):
            r.issue('', 'Give the branch, the department or both')
        if 'event' not in det and not r.text('event'):
            det['event'] = ('Branch Transfer' if 'branchId' in det and 'orgUnitId' not in det else
                            'Department Transfer' if 'orgUnitId' in det and 'branchId' not in det else 'Transfer')
        return CK.TRANSFER, det


class StatusHistoryKind(HistoryKind):
    key = 'status_history'
    label = 'Status change history'
    description = 'Job status changes from Rigo (probation, temporary, permanent, contract), with their dates.'
    sheet = 'Status change history'
    event = 'Status Change'
    career_kinds = (CK.EMPLOYMENT_TYPE_CHANGE,)
    cols = [
        Col('worker_category', 'Job Status', ('job status', 'status', 'new status', 'to status', 'worker category', 'employee status'),
            note='A job status (worker category) set up in Empora, by code or name', width=20),
        Col('employment_type', 'Employment type', (), note='Regular, Work based, Time based, Casual or Part time; blank keeps it'),
        Col('end_date', 'End Date', ('end date', 'status end date', 'contract end', 'contract end date', 'probation end',
                                     'valid till', 'to date'), 'date', note='When that status ends, if it does'),
    ]
    lines = ['Give the job status, the employment type, or both, as they were from that date.']

    def lookups(self, company_id: str) -> list[Sheet]:
        refs = Refs(company_id)
        return [lookup_sheet('Job statuses', ['Name', 'Code'], [[c['name_en'], c['code']] for c in refs.categories])]

    def read(self, r: Checked, refs: Refs, ctx: dict) -> tuple[str, dict]:
        det: dict = {}
        if r.text('worker_category'):
            try:
                det['workerCategoryId'] = refs.category(r.text('worker_category'))
                det['jobStatus'] = next(c['name_en'] for c in refs.categories if str(c['id']) == det['workerCategoryId'])
            except CellError as e:
                r.issue('Job Status', str(e))
        if r.text('employment_type'):
            try:
                det['employmentType'] = EMPLOYMENT(r.text('employment_type'))
            except CellError as e:
                r.issue('Employment type', str(e))
        if not (r.text('worker_category') or r.text('employment_type')):
            r.issue('', 'Give the job status, the employment type or both')
        if r.text('end_date'):
            try:
                det['endDate'] = parse_date(r.text('end_date'), typed_number=r.typed('end_date'),
                                            date_system=ctx['dateSystem'], date1904=r.date1904).isoformat()
            except CellError as e:
                r.issue('End Date', str(e))
        return CK.EMPLOYMENT_TYPE_CHANGE, det


class LevelHistoryKind(HistoryKind):
    key = 'level_history'
    label = 'Level change history'
    description = 'Level and job title changes from Rigo, with their dates and reasons.'
    sheet = 'Level change history'
    event = 'Level Change'
    career_kinds = (CK.DESIGNATION_CHANGE, CK.PROMOTION)
    cols = [
        Col('level', 'Level', ('job level', 'new level', 'to level', 'level name'), note='As Rigo has it', width=20),
        Col('designation', 'Job Title', ('designation', 'position', 'new job title', 'to job title', 'title'),
            note='As Rigo has it; blank keeps it', width=24),
    ]
    lines = ['Give the level, the job title, or both. A row with the reason Promotion is recorded as a promotion.']

    def read(self, r: Checked, refs: Refs, ctx: dict) -> tuple[str, dict]:
        det: dict = {}
        if r.text('level'):
            det['level'] = r.text('level')[:120]
            if warn := refs.unlisted('job_level', det['level']):
                r.warnings.append(warn)
        if r.text('designation'):
            det['designation'] = r.text('designation')[:120]
            if ctx['designations'] is None:
                ctx['designations'] = {}
                for x in Designation.objects.for_company(ctx['company_id']).values('id', 'name_en'):
                    ctx['designations'].setdefault(key_of(x['name_en']), []).append(str(x['id']))
            ids = ctx['designations'].get(key_of(det['designation'])) or []
            if len(ids) == 1:
                det['designationId'] = ids[0]
        if not (r.text('level') or r.text('designation')):
            r.issue('', 'Give the level, the job title or both')
        kind = CK.PROMOTION if key_of(r.text('reason')) == 'promotion' else CK.DESIGNATION_CHANGE
        if 'level' not in det and not r.text('event'):
            det['event'] = 'Job Title Change'
        return kind, det


class GradeHistoryKind(HistoryKind):
    key = 'grade_history'
    label = 'Employee grade change'
    description = 'Grade changes from Rigo, with their dates.'
    sheet = 'Grade change'
    event = 'Grade Change'
    career_kinds = (CK.GRADE_CHANGE,)
    cols = [Col('grade', 'Grade', ('new grade', 'to grade', 'grade name', 'grade step'), required=True, note='As Rigo has it')]

    def read(self, r: Checked, refs: Refs, ctx: dict) -> tuple[str, dict]:
        if not r.text('grade'):
            r.issue('Grade', 'is required')
            return CK.GRADE_CHANGE, {}
        return CK.GRADE_CHANGE, {'grade': r.text('grade')[:40]}
