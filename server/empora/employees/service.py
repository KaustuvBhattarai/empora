"""
The employee master (port of apps/api/src/modules/employees/routes.ts): list, read, sensitive fields, create, edit with
effective-dated assignments and field history, CSV import, assignment history and the employee-visible audit trail.
Everything is scoped to the ACTIVE company; an employee of another company is not found.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import (BooleanField, Case, DateField, Exists, ExpressionWrapper, F, FilteredRelation, Func, OuterRef, Q,
                              Subquery, When)
from django.db.models.functions import Coalesce, Lower, Now, TruncDate

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_manages, assert_not_self, company_id_of, has_role, manages
from empora.core.blind_index import pan_index, pan_index_candidates
from empora.core.bsdate import bs_label
from empora.core.clock import NPT, npt_today
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from empora.people import labour
from empora.core.users import assert_may_close_account
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (AppUser, AuditLog, Branch, CareerEvent, Designation, Employee, EmployeeAssignment, EmployeeExit, EmployeeFamily, OrgUnit, Shift,
                              ShiftAssignment, WorkerCategory)

from empora.shifts.services import default_shift_id

from .filters import EmployeeFilter
from .serializers import EMPLOYMENT_TYPES, EmployeeIn, EmployeeListQuery  # noqa: F401

PAN_RE = r'^\d{9}$'
Status = Employee.Status

PUBLIC_FIELDS = ('id', 'company_id', 'emp_code', 'name_en', 'name_ne', 'gender', 'dob', 'marital_status', 'civil_status', 'join_date', 'exit_date',
                 'designation', 'grade', 'phone', 'email', 'ot_eligible', 'work_from_home', 'weekly_off_days', 'status', 'regime',
                 'ssf_id', 'pf_id', 'cit_id', 'bank_code', 'bank_branch', 'bank_account_last4', 'is_resident', 'remote_area_class',
                 'disability', 'festival_month', 'probation_end', 'created_at', 'has_pan', 'branch_id', 'org_unit_id',
                 'manager_id', 'employment_type', 'shift_id', 'worker_category_id', 'engagement_type', 'contractor_id',
                 'alt_code', 'business_unit', 'cluster', 'work_location', 'job_level', 'job_level_since', 'functional_title',
                 'contract_end', 'pay_mode', 'cit_code', 'cit_amount', 'cit_rate', 'hiring_method', 'hiring_reference',
                 'appointment_letter_no', 'appointment_letter_date', 'personal_email', 'personal_phone', 'work_phone',
                 'work_extension', 'work_mobile', 'has_avatar')
_IDS = ('id', 'company_id', 'branch_id', 'org_unit_id', 'manager_id', 'shift_id', 'worker_category_id', 'contractor_id')

# Specialist admins need the employee list and cards (not PAN, bank or edits) to do payroll and attendance work.
READ_ALL = ('payroll_admin', 'attendance_admin')

# SEC-A-18 (WP9): statutory ids, bank details and the personal fields tax and the law need (date of birth, marital
# status, disability) go to HR and payroll, and to the employee themselves; managers and attendance admins read the
# work fields of the list and the employee page.
PERSONAL_FIELDS = frozenset({'dob', 'marital_status', 'civil_status', 'disability', 'ssf_id', 'pf_id', 'cit_id', 'bank_code', 'bank_branch',
                             'bank_account_last4', 'has_pan', 'regime', 'is_resident', 'remote_area_class', 'festival_month',
                             'pay_mode', 'cit_code', 'cit_amount', 'cit_rate', 'personal_email', 'personal_phone',
                             'hiring_reference'})
PERSONAL_ROLES = ('hr', 'payroll_admin')


def shaped(user: AuthUser, row: dict) -> dict:
    """An employee row as this user may read it (PERSONAL_FIELDS only for HR, payroll and the employee)."""
    if has_role(user, *PERSONAL_ROLES) or (user.employee_id and str(user.employee_id) == row.get('id')):
        return row
    return {k: v for k, v in row.items() if k not in PERSONAL_FIELDS}


def _row(r: dict | None) -> dict | None:
    if r is None:
        return None
    for k in _IDS:
        if r.get(k) is not None:
            r[k] = str(r[k])
    r['weekly_off_days'] = list(r.get('weekly_off_days') or [])
    return r


def public_rows(qs=None, today: date | None = None):
    """Employees as the TS route returns them (PUBLIC_COLS): the record, whether a PAN is on file, today's assignment
    (a LEFT JOIN on the period covering today) and today's shift."""
    today = today or npt_today()
    qs = Employee.objects.all() if qs is None else qs
    shift = ShiftAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=today).values('shift_id')[:1]
    return (qs.annotate(a=FilteredRelation('employee_assignments', condition=Q(employee_assignments__valid__contains=today)))
            .annotate(has_pan=ExpressionWrapper(Q(pan_enc__isnull=False), output_field=BooleanField()),
                      has_avatar=ExpressionWrapper(Q(avatar_file__isnull=False), output_field=BooleanField()),
                      branch_id=F('a__branch_id'), org_unit_id=F('a__org_unit_id'), manager_id=F('a__manager_id'),
                      employment_type=F('a__employment_type'), shift_id=Subquery(shift),
                      # Industrial baseline: contract labour and the worker category stay visible in lists.
                      worker_category_id=F('a__worker_category_id'), engagement_type=F('a__engagement_type'),
                      contractor_id=F('a__contractor_id'))
            .values(*PUBLIC_FIELDS))


def _d(s) -> date | None:
    return date.fromisoformat(s) if isinstance(s, str) else s


_REFS = ((Shift, 'shiftId', 'shift'), (Branch, 'branchId', 'branch'), (OrgUnit, 'orgUnitId', 'org unit'), (Employee, 'managerId', 'manager'),
         (WorkerCategory, 'workerCategoryId', 'job status'))


