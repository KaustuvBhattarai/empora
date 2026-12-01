"""
Effective-dated career events (port of apps/api/src/modules/people/career.ts): hire, promotion, transfer,
confirmation, separation... Recording an event that is due applies it at once; a future event waits as 'scheduled'
and the daily job applies it on its date. Applying updates the employee row, splits the effective-dated assignment at
the event date and writes field history.
"""
from __future__ import annotations

from datetime import date, datetime

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import F, FilteredRelation, Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.users import assert_may_close_account
from empora.core.validation import plain, validate
from empora.db.models import (Branch, CareerEvent, Designation, Employee, EmployeeAssignment, EmployeeExit, OrgUnit,
                              ProfileChangeRequest, WorkerCategory)
from empora.notifications.service import notify

from .accounts import user_id_for_employee
from .history import record_field_changes
from .serializers import EMPLOYMENT_TYPES, SEPARATION_TYPES, CareerDetailsIn, CareerIn  # noqa: F401

Kind = CareerEvent.Kind
EventStatus = CareerEvent.Status
CAREER_KINDS = tuple(Kind.values)

CAREER_LABEL = {
    'hire': 'Joined', 'confirmation': 'Confirmed', 'promotion': 'Promoted', 'transfer': 'Transferred',
    'designation_change': 'Designation changed', 'grade_change': 'Grade changed', 'manager_change': 'Manager changed',
    'employment_type_change': 'Employment type changed', 'salary_revision': 'Salary revised',
    'separation': 'Left the company', 'rehire': 'Rejoined', 'note': 'Note',
    'suspension': 'Suspended', 'leave_of_absence': 'Leave of absence', 'acting': 'Acting assignment', 'deputation': 'Deputation',
    'level_change': 'Level changed', 'functional_title_change': 'Functional title changed', 'status_change': 'Job status changed',
    'unit_transfer': 'Unit changed', 'location_transfer': 'Location changed',
}

# Temporary or record-only events: logged on the timeline, never applied to the permanent record.
TEMPORARY_KINDS = frozenset({Kind.SUSPENSION, Kind.LEAVE_OF_ABSENCE, Kind.ACTING, Kind.DEPUTATION})
# Events that are a record only: applied as soon as they are written.
RECORD_KINDS = frozenset({Kind.HIRE, Kind.NOTE, Kind.SALARY_REVISION})

# Events with a pay, employment-status or reporting-line effect: with people.policy.makerChecker on, HR's entry waits for a
# different HR user's approval (SEC-C-03, people.service.record_career). A manager change is one too (it decides who
# approves the person's leave and sees their reviews). Notes, hires and temporary assignments are not.
FOUR_EYES_KINDS = frozenset({Kind.PROMOTION, Kind.TRANSFER, Kind.DESIGNATION_CHANGE, Kind.GRADE_CHANGE, Kind.MANAGER_CHANGE,
                             Kind.EMPLOYMENT_TYPE_CHANGE, Kind.SALARY_REVISION, Kind.CONFIRMATION, Kind.SEPARATION, Kind.REHIRE,
                             Kind.LEVEL_CHANGE, Kind.FUNCTIONAL_TITLE_CHANGE, Kind.STATUS_CHANGE, Kind.UNIT_TRANSFER,
                             Kind.LOCATION_TRANSFER})

# The level, unit and location: texts of the employee record that an event dates on the placement (employee_assignment,
# migration 0310). The detail key of each, and its column on both tables. A period's NULL means "as on the employee
# record"; '' means none. The functional title is the record's only (employee.functional_title): its event sets it there
# when the event applies, on its date.
JOB_COLUMNS = {'jobLevel': 'job_level', 'businessUnit': 'business_unit', 'workLocation': 'work_location'}
# What each of Rigo's single-change events needs (AD-13): the detail, and the message when it is missing.
_NEEDS = {Kind.LEVEL_CHANGE: ('jobLevel', 'choose the new level'),
          Kind.FUNCTIONAL_TITLE_CHANGE: ('functionalTitle', 'enter the new functional title'),
          Kind.STATUS_CHANGE: ('workerCategoryId', 'choose the new job status'),
          Kind.UNIT_TRANSFER: ('businessUnit', 'choose the new unit'),
          Kind.LOCATION_TRANSFER: ('workLocation', 'choose the new location')}