def validate_refs(company_id: str, b: dict, self_id: str | None = None) -> None:
    """Referenced records (shift, branch, org unit, manager) must belong to the caller's company; dates must be sane."""
    for model, key, label in _REFS:
        if b.get(key) and not model.objects.for_company(company_id).filter(pk=b[key]).exists():
            raise BadRequestError(f'{label} does not exist in your company')
    if b.get('managerId') and self_id and b['managerId'] == self_id:
        raise BadRequestError('an employee cannot be their own manager')
    if b.get('joinDate') and b.get('exitDate') and b['exitDate'] < b['joinDate']:
        raise BadRequestError('exit date cannot be before join date')
    if b.get('probationEnd') and b.get('joinDate') and b['probationEnd'] < b['joinDate']:
        raise BadRequestError('probation end cannot be before join date')
    if b.get('contractEnd') and b.get('joinDate') and b['contractEnd'] < b['joinDate']:
        raise BadRequestError('contract end cannot be before join date')
    # Labour Act 2074 Sec 13: at most six months of probation (empora.people.labour).
    labour.check_probation_end(_d(b.get('joinDate')), _d(b.get('probationEnd')))


def link_designation(employee_id: str) -> None:
    """Keep designation_id in step with the free-text designation: link it to the catalogue entry of the same name, if any."""
    match = (Designation.objects.filter(company=OuterRef('company'), name_en__iexact=OuterRef('designation'))
             .order_by('-active').values('id')[:1])
    Employee.objects.filter(pk=employee_id).update(designation_ref=Subquery(match))


def pan_owner(company_id: str, pan: str, except_id: str | None = None) -> str | None:
    """emp_code of the employee already holding this PAN in the company (other than except_id), via the blind index."""
    qs = Employee.objects.for_company(company_id).filter(pan_bidx__in=pan_index_candidates(pan))
    if except_id:
        qs = qs.exclude(pk=except_id)
    return qs.values_list('emp_code', flat=True).first()


def assert_pan_free(company_id: str, pan: str, except_id: str | None = None) -> None:
    owner = pan_owner(company_id, pan, except_id)
    if owner:
        raise ConflictError(f'this PAN is already recorded for employee {owner}')


def _list_query(query: dict | None) -> dict:
    return plain(validate(EmployeeListQuery, {k: v for k, v in (query or {}).items() if v not in (None, '')}))


def current_or_latest_placement(on: date):
    """The employee's assignment on a date, else their latest one, so someone who has left keeps the branch and
    department they last worked in. A subquery base on OuterRef('pk'): `.values('branch_id')[:1]`."""
    return (EmployeeAssignment.objects.filter(employee=OuterRef('pk'))
            .order_by(ExpressionWrapper(Q(valid__contains=on), output_field=BooleanField()).desc(),
                      Func(F('valid'), function='lower', output_field=DateField()).desc()))


def joined_on():
    """When someone joined: the join date, or the day their record was created when none is set (Insights' count)."""
    return Coalesce('join_date', TruncDate('created_at', tzinfo=NPT))


def exited_on():
    """When someone left: the exit date, or the day the record was marked exited when none is set (Insights' count)."""
    return Case(When(exit_date__isnull=False, then=F('exit_date')),
                When(status=Employee.Status.EXITED, then=TruncDate('updated_at', tzinfo=NPT)),
                default=None, output_field=DateField())


def with_placement_and_dates(qs, on: date):
    """Employees with `placed_branch`, `placed_unit` (current_or_latest_placement), `joined` and `exited`: the facts
    Insights counts people by, so a list filtered on them shows exactly the people behind an Insights number."""
    placement = current_or_latest_placement(on)
    return qs.annotate(placed_branch=Subquery(placement.values('branch_id')[:1]),
                       placed_unit=Subquery(placement.values('org_unit_id')[:1]),
                       joined=joined_on(), exited=exited_on())


def units_under(company_id: str, unit_id: str) -> set[str]:
    """A department and every unit below it in the company's org tree (small: one query, walked here)."""
    children: dict[str, list[str]] = {}
    for uid, parent in OrgUnit.objects.for_company(company_id).values_list('id', 'parent_id'):
        if parent:
            children.setdefault(str(parent), []).append(str(uid))
    out, todo = set(), [str(unit_id)]
    while todo:
        u = todo.pop()
        if u not in out:
            out.add(u)
            todo.extend(children.get(u, ()))
    return out


def employees_queryset(user: AuthUser, query: dict | None = None):
    """The employee list as a queryset (values rows in the PUBLIC_COLS shape, ordered by code): HR and the payroll and
    attendance admins see the whole active company; a manager the people they manage and themselves. Branch,
    department and join or exit dates narrow it the way Insights counts people."""
    if not has_role(user, 'hr', 'manager', *READ_ALL):
        raise ForbiddenError(f"requires role {' or '.join(('hr', 'manager', *READ_ALL))}")
    q = _list_query(query)
    if q.get('pan') and not has_role(user, 'hr'):
        raise ForbiddenError('PAN lookup requires HR')
    company_id = company_id_of(user)
    qs = with_placement_and_dates(Employee.objects.for_company(company_id), npt_today())
    if not has_role(user, 'hr', *READ_ALL):
        qs = qs.filter(Q(pk=user.employee_id) | manages(user.employee_id)) if user.employee_id else qs.none()
    if q.get('orgUnitId'):
        # A department of another company has no units here: the list is empty, never another company's people.
        qs = (qs.filter(placed_unit=q['orgUnitId']) if q.get('orgUnitOnly')
              else qs.filter(placed_unit__in=units_under(company_id, q['orgUnitId'])))
    # Job status and outsourced company: today's placement, or the last one of someone who has left (like the branch).
    placement = current_or_latest_placement(npt_today())
    for key, col in (('workerCategoryId', 'worker_category_id'), ('contractorId', 'contractor_id')):
        if q.get(key):
            qs = qs.annotate(**{f'placed_{col}': Subquery(placement.values(col)[:1])}).filter(**{f'placed_{col}': q[key]})
    if q.get('jobStatus'):
        running = Q(probation_end__gte=npt_today())
        qs = (qs.annotate(placed_category=Subquery(placement.values('worker_category_id')[:1]))
              .filter(Q(placed_category__isnull=True) & (running if q['jobStatus'] == 'probation' else ~running)))
    if q.get('province'):
        qs = qs.filter(placed_branch__in=Branch.objects.for_company(company_id).filter(province__iexact=q['province']).values('id'))
    if q.get('jobFamilyId'):
        qs = qs.filter(designation_ref__job_family_id=q['jobFamilyId'])
    if q.get('levelMismatch'):
        from empora.people.job_architecture import level_mismatch
        qs = qs.filter(pk__in=level_mismatch(company_id))
    rows = public_rows(qs).annotate(retired=retired_expr(company_id))
    return EmployeeFilter(q, queryset=rows).qs.order_by(*_ordering(q.get('sort'), q.get('order')))


def retired_expr(company_id: str):
    """Left by retirement (Rigo's Retired state): an exit of that kind, or a separation in the career history recorded
    as one. Only counts for someone whose record is exited."""
    exit_ = EmployeeExit.objects.for_company(company_id).filter(employee=OuterRef('pk'), kind='retirement').exclude(status='cancelled')
    event = CareerEvent.objects.for_company(company_id).filter(employee=OuterRef('pk'), kind='separation', status='applied',
                                       details__separationType='retirement')
    return ExpressionWrapper(Q(status=Employee.Status.EXITED) & (Exists(exit_) | Exists(event)), output_field=BooleanField())


# The employees page's sort columns (UX-008). Names sort without regard to case; empty dates go last either way.
_SORTS = {'code': F('emp_code'), 'name': Lower('name_en'), 'joined': F('join_date'), 'left': F('exit_date'),
          'status': F('status')}


def _ordering(sort: str | None, order: str | None) -> list:
    """The column asked for, then the code and the id, so the order is total and pages never overlap or skip anyone."""
    expr = _SORTS.get(sort or 'code', _SORTS['code'])
    first = expr.desc(nulls_last=True) if order == 'desc' else expr.asc(nulls_last=True)
    return [first, F('emp_code').asc(), F('id').asc()]


def _audit_pan_lookup(user: AuthUser, query: dict | None, matches: int) -> None:
    if (query or {}).get('pan'):
        audit('pan_lookup', 'employee', actor_id=user.id, after={'matches': matches})


def list_employees(user: AuthUser, query: dict | None = None) -> list[dict]:
    """HR (and the payroll and attendance admins, read-only) list the whole company; a manager lists the people they
    manage and themselves."""
    qs = employees_queryset(user, query)
    out = [shaped(user, _row(r)) for r in qs]
    _audit_pan_lookup(user, query, len(out))
    return out


DEFAULT_PAGE_SIZE = 50