EMPLOYMENT = {'regular': 'Regular', 'work_based': 'Work-based', 'time_based': 'Time-based', 'casual': 'Casual', 'part_time': 'Part-time'}
_EVENT_COLS = ('id', 'company_id', 'employee_id', 'kind', 'effective_date', 'details', 'before', 'note', 'status', 'applied_at',
               'created_by', 'created_at')


def parse_details(details: dict | None) -> dict:
    return plain(validate(CareerDetailsIn, details or {}))


def parse_career(body: dict) -> dict:
    return plain(validate(CareerIn, body))


def _d(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _ev(r: dict | None) -> dict | None:
    if r is None:
        return None
    out = dict(r)
    for k in ('id', 'company_id', 'employee_id', 'created_by'):
        if out.get(k) is not None:
            out[k] = str(out[k])
    out['details'] = out.get('details') or {}
    return out


def _event(pk) -> dict | None:
    return _ev(CareerEvent.objects.filter(pk=pk).values(*_EVENT_COLS).first())


def _is_due(kind: str, effective: date, today: date) -> bool:
    """A separation takes effect the day after the last working day; everything else on its date."""
    return effective < today if kind == Kind.SEPARATION else effective <= today


def _check_blocks(company_id: str, employee_id: str, kind: str, d: dict, eff) -> None:
    """A disciplinary Stop promotions or Grade stop covering the date refuses a promotion or grade change (CH-18)."""
    from empora.relations.ladder import assert_not_blocked
    assert_not_blocked(company_id, employee_id, kind, d, eff)


def _check_refs(company_id: str, employee_id: str, kind: str, d: dict) -> None:
    for model, id_, label in ((Designation, d.get('designationId'), 'designation'), (Branch, d.get('branchId'), 'branch'),
                              (OrgUnit, d.get('orgUnitId'), 'department'), (Employee, d.get('managerId'), 'manager'),
                              (WorkerCategory, d.get('workerCategoryId'), 'job status')):
        if id_ and not model.objects.for_company(company_id).filter(pk=id_).exists():
            raise BadRequestError(f'{label} does not exist in your company')
    if d.get('managerId') and d['managerId'] == str(employee_id):
        raise BadRequestError('an employee cannot be their own manager')

    def need(ok: bool, msg: str) -> None:
        if not ok:
            raise BadRequestError(msg)
    if kind == Kind.PROMOTION:
        need(bool(d.get('designationId') or d.get('designation') or d.get('grade')), 'a promotion needs a new designation or grade')
    elif kind == Kind.DESIGNATION_CHANGE:
        need(bool(d.get('designationId') or d.get('designation')), 'choose the new designation')
    elif kind == Kind.GRADE_CHANGE:
        need(bool(d.get('grade')), 'enter the new grade')
    elif kind == Kind.TRANSFER:
        need('branchId' in d or 'orgUnitId' in d, 'a transfer needs a new branch or department')
    elif kind == Kind.MANAGER_CHANGE:
        need('managerId' in d, 'choose the new manager')
    elif kind == Kind.EMPLOYMENT_TYPE_CHANGE:
        need(bool(d.get('employmentType')), 'choose the new employment type')
    elif kind == Kind.SEPARATION:
        need(bool(d.get('separationType')), 'choose the type of separation')
    elif kind in _NEEDS:
        key, msg = _NEEDS[kind]
        need(bool(d.get(key)), msg)
    if kind == Kind.REHIRE:
        assert_may_rehire(company_id, employee_id, requests=False)


def rehire_pending(company_id: str, employee_id: str, *, requests: bool = True) -> bool:
    """A rehire is already on its way: scheduled for a later date, or (`requests`) waiting for a second HR user."""
    if CareerEvent.objects.for_company(company_id).filter(employee_id=employee_id, kind=Kind.REHIRE,
                                                          status=EventStatus.SCHEDULED).exists():
        return True
    return requests and (ProfileChangeRequest.objects.for_company(company_id)
                         .filter(employee_id=employee_id, section='career', status=ProfileChangeRequest.Status.PENDING,
                                 summary__type=Kind.REHIRE).exists())


def assert_may_rehire(company_id: str, employee_id: str, *, requests: bool = True) -> None:
    """Only someone who has left can be rehired, once at a time (RigoHR offers Rehire on a completed separation that is
    not already rehire-requested). `requests=False` when the approved request itself is being applied."""
    status = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('status', flat=True).first()
    if status != Employee.Status.EXITED:
        raise ConflictError('only someone who has left can be rehired')
    if rehire_pending(company_id, employee_id, requests=requests):
        raise ConflictError('a rehire is already scheduled or waiting for approval')


def record_career_event(*, company_id: str, employee_id: str, kind: str, effective_date, details: dict | None = None,
                        note: str | None = None, actor_id: str | None = None, today: date | None = None,
                        file_id: str | None = None) -> dict:
    """Record a career event; applies it now when due. Call inside a transaction (it locks the employee row). `file_id`
    is the event's document (EV-9), already attached by the caller."""
    today = today or npt_today()
    d = parse_details(details)
    eff = _d(effective_date)
    emp = (Employee.objects.for_company(company_id).select_for_update().filter(pk=employee_id)
           .values('id', 'join_date', 'status').first())
    if not emp:
        raise NotFoundError('employee not found')
    _check_refs(company_id, employee_id, kind, d)
    _check_blocks(company_id, employee_id, kind, d, eff)
    joined = emp['join_date']
    if joined and eff < joined and kind not in (Kind.HIRE, Kind.NOTE):
        raise BadRequestError('the effective date is before the employee joined')
    if kind == Kind.SEPARATION:
        if CareerEvent.objects.filter(employee_id=employee_id, kind=Kind.SEPARATION, status=EventStatus.SCHEDULED).exists():
            raise ConflictError('a separation is already scheduled; cancel it first')
        # Closing an administrator's or group-role holder's account, or the last administrator's, is refused (SEC-A-07).
        assert_may_close_account(actor_id, company_id, employee_id, eff)
        # The exit date is known as soon as the separation is recorded (payroll settles up to it); the status changes on the day after.
        Employee.objects.filter(pk=employee_id).update(exit_date=eff, updated_at=Now())
    created = CareerEvent.objects.create(company_id=company_id, employee_id=employee_id, kind=kind, effective_date=eff,
                                         details=d, note=note, created_by_id=actor_id, file_id=file_id)
    if kind in RECORD_KINDS:
        CareerEvent.objects.filter(pk=created.pk).update(status=EventStatus.APPLIED, applied_at=Now())
        return _event(created.pk)
    ev = _event(created.pk)
    if _is_due(ev['kind'], ev['effective_date'], today):
        ev = apply_career_event(ev, actor_id)
    return ev


def log_career_event(*, company_id: str, employee_id: str, kind: str, effective_date, details: dict | None = None,
                     note: str | None = None, actor_id: str | None = None) -> None:
    """Record an event that another module has already put into effect (a probation confirmation, a completed exit),
    so it appears on the career timeline without being applied a second time."""
    CareerEvent.objects.create(company_id=company_id, employee_id=employee_id, kind=kind, effective_date=_d(effective_date),
                               details=parse_details(details), note=note, status=EventStatus.APPLIED, applied_at=Now(),
                               created_by_id=actor_id)


def _job_value(dated, own):
    """A level, unit or location in force: the period's own when it has one, else the record's."""
    v = own if dated is None else dated
    return v or None


def _snapshot(employee_id: str, on_date: date) -> dict:
    """The employee's permanent record and their assignment on a date (a LEFT JOIN on the period covering it). The
    level, unit and location are the ones in force on the date."""
    row = (Employee.objects.filter(pk=employee_id)
           .annotate(asg=FilteredRelation('employee_assignments', condition=Q(employee_assignments__valid__contains=on_date)))
           .values('designation', 'designation_ref_id', 'grade', 'status', 'exit_date', 'confirmed_on', 'functional_title',
                   *JOB_COLUMNS.values(), branch_id=F('asg__branch_id'), org_unit_id=F('asg__org_unit_id'), manager_id=F('asg__manager_id'),
                   employment_type=F('asg__employment_type'), worker_category_id=F('asg__worker_category_id'),
                   **{f'asg_{c}': F(f'asg__{c}') for c in JOB_COLUMNS.values()})
           .get())
    for c in JOB_COLUMNS.values():
        row[c] = _job_value(row.pop(f'asg_{c}'), row[c])
    return row


def job_on(company_id: str, employee_ids, on: date) -> dict[str, dict]:
    """{employee_id: {job_level, business_unit, work_location}} in force on a date (payroll keeps them with the
    payslip): the placement's value where an event dated it, else the employee record's."""
    ids = [str(i) for i in employee_ids]
    cols = tuple(JOB_COLUMNS.values())
    dated = {str(r['employee_id']): r for r in EmployeeAssignment.objects.for_company(company_id)
             .filter(employee_id__in=ids, valid__contains=on).values('employee_id', *cols)}
    return {str(r['id']): {c: _job_value((dated.get(str(r['id'])) or {}).get(c), r[c]) for c in cols}
            for r in Employee.objects.for_company(company_id).filter(pk__in=ids).values('id', *cols)}


def _carried_cols() -> tuple[str, ...]:
    """The industrial workforce columns (cost centre, worker category, ...) every new period keeps."""
    from empora.workforce.placement import CARRIED
    return CARRIED


_ASSIGNMENT_COLS = ('valid', 'branch_id', 'org_unit_id', 'manager_id', 'employment_type', 'probation_end')


def split_assignment(employee_id: str, from_: date, changes: dict, *, new_period: bool = False) -> None:
    """
    Split the employee's effective-dated assignment at `from_` and apply `changes` (branch_id, org_unit_id, manager_id,
    employment_type) to the period that starts there. Only the changed columns differ; the period keeps the rest,
    probation_end included. Later periods (already planned) keep their own values. `new_period` opens a period at
    `from_` even when nothing changes (a rehire starts a new placement).
    """
    periods = EmployeeAssignment.objects.filter(employee_id=employee_id)
    extra = _carried_cols()
    c = periods.filter(valid__contains=from_).values(*_ASSIGNMENT_COLS, *extra, *JOB_COLUMNS.values()).first()
    if not c:
        # Nothing covers the date (e.g. before the first assignment): open a period up to the next one, if any.
        nxt = (periods.filter(valid__startswith__gt=from_).order_by('valid__startswith')
               .values_list('valid', flat=True).first())
        EmployeeAssignment.objects.create(
            employee_id=employee_id, valid=DateRange(from_, nxt.lower if nxt else None), branch_id=changes.get('branch_id'),
            org_unit_id=changes.get('org_unit_id'), manager_id=changes.get('manager_id'),
            employment_type=changes.get('employment_type') or EmployeeAssignment.EmploymentType.REGULAR,
            **{k: changes[k] for k in extra if k in changes})
        return
    keep = ('branch_id', 'org_unit_id', 'manager_id', *extra, *JOB_COLUMNS.values())
    merged = {k: (changes[k] if k in changes else c[k]) for k in keep}
    merged['employment_type'] = changes.get('employment_type') or c['employment_type']
    # Nothing actually changes: no new history period (audit 04 §13 A1).
    if not new_period and all(_s(merged[k]) == _s(c[k]) for k in merged):
        return
    if c['valid'].lower == from_:
        periods.filter(valid__startswith=from_).update(**merged)
        return
    periods.filter(valid__contains=from_).update(valid=DateRange(c['valid'].lower, from_))
    EmployeeAssignment.objects.create(employee_id=employee_id, valid=DateRange(from_, c['valid'].upper),
                                      probation_end=c['probation_end'], **merged)


def _cut(company_id: str, employee_id: str, at: date) -> None:
    """Cut the period covering `at` in two at `at`, both keeping every value."""
    cols = [f.attname for f in EmployeeAssignment._meta.local_concrete_fields
            if f.attname not in ('employee_id', 'valid') and not f.attname.startswith('pk')]
    periods = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    c = periods.filter(valid__contains=at).values('valid', *cols).first()
    if not c or c['valid'].lower == at:
        return
    periods.filter(valid=c['valid']).update(valid=DateRange(c['valid'].lower, at))
    EmployeeAssignment.objects.create(employee_id=employee_id, valid=DateRange(at, c['valid'].upper), **{k: c[k] for k in cols})


def date_job_column(company_id: str, employee_id: str, eff: date, col: str, value: str, own: str | None) -> bool:
    """
    Give the placement the level, unit or location `value` (column `col`) from `eff`.

    - `eff` in the periods that follow the employee record (the column is NULL there): the periods before `eff` keep,
      as their own value, what was in force (`own`, the record's; '' for none), and the record takes the new value from
      there on. Returns True: the caller updates the employee record.
    - `eff` in an earlier period with a value of its own (a later change is already recorded): the value holds from
      `eff` until that change. Returns False: the record keeps the later value.
    - No period covers `eff`: only the record changes (True).
    """
    periods = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    c = periods.filter(valid__contains=eff).values('valid', col).first()
    if c is None:
        return True
    _cut(company_id, employee_id, eff)
    if c[col] is None:
        periods.filter(valid__startswith__lt=eff, **{f'{col}__isnull': True}).update(**{col: own or ''})
        return True
    old = c[col]
    for p in periods.filter(valid__startswith__gte=eff).order_by('valid__startswith').values('valid', col):
        if p[col] != old:
            break
        periods.filter(valid=p['valid']).update(**{col: value})
    return False


def _s(v) -> str | None:
    if v is None:
        return None
    return v.isoformat() if isinstance(v, date) else str(v)


def apply_career_event(ev: dict, actor_id: str | None) -> dict:
    """Apply a scheduled event (locks it). Returns the updated row."""
    e = _ev(CareerEvent.objects.select_for_update().filter(pk=ev['id']).values(*_EVENT_COLS).first())
    if not e or e['status'] != EventStatus.SCHEDULED:
        return e or ev
    d = e['details']
    eff = e['effective_date']
    before = _snapshot(e['employee_id'], eff)
    emp_sets: dict = {}
    assignment: dict = {}
    if e['kind'] in TEMPORARY_KINDS:
        pass  # acting, deputation, suspension and leave of absence change nothing permanent
    elif d.get('designationId'):
        des = Designation.objects.filter(pk=d['designationId']).values('name_en', 'grade').first()
        emp_sets['designation_ref_id'] = d['designationId']
        emp_sets['designation'] = (des and des['name_en']) or d.get('designation')
        if not d.get('grade') and des and des['grade']:
            emp_sets['grade'] = des['grade']
    elif d.get('designation'):
        emp_sets['designation'] = d['designation']
        emp_sets['designation_ref_id'] = None
    if e['kind'] not in TEMPORARY_KINDS:
        if d.get('grade'):
            emp_sets['grade'] = d['grade']
        for key, col in (('branchId', 'branch_id'), ('orgUnitId', 'org_unit_id'), ('managerId', 'manager_id')):
            if key in d:
                assignment[col] = d[key]
        if d.get('employmentType'):
            assignment['employment_type'] = d['employmentType']
        if d.get('workerCategoryId'):
            assignment['worker_category_id'] = d['workerCategoryId']
        if d.get('functionalTitle'):
            emp_sets['functional_title'] = d['functionalTitle']
    if e['kind'] == Kind.CONFIRMATION:
        emp_sets['confirmed_on'] = eff
    if e['kind'] == Kind.SEPARATION:
        emp_sets['status'] = Employee.Status.EXITED
        emp_sets['exit_date'] = eff
    if e['kind'] == Kind.REHIRE:
        emp_sets['status'] = Employee.Status.ACTIVE
        emp_sets['exit_date'] = None
    if emp_sets:
        Employee.objects.filter(pk=e['employee_id']).update(**emp_sets, updated_at=Now())
    # Sign-in ends by itself once the exit date has passed (auth checks employee.exit_date).
    if assignment or e['kind'] == Kind.REHIRE:
        split_assignment(e['employee_id'], eff, assignment, new_period=e['kind'] == Kind.REHIRE)
    jobs = {col: d[key] for key, col in JOB_COLUMNS.items() if d.get(key)} if e['kind'] not in TEMPORARY_KINDS else {}
    if jobs:
        # The level, unit and location are dated on the placement; the record holds the latest.
        people = Employee.objects.for_company(e['company_id']).filter(pk=e['employee_id'])
        own = people.values(*JOB_COLUMNS.values()).get()
        rec = {col: v for col, v in jobs.items() if date_job_column(e['company_id'], e['employee_id'], eff, col, v, own[col])}
        if 'job_level' in rec:
            rec['job_level_since'] = eff
        if rec:
            people.update(**rec, updated_at=Now())
    if e['kind'] == Kind.REHIRE:
        # The exit the person comes back from shows "Rehired" with the date (EV-11).
        last = (EmployeeExit.objects.for_company(e['company_id'])
                .filter(employee_id=e['employee_id'], status=EmployeeExit.Status.COMPLETED, rehired_on__isnull=True)
                .order_by('-completed_at', '-created_at').values_list('id', flat=True).first())
        if last:
            EmployeeExit.objects.for_company(e['company_id']).filter(pk=last).update(rehired_on=eff)

    after = _snapshot(e['employee_id'], eff)
    changes: list[dict] = []

    def push(field: str, label: str, frm, to) -> None:
        if frm != to:
            changes.append({'field': field, 'label': label, 'from': frm, 'to': to})
    push('designation', 'Designation', before['designation'], after['designation'])
    push('grade', 'Grade', before['grade'], after['grade'])
    push('job_level', 'Level', before['job_level'], after['job_level'])
    push('work_location', 'Location', before['work_location'], after['work_location'])
    push('functional_title', 'Functional title', before['functional_title'], after['functional_title'])
    push('business_unit', 'Unit', before['business_unit'], after['business_unit'])
    push('worker_category_id', 'Job status', _name(WorkerCategory, before['worker_category_id']),
         _name(WorkerCategory, after['worker_category_id']))
    for col, label, model in (('branch_id', 'Branch', Branch), ('org_unit_id', 'Department', OrgUnit), ('manager_id', 'Manager', Employee)):
        push(col, label, _name(model, before[col]), _name(model, after[col]))
    et_b, et_a = before['employment_type'], after['employment_type']
    push('employment_type', 'Employment type', EMPLOYMENT.get(et_b, et_b) if et_b else None, EMPLOYMENT.get(et_a, et_a) if et_a else None)
    push('confirmed_on', 'Confirmed on', _s(before['confirmed_on']), _s(after['confirmed_on']))
    push('status', 'Status', before['status'], after['status'])
    company_id = e['company_id']
    record_field_changes(company_id=company_id, employee_id=e['employee_id'], changes=changes, source='career_event',
                         ref_id=e['id'], actor_id=actor_id)
    if before['branch_id'] != after['branch_id'] and before['branch_id'] is not None:
        # Rigo's Reset Income Rule (PS-26): a request to stop the branch's heads, for another HR user to approve.
        from empora.payroll.reset_rules import on_branch_transfer
        on_branch_transfer(company_id=str(company_id), employee_id=str(e['employee_id']), effective=eff,
                           actor_id=actor_id or (str(e['created_by']) if e.get('created_by') else None), event_id=e['id'])
    snap = {('designation_id' if k == 'designation_ref_id' else k):
            (str(v) if k.endswith('_id') and v is not None else _s(v) if isinstance(v, date) else v) for k, v in before.items()}
    CareerEvent.objects.filter(pk=e['id']).update(status=EventStatus.APPLIED, applied_at=Now(), before=snap)
    r = _event(e['id'])
    user_id = user_id_for_employee(e['employee_id'])
    if user_id and e['kind'] != Kind.SEPARATION:
        notify(company_id=company_id, user_id=user_id, template='people.career_event', title=CAREER_LABEL[e['kind']],
               body=career_sentence(e['kind'], after), payload={'eventId': e['id']})
    return r


def _name(model, id_) -> str | None:
    """name_en of a branch, unit or employee; None when there is none (or it no longer exists)."""
    if not id_:
        return None
    return model.objects.filter(pk=id_).values_list('name_en', flat=True).first()


_DETAIL_LINES = (
    # detail key, label, snapshot column it changes (None: no current value), model whose name it shows
    ('designationId', 'Designation', 'designation', Designation), ('designation', 'Designation', 'designation', None),
    ('grade', 'Grade', 'grade', None), ('branchId', 'Branch', 'branch_id', Branch), ('orgUnitId', 'Department', 'org_unit_id', OrgUnit),
    ('managerId', 'Manager', 'manager_id', Employee), ('employmentType', 'Employment type', 'employment_type', None),
    ('separationType', 'Separation type', None, None), ('revisionPercent', 'Revision (%)', None, None),
    ('reason', 'Reason', None, None), ('endDate', 'Until', None, None),
    ('jobLevel', 'Level', 'job_level', None), ('workerCategoryId', 'Job status', 'worker_category_id', WorkerCategory),
    ('workLocation', 'Location', 'work_location', None), ('functionalTitle', 'Functional title', 'functional_title', None),
    ('businessUnit', 'Unit', 'business_unit', None), ('letterNumber', 'Letter number', None, None),
    ('letterDate', 'Letter date', None, None),
)


def career_request(company_id: str, employee_id: str, b: dict) -> tuple[dict, list[dict]]:
    """
    Check a career event as record_career_event would, without writing it, for a maker-checker request (SEC-C-03):
    (the value to store, the from/to lines the approving HR user sees).
    """
    d = parse_details(b.get('details'))
    kind = b['kind']
    eff = _d(b['effectiveDate'])
    emp = Employee.objects.for_company(company_id).filter(pk=employee_id).values('join_date').first()
    if not emp:
        raise NotFoundError('employee not found')
    _check_refs(company_id, employee_id, kind, d)
    _check_blocks(company_id, employee_id, kind, d, eff)
    if kind == Kind.REHIRE:
        assert_may_rehire(company_id, employee_id)
    if emp['join_date'] and eff < emp['join_date'] and kind not in (Kind.HIRE, Kind.NOTE):
        raise BadRequestError('the effective date is before the employee joined')
    if kind == Kind.SEPARATION and CareerEvent.objects.filter(employee_id=employee_id, kind=Kind.SEPARATION,
                                                              status=EventStatus.SCHEDULED).exists():
        raise ConflictError('a separation is already scheduled; cancel it first')
    changes = [{'field': 'kind', 'label': 'Event', 'from': None, 'to': CAREER_LABEL[kind]},
               {'field': 'effectiveDate', 'label': 'Effective date', 'from': None, 'to': eff.isoformat()},
               *detail_changes(d, _snapshot(employee_id, eff))]
    value = {'kind': kind, 'effectiveDate': eff.isoformat(), 'details': d, 'note': b.get('note')}
    if b.get('fileId'):
        value['fileId'] = b['fileId']
    return value, changes


def detail_changes(d: dict, now: dict | None, names: dict | None = None) -> list[dict]:
    """The from/to lines of an event's details against the record `now` (a snapshot; None when not known: the lines
    then have only the new value). `names` caches the names looked up."""
    names = {} if names is None else names

    def name(model, id_):
        if not id_:
            return None
        key = (model.__name__, str(id_))
        if key not in names:
            names[key] = (Designation.objects.filter(pk=id_).values_list('name_en', flat=True).first()
                          if model is Designation else _name(model, id_))
        return names[key]
    out = []
    for key, label, col, model in _DETAIL_LINES:
        if key not in d or (key == 'designation' and 'designationId' in d):
            continue
        frm = now.get(col) if col and now else None
        to = d[key]
        if model is not None:
            to = name(model, to)
            frm = frm if model is Designation else name(model, frm)
        if col == 'employment_type':
            frm, to = EMPLOYMENT.get(frm, frm) if frm else None, EMPLOYMENT.get(to, to)
        out.append({'field': key, 'label': label, 'from': None if frm is None else str(frm), 'to': None if to is None else str(to)})
    return out


def apply_career_request(*, company_id: str, employee_id: str, value: dict, actor_id: str, requested_by: str,
                         request_id: str) -> dict | None:
    """An approved maker-checker career event: recorded (and applied when due) against the approver, maker audited. A
    direct probation confirmation (lifecycle.api.confirm) is applied as the lifecycle module does it."""
    if value.get('source') == 'probation':
        from empora.lifecycle.service import apply_confirmation
        if Employee.objects.filter(pk=employee_id).values_list('confirmed_on', flat=True).first():
            raise ConflictError('this employee is already confirmed')
        apply_confirmation(company_id=company_id, employee_id=employee_id, confirmed_on=_d(value['effectiveDate']), review_id=None,
                           actor_id=actor_id)
        audit('confirm_request', 'employee', actor_id=actor_id, row_id=employee_id,
              after={'confirmedOn': value['effectiveDate'], 'requestedBy': requested_by, 'requestId': request_id})
        return None
    ev = record_career_event(company_id=company_id, employee_id=employee_id, kind=value['kind'], effective_date=value['effectiveDate'],
                             details=value.get('details'), note=value.get('note'), actor_id=actor_id, file_id=value.get('fileId'))
    audit('create', 'career_event', actor_id=actor_id, row_id=ev['id'],
          after={'employeeId': employee_id, 'kind': value['kind'], 'effectiveDate': value['effectiveDate'], 'status': ev['status'],
                 'requestedBy': requested_by, 'requestId': request_id})
    return ev


def career_sentence(kind: str, s: dict) -> str:
    if kind in (Kind.PROMOTION, Kind.DESIGNATION_CHANGE):
        return f"Your designation is now {s['designation'] or '—'}{', grade ' + s['grade'] if s['grade'] else ''}."
    if kind == Kind.GRADE_CHANGE:
        return f"Your grade is now {s['grade'] or '—'}."
    if kind == Kind.CONFIRMATION:
        return 'Your employment has been confirmed. Congratulations!'
    if kind == Kind.TRANSFER:
        return 'Your branch or department has changed. See your profile for details.'
    if kind == Kind.MANAGER_CHANGE:
        return 'Your manager has changed. See your profile for details.'
    if kind == Kind.LEVEL_CHANGE:
        return f"Your level is now {s['job_level'] or '—'}."
    if kind == Kind.FUNCTIONAL_TITLE_CHANGE:
        return f"Your functional title is now {s['functional_title'] or '—'}."
    if kind == Kind.STATUS_CHANGE:
        return 'Your job status has changed. See your profile for details.'
    if kind == Kind.UNIT_TRANSFER:
        return f"Your unit is now {s['business_unit'] or '—'}."
    if kind == Kind.LOCATION_TRANSFER:
        return f"Your work location is now {s['work_location'] or '—'}."
    return 'Your employment record was updated.'


def apply_due_career_events(now: datetime | None = None) -> int:
    """Daily job: apply every scheduled event that has become due, each in its own transaction."""
    today = npt_today(now)
    due = (CareerEvent.objects.filter(status=EventStatus.SCHEDULED)
           .filter(Q(effective_date__lt=today) | (~Q(kind=Kind.SEPARATION) & Q(effective_date=today)))
           .order_by('effective_date', 'created_at').values(*_EVENT_COLS))
    n = 0
    for ev in due:
        with transaction.atomic():
            apply_career_event(_ev(ev), None)
        n += 1
    return n


def cancel_career_event(company_id: str, employee_id: str, event_id: str) -> None:
    """Cancel a scheduled event. A cancelled separation clears the exit date it set."""
    ev = (CareerEvent.objects.for_company(company_id).select_for_update().filter(pk=event_id, employee_id=employee_id)
          .values('kind', 'status').first())
    if not ev:
        raise NotFoundError('event not found')
    if ev['status'] != EventStatus.SCHEDULED:
        raise ConflictError('only a scheduled event can be cancelled; record a new event to change an applied one')
    CareerEvent.objects.filter(pk=event_id).update(status=EventStatus.CANCELLED)
    if ev['kind'] == Kind.SEPARATION:
        Employee.objects.filter(pk=employee_id, status=Employee.Status.ACTIVE).update(exit_date=None, updated_at=Now())