def page_of_employees(user: AuthUser, query: dict | None = None) -> dict:
    """One page of the same list with the total (the employees page; PERF-004: 6,029 people were 2.7 MB in one
    answer). A page past the end, after a filter narrowed the list, gives the last page."""
    q = _list_query(query)
    qs = employees_queryset(user, query)
    size = q.get('pageSize') or DEFAULT_PAGE_SIZE
    total = qs.count()
    page = min(q.get('page') or 1, max(1, -(-total // size)))
    rows = with_names(company_id_of(user), [shaped(user, _row(r)) for r in qs[(page - 1) * size:page * size]])
    _audit_pan_lookup(user, query, total)
    return {'employees': rows, 'total': total, 'page': page, 'pageSize': size}


def _names(company_id: str) -> dict[str, dict[str, str]]:
    """Branch, department and job status names, and the branch's province, by id (each a small list)."""
    out = {key: {str(k): v for k, v in model.objects.for_company(company_id).values_list('id', 'name_en')}
           for key, model in (('branch', Branch), ('unit', OrgUnit), ('category', WorkerCategory))}
    out['province'] = {str(k): v for k, v in Branch.objects.for_company(company_id).values_list('id', 'province')}
    return out


def with_names(company_id: str, rows: list[dict]) -> list[dict]:
    """The list's rows with the names of their branch, department and job status and the branch's province (the
    region), as Rigo's list shows them."""
    n = _names(company_id)
    for r in rows:
        r.update(branch_name=n['branch'].get(r.get('branch_id') or ''), org_unit_name=n['unit'].get(r.get('org_unit_id') or ''),
                 worker_category_name=n['category'].get(r.get('worker_category_id') or ''),
                 province=n['province'].get(r.get('branch_id') or ''))
    return rows


# The CSV of the list: what the page shows and the placement, by name. Personal fields (PERSONAL_FIELDS) stay out
# whoever exports, so a manager's export and HR's hold the same kind of data.
EXPORT_COLUMNS = [{'key': k, 'header': h} for k, h in (
    ('emp_code', 'Employee code'), ('name_en', 'Name'), ('name_ne', 'Name in Nepali'), ('designation', 'Designation'),
    ('branch', 'Branch'), ('department', 'Department'), ('employment_type', 'Employment type'), ('email', 'Email'),
    ('phone', 'Phone'), ('joined_bs', 'Joined (BS)'), ('join_date', 'Joined (AD)'), ('left_bs', 'Left (BS)'),
    ('exit_date', 'Left (AD)'), ('status', 'Status'),
    # Rigo's list columns (CH-4), downloaded when shown.
    ('job_level', 'Level'), ('worker_category', 'Job status'), ('alt_code', 'Second employee number'),
    ('business_unit', 'Unit'), ('work_location', 'Location'), ('province', 'Region'), ('cluster', 'Cluster'),
    ('functional_title', 'Functional title'))]
# Without ?columns= the download keeps the columns it always had.
_DEFAULT_EXPORT = [c for c in EXPORT_COLUMNS if c['key'] in (
    'emp_code', 'name_en', 'name_ne', 'designation', 'branch', 'department', 'employment_type', 'email', 'phone', 'joined_bs',
    'join_date', 'left_bs', 'exit_date', 'status')]


def export_columns(query: dict | None) -> list[dict]:
    """The download's columns: those named in ?columns= (the ones the page shows), in that order; unknown keys are
    left out. The employee code always comes first, so every row can be told apart."""
    asked = [k.strip() for k in str((query or {}).get('columns') or '').split(',') if k.strip()]
    if not asked:
        return _DEFAULT_EXPORT
    by_key = {c['key']: c for c in EXPORT_COLUMNS}
    keys = list(dict.fromkeys(['emp_code', *[k for k in asked if k in by_key]]))
    return [by_key[k] for k in keys]


def export_employees(user: AuthUser, query: dict | None = None):
    """The filtered, sorted list for a CSV download (PERF-004): rows are read from a cursor in chunks while the answer
    is sent, never held whole. Audited with the filters and the number of rows (a PAN lookup is noted, its value not
    kept)."""
    q = _list_query(query)
    qs = employees_queryset(user, query)
    company_id = company_id_of(user)
    n = _names(company_id)
    filters = {k: v for k, v in q.items() if k not in ('page', 'pageSize', 'format', 'pan', 'columns')}
    audit('export', 'employee', actor_id=user.id,
          after={'rows': qs.count(), 'filters': filters, **({'panLookup': True} if q.get('pan') else {})})

    def rows():
        for r in qs.iterator(chunk_size=500):
            r = _row(r)
            yield {**r, 'branch': n['branch'].get(r['branch_id'] or ''), 'department': n['unit'].get(r['org_unit_id'] or ''),
                   'worker_category': n['category'].get(r['worker_category_id'] or ''),
                   'province': n['province'].get(r['branch_id'] or ''), 'status': 'retired' if r.get('retired') else r['status'],
                   'joined_bs': bs_label(r['join_date']), 'left_bs': bs_label(r['exit_date'])}
    return rows()


def _public(id_: str, company_id: str | None = None) -> dict | None:
    qs = Employee.objects.filter(pk=id_) if company_id is None else Employee.objects.for_company(company_id).filter(pk=id_)
    return _row(public_rows(qs).first())


def get_employee(user: AuthUser, id_: str) -> dict:
    """One employee for the employee page: the list row plus the names of today's branch, department and manager
    (audit 04 §13 B9: the page showed ids, and no current manager or department)."""
    id_ = parse_uuid(str(id_))
    if not has_role(user, *READ_ALL):
        assert_manages(user, id_)
    emp = _public(id_, user.company_id)
    if not emp:
        raise NotFoundError('employee not found')
    from empora.field.remote_area import class_on
    # The remote area class the person's work-site posting gives them today (AT-19), beside the class on their record.
    return {**shaped(user, emp), **placement_names(user.company_id, emp), **record_facts(user.company_id, emp),
            'site_remote_area_class': class_on(user.company_id, str(emp['id']), npt_today())}


def record_facts(company_id: str, emp: dict) -> dict:
    """What the record's header and Job card show beyond the row (CH-5): the service period (to today, or to the exit
    date of someone who has left), the job status (the worker category, else Probation while probation runs), the
    department and sub-department, the branch's province (the region) and how many people report to them."""
    from empora.core.bsdate import service_period
    today = npt_today()
    left = emp['exit_date'] and (emp['status'] == Status.EXITED or emp['exit_date'] < today)
    joined = emp['join_date']
    period = service_period(joined, emp['exit_date'] if left else today) if joined else None
    category = (WorkerCategory.objects.for_company(company_id).filter(pk=emp['worker_category_id']).values_list('name_en', flat=True)
                .first() if emp.get('worker_category_id') else None)
    on_probation = bool(emp['probation_end'] and emp['probation_end'] >= today)
    units = {str(r['id']): r for r in OrgUnit.objects.for_company(company_id).values('id', 'name_en', 'kind', 'parent_id')}
    dept = sub = None
    unit = units.get(emp['org_unit_id'] or '')
    if unit:
        # The nearest department above (or the unit itself): a team or section under it is the sub-department.
        cur, seen = unit, set()
        while cur and cur['kind'] != 'department' and cur['parent_id'] and str(cur['id']) not in seen:
            seen.add(str(cur['id']))
            cur = units.get(str(cur['parent_id']))
        dept = cur['name_en'] if cur and cur['kind'] == 'department' else unit['name_en']
        sub = unit['name_en'] if dept != unit['name_en'] else None
    province = (Branch.objects.for_company(company_id).filter(pk=emp['branch_id']).values_list('province', flat=True).first()
                if emp.get('branch_id') else None)
    reports = (EmployeeAssignment.objects.for_company(company_id)
               .filter(manager_id=emp['id'], valid__contains=today, employee__status=Status.ACTIVE).count())
    return {'service_period': period, 'job_status': category or ('Probation' if on_probation else None),
            'department_name': dept, 'sub_department_name': sub, 'branch_province': province, 'direct_reports': reports}


def placement_names(company_id: str, emp: dict) -> dict:
    def name(model, pk):
        return model.objects.for_company(company_id).filter(pk=pk).values_list('name_en', flat=True).first() if pk else None
    return {'branch_name': name(Branch, emp['branch_id']), 'org_unit_name': name(OrgUnit, emp['org_unit_id']),
            'manager_name': name(Employee, emp['manager_id']),
            'worker_category_name': name(WorkerCategory, emp.get('worker_category_id'))}


def _require_hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def sensitive(user: AuthUser, id_: str) -> dict:
    """Sensitive fields (PAN, full bank account) decrypted on demand, HR only, audited."""
    _require_hr(user)
    id_ = parse_uuid(str(id_))
    row = Employee.objects.for_company(user.company_id).filter(pk=id_).values('pan_enc', 'bank_account_enc').first()
    if not row:
        raise NotFoundError('employee not found')
    audit('read_sensitive', 'employee', actor_id=user.id, row_id=id_)
    c = field_cipher()
    return {'pan': c.decrypt(bytes(row['pan_enc']), f'employee:{id_}:pan') if row['pan_enc'] else None,
            'bankAccount': c.decrypt(bytes(row['bank_account_enc']), f'employee:{id_}:bank') if row['bank_account_enc'] else None}


def _audit_fields(b: dict) -> dict:
    """What the audit log keeps of an employee change: which fields, never their values (WP6 part 1). The audit log is
    immutable and kept longer than the record itself, so a name, date of birth, phone or bank detail copied into it
    could never be corrected or deleted. The values, masked where secret, are in the record's field history
    (employee_field_history), which the profile's History tab shows."""
    return {'fields': sorted(k for k, v in b.items() if v is not None and v != '')}


def _secrets(id_: str, b: dict) -> dict:
    """Encrypted PAN (with its blind index) and bank account for an employee row; the AAD names the row."""
    c = field_cipher()
    out = {}
    if b.get('pan'):
        out.update(pan_enc=c.encrypt(b['pan'], f'employee:{id_}:pan'), pan_bidx=pan_index(b['pan']))
    if b.get('bankAccount'):
        out.update(bank_account_enc=c.encrypt(b['bankAccount'], f'employee:{id_}:bank'), bank_account_last4=b['bankAccount'][-4:])
    return out


def create_employee(user: AuthUser, body: dict) -> str:
    from empora.lifecycle.service import auto_start_onboarding
    _require_hr(user)
    company_id = company_id_of(user)
    b = clean_body(plain(validate(EmployeeIn, body)))
    _require_gender_and_dob(b)
    validate_refs(company_id, b)
    if b.get('pan'):
        assert_pan_free(company_id, b['pan'])
    with transaction.atomic():
        id_ = insert_employee(company_id, b, actor_id=user.id)
        from empora.company_settings.numbering import note_code_used
        note_code_used(company_id, b['empCode'])
        audit('create', 'employee', actor_id=user.id, row_id=id_, after=_audit_fields(b))
        if b.get('photoFileId'):
            from empora.people.service import set_avatar
            set_avatar(user, id_, b['photoFileId'])
        auto_start_onboarding(company_id, id_, b.get('joinDate') or npt_today().isoformat(), user.id)
    return id_


def next_employee_code(user: AuthUser) -> dict:
    """GET /employees/next-code (HR): the code the company's numbering offers for a new employee."""
    _require_hr(user)
    from empora.company_settings.numbering import next_code
    return next_code(company_id_of(user))


def next_employee_code(user: AuthUser) -> dict:
    """GET /employees/next-code (HR): the code the company's numbering offers for a new employee."""
    _require_hr(user)
    from empora.company_settings.numbering import next_code
    return next_code(company_id_of(user))


def _require_gender_and_dob(b: dict) -> None:
    """Adding someone needs their gender and date of birth, as in Rigo (CH-2): the tax rebate for women and the
    retirement date depend on them. Records from an import keep what the sheet has."""
    issues = [{'path': k, 'message': m} for k, m in (
        ('gender', 'Choose the gender: the income tax rebate for women depends on it'),
        ('dob', 'Enter the date of birth: the retirement date and the age rules depend on it')) if not b.get(k)]
    if issues:
        raise ValidationError(issues)


# Fields of the record that the form, the import or both set when a person is added (beyond the ones named below).
_CREATE_EXTRA = [('contractEnd', 'contract_end'), ('payMode', 'pay_mode'), ('citCode', 'cit_code'), ('citAmount', 'cit_amount'),
                 ('citRate', 'cit_rate'), ('personalEmail', 'personal_email'), ('personalPhone', 'personal_phone'),
                 ('workPhone', 'work_phone'), ('hiringMethod', 'hiring_method'), ('hiringReference', 'hiring_reference'),
                 ('appointmentLetterNo', 'appointment_letter_no'), ('appointmentLetterDate', 'appointment_letter_date'),
                 ('workExtension', 'work_extension'), ('workMobile', 'work_mobile')]


def insert_employee(company_id: str, b: dict, *, actor_id: str | None, exit_date: date | None = None) -> str:
    """A new employee (create_employee and the basic-info import, empora.imports.basic): the record, PAN and bank account
    encrypted, the first placement from the join date (branch, department, manager, employment type and worker
    category), the shift, the designation linked to the catalogue and the hire event. `exit_date` adds someone who has
    already left (kept for the record). Call inside a transaction; the caller audits."""
    from empora.people.career import record_career_event
    emp = Employee.objects.create(
        company_id=company_id, emp_code=b['empCode'], name_en=b['nameEn'], name_ne=b.get('nameNe'), gender=b.get('gender'),
        dob=b.get('dob'), marital_status=b.get('maritalStatus') or _tax_status_of(b.get('civilStatus')), civil_status=b.get('civilStatus'),
        join_date=b.get('joinDate'), designation=b.get('designation'),
        grade=b.get('grade'), phone=b.get('phone'), email=b.get('email'), ot_eligible=b.get('otEligible', True),
        weekly_off_days=b.get('weeklyOffDays', [6]), regime=b.get('regime', Employee.Regime.SSF), ssf_id=b.get('ssfId'),
        pf_id=b.get('pfId'), cit_id=b.get('citId'), bank_code=b.get('bankCode'), bank_branch=b.get('bankBranch'),
        is_resident=b.get('isResident', True), remote_area_class=b.get('remoteAreaClass'), disability=b.get('disability', False),
        festival_month=b.get('festivalMonth'), probation_end=b.get('probationEnd'), work_from_home=b.get('workFromHome', False),
        **({'status': Employee.Status.EXITED, 'exit_date': exit_date} if exit_date else {}),
        **{col: b.get(k) for k, col in (*_MASTER_EXTRA, *_CREATE_EXTRA) if b.get(k) is not None})
    id_ = str(emp.pk)
    secrets = _secrets(id_, b)
    if secrets:
        Employee.objects.filter(pk=id_).update(**secrets)
    frm = _d(b.get('joinDate')) or npt_today()
    EmployeeAssignment.objects.create(employee_id=id_, valid=DateRange(frm, None), branch_id=b.get('branchId'),
                                      org_unit_id=b.get('orgUnitId'), manager_id=b.get('managerId'),
                                      employment_type=b.get('employmentType') or EmployeeAssignment.EmploymentType.REGULAR,
                                      worker_category_id=b.get('workerCategoryId'))
    # Without a shift, the company's default shift (RigoHR "Default Shift", AT-12) from the join date.
    shift_id = b.get('shiftId') or default_shift_id(company_id)
    if shift_id:
        ShiftAssignment.objects.create(employee_id=id_, shift_id=shift_id, valid=DateRange(frm, None))
    if b.get('designation'):
        link_designation(id_)
    # The parents named when the person is added go to Family (the form's father's and mother's names, the import's).
    for rel, key in (('father', 'fatherName'), ('mother', 'motherName')):
        if b.get(key):
            EmployeeFamily.objects.create(employee_id=id_, name=b[key][:120], relation=rel)
    details = {**({'designation': b['designation']} if b.get('designation') else {}), **({'grade': b['grade']} if b.get('grade') else {})}
    record_career_event(company_id=company_id, employee_id=id_, kind='hire', effective_date=frm, details=details, actor_id=actor_id)
    return id_


def _tax_status_of(civil: str | None) -> str | None:
    """The tax status a marital status suggests when none is given: married files as a couple, anyone else as single."""
    return None if not civil else 'couple' if civil == 'married' else 'single'


_PATCH_MAP = [
    ('empCode', 'emp_code'), ('nameEn', 'name_en'), ('nameNe', 'name_ne'), ('gender', 'gender'), ('dob', 'dob'), ('maritalStatus', 'marital_status'),
    ('civilStatus', 'civil_status'),
    ('joinDate', 'join_date'), ('exitDate', 'exit_date'), ('designation', 'designation'), ('grade', 'grade'), ('phone', 'phone'), ('email', 'email'),
    ('otEligible', 'ot_eligible'), ('workFromHome', 'work_from_home'), ('weeklyOffDays', 'weekly_off_days'), ('regime', 'regime'),
    ('ssfId', 'ssf_id'), ('pfId', 'pf_id'), ('citId', 'cit_id'), ('bankCode', 'bank_code'), ('bankBranch', 'bank_branch'),
    ('isResident', 'is_resident'), ('remoteAreaClass', 'remote_area_class'), ('disability', 'disability'), ('festivalMonth', 'festival_month'),
    ('probationEnd', 'probation_end'), ('payMode', 'pay_mode'), ('citCode', 'cit_code'), ('citAmount', 'cit_amount'),
    ('citRate', 'cit_rate'), ('contractEnd', 'contract_end'), ('hiringMethod', 'hiring_method'),
    ('hiringReference', 'hiring_reference'), ('appointmentLetterNo', 'appointment_letter_no'),
    ('appointmentLetterDate', 'appointment_letter_date'), ('personalEmail', 'personal_email'),
    ('personalPhone', 'personal_phone'), ('workPhone', 'work_phone'), ('workExtension', 'work_extension'),
    ('workMobile', 'work_mobile'),
]
# Group structure and the second employee number: set on the form and in the CSV import, edited like any other field.
_MASTER_EXTRA = [
    ('altCode', 'alt_code'), ('businessUnit', 'business_unit'), ('cluster', 'cluster'), ('workLocation', 'work_location'),
    ('jobLevel', 'job_level'), ('jobLevelSince', 'job_level_since'), ('functionalTitle', 'functional_title'),
]
_PATCH_MAP += _MASTER_EXTRA


def _move_shift(id_: str, shift_id: str | None, today: date) -> None:
    """Effective-dated: the current shift ends yesterday and the new one starts today (no new one when cleared)."""
    periods = ShiftAssignment.objects.filter(employee_id=id_)
    cur = periods.filter(valid__contains=today, valid__startswith__lt=today).values_list('valid', flat=True).first()
    if cur:
        periods.filter(valid__contains=today, valid__startswith__lt=today).update(valid=DateRange(cur.lower, today))
    periods.filter(valid__startswith=today).delete()
    if shift_id:
        ShiftAssignment.objects.create(employee_id=id_, shift_id=shift_id, valid=DateRange(today, None))


def _norm(v) -> str | None:
    return None if v in (None, '') else str(v)


# Optional text and choice fields: an empty string clears them, as null does (audit 04 §13 A2).
_CLEARABLE = ('nameNe', 'designation', 'grade', 'phone', 'email', 'ssfId', 'pfId', 'citId', 'bankCode', 'bankBranch', 'gender',
              'maritalStatus', 'civilStatus', 'altCode', 'businessUnit', 'cluster', 'workLocation', 'jobLevel', 'functionalTitle', 'payMode',
              'citCode', 'hiringMethod', 'hiringReference', 'appointmentLetterNo', 'personalEmail', 'personalPhone', 'workPhone',
              'workExtension', 'workMobile')


def clean_body(b: dict) -> dict:
    out = {k: (None if k in _CLEARABLE and v == '' else v) for k, v in b.items()}
    for k in ('citAmount', 'citRate'):      # 1500 and 1500.00 are the same amount (no change in history)
        if isinstance(out.get(k), Decimal):
            out[k] = out[k].quantize(Decimal('0.01'))
    return out


# Job and placement are changed through effective-dated career events (people.career), never by editing the record, so
# the history stays dated, the assignment keeps what did not change (its probation end too) and maker-checker applies
# (SEC-C-03, audit 04 §1 and §13 A1). The exit date is set by recording an exit, so clearance runs first.
_PLACEMENT = (('designation', 'designation', 'Designation'), ('grade', 'grade', 'Grade'),
              ('employmentType', 'employment_type', 'Employment type'), ('branchId', 'branch_id', 'Branch'),
              ('orgUnitId', 'org_unit_id', 'Department'), ('managerId', 'manager_id', 'Manager'))


def _refuse_placement_and_exit(company_id: str, b: dict, before: dict) -> None:
    from empora.features.service import feature_on
    job = [label for k, col, label in _PLACEMENT if k in b and _norm(b[k]) != _norm(before[col])]
    if job:
        raise ConflictError(f"{', '.join(job)} {'is' if len(job) == 1 else 'are'} changed in the employee's career history, so the "
                            'change is dated and, with maker-checker on, gets a second HR approval: record a promotion, transfer '
                            'or designation, grade, manager or employment type change there')
    if 'exitDate' in b and _norm(b['exitDate']) != _norm(before['exit_date']):
        if b['exitDate'] is None:
            raise ConflictError('to undo an exit, cancel it under Exits (or cancel the scheduled separation in the career history); '
                                'someone who has left comes back with a rejoining in the career history')
        if feature_on(company_id, 'lifecycle'):
            raise ConflictError('the exit date is set by recording an exit under Exits, so clearance runs before the person leaves '
                                'and, with maker-checker on, a second HR approval is needed')
        raise ConflictError("the exit date is set by recording a separation in the employee's career history (with maker-checker "
                            'on, a second HR approval is needed)')


def update_employee(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /employees/:id: only the fields sent, and of those only what changed, is written and goes to field history
    (a save that changes nothing writes nothing). Job, placement and exit date changes are refused with where to make
    them (_refuse_placement_and_exit); unchanged values sent back are fine."""
    from empora.people.service import people_policy
    _require_hr(user)
    id_ = parse_uuid(str(id_))
    company_id = company_id_of(user)
    assert_not_self(user, id_, "another HR user must change your own employee record (use My profile to request a change)")
    b = clean_body(plain(validate(EmployeeIn, body, partial=True)))
    validate_refs(company_id, b, id_)
    before = _public(id_, company_id)
    if not before:
        raise NotFoundError('employee not found')
    _refuse_placement_and_exit(company_id, b, before)
    if people_policy(company_id)['makerChecker']:
        _maker_checked(b, before)
    join = _d(b['joinDate']) if b.get('joinDate') else (before['join_date'] if 'joinDate' not in b else None)
    if join and before['exit_date'] and before['exit_date'] < join:
        raise BadRequestError('join date cannot be after the exit date')
    probation_end = _d(b['probationEnd']) if b.get('probationEnd') else (before['probation_end'] if 'probationEnd' not in b else None)
    if join and probation_end and probation_end < join:
        raise BadRequestError('probation end cannot be before join date')
    if 'probationEnd' in b or 'joinDate' in b:
        # Only when either date changes, so a probation end recorded before the rule never blocks other edits.
        labour.check_probation_end(join, probation_end)
    return apply_employee_patch(company_id, id_, b, before, actor_id=user.id)


def apply_employee_patch(company_id: str, id_: str, b: dict, before: dict, *, actor_id: str | None, source: str = 'hr_edit',
                         ref_id: str | None = None, audit_extra: dict | None = None) -> dict:
    """Write what b changes on the record (only the fields sent and changed, PAN and the bank account when given), with
    field history (masked where secret), the audit entry and the bank-change notice to the employee. The caller has made
    its checks (update_employee; the account and selective imports, source 'import'). Returns the row after."""
    from empora.people.history import diff_employee_rows, record_field_changes
    with transaction.atomic():
        sets = {col: b[k] for k, col in _PATCH_MAP if k in b and k != 'exitDate' and _norm(b[k]) != _norm(before[col])}
        if b.get('pan'):
            assert_pan_free(company_id, b['pan'], id_)
        sets.update(_secrets(id_, b))
        today = npt_today()
        shift_changed = 'shiftId' in b and _norm(b['shiftId']) != _norm(before['shift_id'])
        if not sets and not shift_changed:
            return before
        if sets:
            Employee.objects.filter(pk=id_).update(**sets, updated_at=Now())
            if 'weekly_off_days' in sets:
                from empora.attendance.weekly_off_setup import column_edited
                column_edited(company_id, id_, sets['weekly_off_days'], actor_id)
        if shift_changed:
            _move_shift(id_, b['shiftId'], today)
        after_row = _public(id_)
        changes = diff_employee_rows(before, after_row)
        if b.get('pan'):
            changes.append({'field': 'pan', 'label': 'PAN', 'from': 'Recorded' if before['has_pan'] else None, 'to': f"•••• {b['pan'][-4:]}"})
            changes = [x for x in changes if x['field'] != 'has_pan']
        record_field_changes(company_id=company_id, employee_id=id_, changes=changes, source=source, actor_id=actor_id, ref_id=ref_id)
        audit('update', 'employee', actor_id=actor_id, row_id=id_,
              after={'fields': sorted(k for k, v in b.items() if (k in ('pan', 'bankAccount') and v) or _changed(k, v, before)),
                     **(audit_extra or {})})
        if b.get('bankAccount') or any(_norm(b[k]) != _norm(before[col]) for k, col in _BANK_FIELDS if k in b):
            from empora.people.profile import notify_bank_change
            notify_bank_change(company_id, id_)
    return after_row


_COLUMN = {**dict(_PATCH_MAP), 'shiftId': 'shift_id'}


def _changed(key: str, value, before: dict) -> bool:
    col = _COLUMN.get(key)
    return col is not None and _norm(value) != _norm(before.get(col))


# Employee-form fields that need a second HR approval while people.policy.makerChecker is on (SEC-A-04): PAN and bank
# details, changed as profile requests instead. (Job, placement and exit date are refused for everyone above.)
_BANK_FIELDS = (('bankCode', 'bank_code'), ('bankBranch', 'bank_branch'), ('payMode', 'pay_mode'))


def _maker_checked(b: dict, before: dict) -> None:
    if b.get('pan') or b.get('bankAccount') or any(k in b and _norm(b[k]) != _norm(before[col]) for k, col in _BANK_FIELDS):
        raise ConflictError("PAN and bank account changes need a second HR approval: edit them under the employee's profile (ID "
                            'documents, Bank account)')


def parse_csv(text: str) -> list[list[str]]:
    """RFC 4180 CSV (quotes, escaped quotes, CRLF) with the csv module; rows with nothing but blanks are dropped."""
    return [r for r in csv.reader(io.StringIO(text, newline='')) if any(f.strip() != '' for f in r)]


def import_csv(user: AuthUser, text: str | None, *, dry_run: bool = False) -> tuple[int, dict]:
    """The older CSV endpoint (text/csv or {"csv": "..."}; plan §13.8), kept for API callers: snake_case columns, every
    row checked and nothing written while any has an error, no job kept. New employees are written as the import jobs
    write them (insert_employee); HR's sheets go through those jobs (empora.imports), which take Rigo's columns, .xlsx
    and placement. Returns (http status, body) as the TS route."""
    _require_hr(user)
    if not text:
        raise BadRequestError('send CSV as text/csv body or {"csv": "..."}')
    data = parse_csv(text.lstrip('﻿') if text.startswith('﻿') else text)
    if len(data) < 2:
        raise BadRequestError('CSV needs a header row and at least one data row')
    if len(data) > 5001:
        raise BadRequestError('CSV has more than 5,000 data rows; split the file')
    header = [h.strip() for h in data[0]]
    for h in ('emp_code', 'name_en'):
        if h not in header:
            raise BadRequestError(f'missing column {h}')
    errors: list[dict] = []
    valid: list[dict] = []
    columns = {'nameNe': 'name_ne', 'gender': 'gender', 'dob': 'dob', 'maritalStatus': 'marital_status', 'joinDate': 'join_date',
               'designation': 'designation', 'grade': 'grade', 'phone': 'phone', 'email': 'email', 'regime': 'regime',
               'ssfId': 'ssf_id', 'pan': 'pan', 'bankCode': 'bank_code', 'bankBranch': 'bank_branch', 'bankAccount': 'bank_account',
               **{k: col for k, col in _MASTER_EXTRA}}
    for i in range(1, len(data)):
        rec = {h: (data[i][j].strip() if j < len(data[i]) else '') for j, h in enumerate(header)}
        cand = {'empCode': rec.get('emp_code', ''), 'nameEn': rec.get('name_en', ''),
                **{k: rec[col] for k, col in columns.items() if rec.get(col)}}
        if rec.get('ot_eligible'):
            cand['otEligible'] = rec['ot_eligible'].lower() == 'true' or rec['ot_eligible'] == '1'
        if rec.get('work_from_home'):
            cand['workFromHome'] = rec['work_from_home'].lower() in ('true', '1', 'yes')
        try:
            valid.append(plain(validate(EmployeeIn, cand)))
        except ValidationError as res:
            for iss in res.issues:
                errors.append({'row': i + 1, 'message': f"{iss['path']}: {iss['message']}"})
    codes = [v['empCode'] for v in valid]
    for d in dict.fromkeys(cd for j, cd in enumerate(codes) if codes.index(cd) != j):
        errors.append({'row': 0, 'message': f'duplicate emp_code in file: {d}'})
    pans = [v['pan'] for v in valid if v.get('pan')]
    for d in dict.fromkeys(p for j, p in enumerate(pans) if pans.index(p) != j):
        errors.append({'row': 0, 'message': f'duplicate PAN in file: *****{d[-4:]}'})
    company_id = company_id_of(user)
    for v in valid:
        if not v.get('pan'):
            continue
        taken = pan_owner(company_id, v['pan'])
        if taken:
            errors.append({'row': 0, 'message': f"PAN of {v['empCode']} is already recorded for {taken}"})
    if errors or dry_run:
        return (400 if errors else 200), {'imported': 0, 'valid': len(valid), 'errors': errors}
    imported = 0
    with transaction.atomic():
        for b in valid:
            try:
                with transaction.atomic():           # a savepoint: a duplicate code skips this row only
                    insert_employee(company_id, b, actor_id=user.id)
            except IntegrityError as e:
                if getattr(getattr(e, '__cause__', None), 'sqlstate', None) != '23505':
                    raise
                errors.append({'row': 0, 'message': f"emp_code {b['empCode']} already exists; skipped"})
                continue
            imported += 1
        audit('import', 'employee', actor_id=user.id, after={'imported': imported, 'skipped': len(errors)})
    return 201, {'imported': imported, 'errors': errors}


def _range_text(r) -> str:
    """A daterange as PostgreSQL prints it: [2025-01-01,) or [2025-01-01,2026-01-01)."""
    lo = r.lower.isoformat() if r.lower else ''
    hi = r.upper.isoformat() if r.upper else ''
    return f"{'[' if r.lower_inc else '('}{lo},{hi}{']' if r.upper_inc else ')'}"


def assignments(user: AuthUser, id_: str) -> list[dict]:
    """Effective-dated assignment history."""
    id_ = parse_uuid(str(id_))
    assert_manages(user, id_)
    qs = (EmployeeAssignment.objects.for_company(company_id_of(user)).filter(employee_id=id_)
          .annotate(branch_name=F('branch__name_en'), manager_name=F('manager__name_en'), org_unit_name=F('org_unit__name_en'))
          .order_by('valid__startswith')
          .values('employee_id', 'valid', 'branch_id', 'org_unit_id', 'manager_id', 'employment_type', 'probation_end',
                  'branch_name', 'manager_name', 'org_unit_name'))
    out = []
    for r in qs:
        v = r.pop('valid')
        out.append({**r, 'valid': _range_text(v), 'valid_from': v.lower, 'valid_to': v.upper, 'employee_id': str(r['employee_id']),
                    'branch_id': r['branch_id'] and str(r['branch_id']), 'org_unit_id': r['org_unit_id'] and str(r['org_unit_id']),
                    'manager_id': r['manager_id'] and str(r['manager_id'])})
    return out


def audit_events(user: AuthUser, id_: str) -> list[dict]:
    """Employee-visible audit of their own record (plan §5.11)."""
    id_ = parse_uuid(str(id_))
    assert_manages(user, id_)
    actor = AppUser.objects.filter(pk=OuterRef('actor_id')).values('name')[:1]
    return list(AuditLog.objects.filter(row_id=id_).annotate(actor_name=Subquery(actor)).order_by('-id')
                .values('id', 'occurred_at', 'actor_id', 'action', 'table_name', 'row_id', 'actor_name')[:200])
