"""
People record reports (port of reportCatalogRoutes in apps/api/src/modules/reports/catalog.ts). HR runs all of them;
a manager runs the two team reports, limited to their team. Every report reads the ACTIVE company only. Each returns a
Table; `?format=csv` gives Bikram Sambat dates and neutralised formula cells (send_table).
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db.models import BooleanField, Case, Count, DurationField, Exists, ExpressionWrapper, F, Func, IntegerField
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery, TextField, Value, When
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce, Now, Replace
from django.db.models.lookups import LessThan
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN, BsDate, ad_to_bs, bs_to_ad, days_in_bs_month

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.bsdate import bs_month_day
from empora.core.clock import npt_today
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import (
    DocumentCategory, Employee, EmployeeAssignment, EmployeeDocument, EmployeeEducation, EmployeeEmergencyContact,
    EmployeeExit, EmployeeFamily, NotificationOutbox, OrgUnit, WorkerCategory,
)
from empora.notifications.service import notify, user_id_for_employee
from empora.people import completeness as record_checks

from .csv import Table, to_fixed, cols

PEOPLE_REPORTS = ('headcount-on-date', 'statistics', 'joiners-leavers', 'birthdays-anniversaries', 'nominees',
                  'emergency-contacts', 'addresses', 'education', 'licence-register', 'record-completeness',
                  'document-checklist')
# Reports a manager may run for their own team; the rest hold personal data and are HR only.
MANAGER_REPORTS = frozenset({'headcount-on-date', 'joiners-leavers'})


def _many(child) -> serializers.ListField:
    return serializers.ListField(child=child, required=False, max_length=100)


class Filters(serializers.Serializer):
    format = serializers.ChoiceField(('json', 'csv'), required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(('active', 'exited', 'all'), default='active')
    # RigoHR's filter bar: level, job title, unit and job status, each any of several values.
    jobLevel = _many(serializers.CharField(max_length=120))
    designation = _many(serializers.CharField(max_length=200))
    businessUnit = _many(serializers.CharField(max_length=120))
    workerCategoryId = _many(serializers.UUIDField())


#: The filters that may repeat in a query string (?jobLevel=A&jobLevel=B).
REPEATABLE = ('jobLevel', 'designation', 'businessUnit', 'workerCategoryId')


def people_filter_options(user: AuthUser) -> dict:
    """The choices of the filter bar: levels, job titles and units the company's people have, and its job statuses."""
    if not has_role(user, 'hr', 'manager'):
        raise ForbiddenError('requires role hr or manager')
    cid = company_id_of(user)
    people = Employee.objects.for_company(cid)

    def distinct(name):
        return sorted({v for v in people.exclude(**{f'{name}__isnull': True}).values_list(name, flat=True).distinct() if v},
                      key=str.lower)
    return {'levels': distinct('job_level'), 'designations': distinct('designation'), 'units': distinct('business_unit'),
            'jobStatuses': [{'id': str(i), 'name': n} for i, n in WorkerCategory.objects.for_company(cid)
                            .filter(active=True).order_by('name_en').values_list('id', 'name_en')]}


#: A nominee's address parts (the keys of the stored address) and the report's columns for them.
ADDRESS_PARTS = {'province': 'province', 'district': 'district', 'municipality': 'local_body', 'ward': 'ward', 'street': 'locality'}


def _query(name: str, fields: dict) -> type[serializers.Serializer]:
    return type(name, (serializers.Serializer,), fields)


def _pick(query: dict, *keys: str) -> dict:
    return {k: query[k] for k in keys if k in query}


def _day(v) -> date:
    return date.fromisoformat(v) if isinstance(v, str) else v


def _subtree(company_id: str, unit_id: str) -> set[str]:
    """A department and every unit below it (the org tree of one company is small: walk it in memory)."""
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


def people_in_scope(user: AuthUser, f: dict, as_of, *, dated: bool = False):
    """Employees of the active company by status, branch and department (with sub-units) on `as_of`; for managers,
    their direct reports and themselves."""
    cid = company_id_of(user)
    qs = Employee.objects.for_company(cid)
    if not dated:
        if f['status'] == 'active':
            qs = qs.filter(status=Employee.Status.ACTIVE)
        if f['status'] == 'exited':
            qs = qs.filter(status=Employee.Status.EXITED)
    placed = EmployeeAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=_day(as_of))
    if f.get('branchId'):
        qs = qs.filter(Exists(placed.filter(branch_id=f['branchId'])))
    if f.get('orgUnitId'):
        qs = qs.filter(Exists(placed.filter(org_unit_id__in=_subtree(cid, f['orgUnitId']))))
    for key, name in (('jobLevel', 'job_level'), ('designation', 'designation'), ('businessUnit', 'business_unit')):
        if f.get(key):
            qs = qs.filter(**{f'{name}__in': f[key]})
    if f.get('workerCategoryId'):   # the job status of the placement on the report's date, as the branch is
        qs = qs.filter(Exists(placed.filter(worker_category_id__in=f['workerCategoryId'])))
    if not has_role(user, 'hr'):
        if not user.employee_id:
            return qs.none()    # manager_id = NULL would match everyone without a line manager (SEC-A-17)
        qs = qs.filter(Q(pk=user.employee_id) | Exists(placed.filter(manager_id=user.employee_id)))
    return qs


def placement(as_of, ref: str = 'pk') -> dict:
    """The placement on a date as annotations: branch, department, manager and employment type."""
    a = EmployeeAssignment.objects.filter(employee=OuterRef(ref), valid__contains=_day(as_of))
    return {'p_branch': Subquery(a.values('branch__name_en')[:1]), 'p_department': Subquery(a.values('org_unit__name_en')[:1]),
            'p_manager': Subquery(a.values('manager__name_en')[:1]), 'p_type': Subquery(a.values('employment_type')[:1]),
            'p_unit_id': Subquery(a.values('org_unit_id')[:1]), 'p_manager_id': Subquery(a.values('manager_id')[:1])}


def _check_access(user: AuthUser, name: str) -> None:
    if not has_role(user, 'hr', 'manager'):
        raise ForbiddenError('requires role hr or manager')
    if name not in PEOPLE_REPORTS:
        raise NotFoundError('not found')
    if not has_role(user, 'hr') and name not in MANAGER_REPORTS:
        raise ForbiddenError('this report is for HR only')


def _address(a) -> str | None:
    """nullif(concat_ws(', ', street, 'Ward ' || ward, municipality, district, province), ''): parts that are set."""
    if not isinstance(a, dict):
        return None
    ward = a.get('ward')
    parts = [a.get('street'), None if ward is None else f'Ward {_json_text(ward)}', a.get('municipality'), a.get('district'),
             a.get('province')]
    return ', '.join(_json_text(p) for p in parts if p is not None) or None


def _json_text(v) -> str:
    """A JSON value as `->>` gives it."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _age(on: date, field_name: str):
    return Func(Value(on), F(field_name), function='age', output_field=DurationField())


def _younger(on: date, field_name: str, years: int) -> LessThan:
    """age(on, field) < interval 'N years', with PostgreSQL's interval arithmetic (a month counts as 30 days)."""
    return LessThan(_age(on, field_name), Cast(Value(f'{years} years'), DurationField()))


def _band(on: date, field_name: str, limits: tuple[int, ...]):
    """1..len(limits) for the first limit the age is under, len(limits)+1 above them all, 9 when not recorded."""
    whens = [When(**{f'{field_name}__isnull': True}, then=Value(9))]
    whens += [When(_younger(on, field_name, y), then=Value(i)) for i, y in enumerate(limits, start=1)]
    return Case(*whens, default=Value(len(limits) + 1), output_field=IntegerField())


AGE_BANDS = {1: 'Under 25', 2: '25 to 34', 3: '35 to 44', 4: '45 to 54', 5: '55 and over', 9: 'Not recorded'}
SERVICE_BANDS = {1: 'Under 1 year', 2: '1 to 3 years', 3: '3 to 5 years', 4: '5 to 10 years', 5: '10 years or more',
                 9: 'Not recorded'}
DIMENSIONS = ('Age', 'Length of service', 'Gender', 'Marital status', 'Province (permanent address)',
              'District (permanent address)')
_GENDER_SORT = {'female': 1, 'male': 2, 'other': 3}
_MARITAL = {'single': ('Single', 1), 'couple': ('Married', 2)}


def people_report(user: AuthUser, name: str, query: dict) -> Table:
    _check_access(user, name)
    today = npt_today()
    cid = company_id_of(user)
    picked = _pick(query, 'format', 'branchId', 'orgUnitId', 'status', *REPEATABLE)
    f = plain(validate(Filters, {k: [v] if k in REPEATABLE and isinstance(v, str) else v for k, v in picked.items()}))

    def base(as_of=today, **kw):
        return people_in_scope(user, f, as_of, **kw).annotate(**placement(as_of))

    if name == 'headcount-on-date':
        q = validate(_query('HeadcountQuery', {'date': IsoDateField(default=today.isoformat())}), _pick(query, 'date'))
        on = date.fromisoformat(q['date'])
        found = (base(on, dated=True)
                 .filter(Q(join_date__isnull=True) | Q(join_date__lte=on), Q(exit_date__isnull=True) | Q(exit_date__gte=on))
                 .annotate(g_branch=Coalesce('p_branch', Value('(no branch)'), output_field=TextField()),
                           g_department=Coalesce('p_department', Value('(no department)'), output_field=TextField()),
                           g_type=Coalesce('p_type', Value(''), output_field=TextField()))
                 .values('g_branch', 'g_department', 'g_type')
                 .annotate(headcount=Count('id'), female=Count('id', filter=Q(gender=Employee.Gender.FEMALE)),
                           male=Count('id', filter=Q(gender=Employee.Gender.MALE)),
                           other=Count('id', filter=Q(gender__isnull=True) | Q(gender=Employee.Gender.OTHER)))
                 .order_by('g_branch', 'g_department', 'g_type'))
        out = [{'branch': x['g_branch'], 'department': x['g_department'], 'employment_type': x['g_type'],
                'headcount': x['headcount'], 'female': x['female'], 'male': x['male'], 'other': x['other']} for x in found]
        return Table(cols(('branch', 'Branch'), ('department', 'Department'), ('employment_type', 'Employment type'),
                          ('headcount', 'Headcount', 'number'), ('female', 'Female', 'number'), ('male', 'Male', 'number'),
                          ('other', 'Other or not recorded', 'number')), out, f"headcount-{q['date']}")

    if name == 'statistics':
        people = (people_in_scope(user, f, today)
                  .annotate(age_band=_band(today, 'dob', (25, 35, 45, 55)),
                            service_band=_band(today, 'join_date', (1, 3, 5, 10)),
                            province=KT('permanent_address__province'), district=KT('permanent_address__district'))
                  .values('age_band', 'service_band', 'gender', 'marital_status', 'province', 'district'))
        groups: dict[tuple[str, str], list[int]] = {}   # (dimension, bucket) -> [sort, count]

        def add(dimension, bucket, sort):
            g = groups.setdefault((dimension, bucket), [sort, 0])
            g[0], g[1] = min(g[0], sort), g[1] + 1
        for e in people:
            add('Age', AGE_BANDS[e['age_band']], e['age_band'])
            add('Length of service', SERVICE_BANDS[e['service_band']], e['service_band'])
            g = e['gender']
            add('Gender', g.capitalize() if g else 'Not recorded', _GENDER_SORT.get(g, 9))
            add('Marital status', *_MARITAL.get(e['marital_status'], ('Not recorded', 9)))
            for dim, v in (('Province (permanent address)', e['province']), ('District (permanent address)', e['district'])):
                add(dim, v if v else 'Not recorded', 1 if v else 9)
        found = sorted(groups.items(), key=lambda kv: (DIMENSIONS.index(kv[0][0]), kv[1][0], -kv[1][1], collate_key(kv[0][1])))
        totals: dict[str, int] = {}
        for (dim, _), (_, n) in found:
            totals[dim] = totals.get(dim, 0) + n
        out = [{'dimension': dim, 'bucket': bucket, 'count': n,
                'share': f"{to_fixed(n / totals[dim] * 100, 1)}%" if totals.get(dim) else ''}
               for (dim, bucket), (_, n) in found]
        return Table(cols(('dimension', 'Measure'), ('bucket', 'Group'), ('count', 'Employees', 'number'), ('share', 'Share')),
                     out, 'people-statistics')

    if name == 'joiners-leavers':
        q = plain(validate(_query('RangeQuery', {'from': IsoDateField(), 'to': IsoDateField()}), _pick(query, 'from', 'to')))
        if q['from'] > q['to']:
            raise BadRequestError('the start date is after the end date')
        everyone = people_in_scope(user, {**f, 'status': 'all'}, today).annotate(**placement(today))
        left_how = (EmployeeExit.objects.filter(employee=OuterRef('pk'),
                                                status__in=(EmployeeExit.Status.ACCEPTED, EmployeeExit.Status.COMPLETED))
                    .order_by('-created_at').values('kind')[:1])
        fields = ('movement', 'when', 'id', 'emp_code', 'name', 'designation', 'branch', 'department', 'employment_type',
                  'exit_kind')

        def moves(label, column, exit_kind):
            return (everyone.filter(**{f'{column}__range': (q['from'], q['to'])})
                    .annotate(movement=Value(label), when=F(column), name=F('name_en'), branch=F('p_branch'),
                              department=F('p_department'), employment_type=F('p_type'), exit_kind=exit_kind)
                    .values(*fields))
        found = (moves('Joined', 'join_date', Value(None, output_field=TextField()))
                 .union(moves('Left', 'exit_date', Subquery(left_how, output_field=TextField())), all=True)
                 .order_by('when', 'emp_code'))
        out = [{'movement': x['movement'], 'date': x['when'], 'employee_id': str(x['id']), 'emp_code': x['emp_code'],
                'name': x['name'],
                'designation': x['designation'], 'branch': x['branch'], 'department': x['department'],
                'employment_type': x['employment_type'],
                'exit_kind': str(x['exit_kind']).replace('_', ' ', 1) if x['exit_kind'] else ''} for x in found]
        return Table(cols(('movement', 'Movement'), ('date', 'Date', 'date'), ('emp_code', 'Emp code'), ('name', 'Name'),
                          ('designation', 'Designation'), ('branch', 'Branch'), ('department', 'Department'),
                          ('employment_type', 'Employment type'), ('exit_kind', 'Reason for leaving')),
                     out, f"joiners-leavers-{q['from']}_{q['to']}")

    if name == 'birthdays-anniversaries':
        return _birthdays_anniversaries(user, f, query, today)

    def of_people(model, **filters):
        """Rows of an employee's records (family, contacts, education) for the people in scope, with their placement."""
        return (model.objects.for_company(cid).filter(employee__in=people_in_scope(user, f, today), **filters)
                .annotate(**placement(today, 'employee_id'), e_code=F('employee__emp_code'), e_name=F('employee__name_en')))

    if name == 'nominees':
        # RigoHR's Nominee report: Added (the nominees), Not added (the people in scope with none, one row each), All.
        q = validate(_query('NomineeQuery', {'nominee': serializers.ChoiceField(('added', 'missing', 'all'), default='added')}),
                     _pick(query, 'nominee'))
        out = []
        if q['nominee'] in ('added', 'all'):
            found = (of_people(EmployeeFamily, is_nominee=True)
                     .annotate(n_relation=Replace('relation', Value('_'), Value(' '), output_field=TextField()), n_share=Cast('nominee_share', TextField()),
                               **{f'a_{k}': KT(f'nominee_address__{k}') for k in ADDRESS_PARTS})
                     .order_by('employee__emp_code', 'sort', 'name')
                     .values('employee_id', 'e_code', 'e_name', 'p_department', 'name', 'n_relation', 'dob', 'n_share', 'phone',
                             *(f'a_{k}' for k in ADDRESS_PARTS)))
            out += [{'employee_id': str(x['employee_id']), 'emp_code': x['e_code'], 'employee': x['e_name'], 'department': x['p_department'], 'nominee': x['name'],
                     'relation': x['n_relation'], 'dob': x['dob'], 'share': x['n_share'], 'phone': x['phone'],
                     **{col: x[f'a_{k}'] for k, col in ADDRESS_PARTS.items()}} for x in found]
        if q['nominee'] in ('missing', 'all'):
            without = (base().exclude(Exists(EmployeeFamily.objects.for_company(cid).filter(employee=OuterRef('pk'), is_nominee=True)))
                       .order_by('emp_code').values('id', 'emp_code', 'name_en', 'p_department'))
            out += [{'employee_id': str(x['id']), 'emp_code': x['emp_code'], 'employee': x['name_en'], 'department': x['p_department'],
                     'nominee': None} for x in without]
            out.sort(key=lambda r: collate_key(r['emp_code'] or ''))
        return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('nominee', 'Nominee'),
                          ('relation', 'Relation'), ('dob', 'Date of birth', 'date'), ('share', 'Share (%)'), ('phone', 'Phone'),
                          ('province', 'Province'), ('district', 'District'), ('local_body', 'Local body'), ('ward', 'Ward'),
                          ('locality', 'House and locality')),
                     out, 'nominees')

    if name == 'emergency-contacts':
        found = (of_people(EmployeeEmergencyContact).annotate(blood=F('employee__blood_group'))
                 .order_by('employee__emp_code', 'sort', 'name')
                 .values('employee_id', 'e_code', 'e_name', 'p_department', 'blood', 'name', 'relation', 'phone', 'alt_phone',
                         'address'))
        out = [{'employee_id': str(x['employee_id']), 'emp_code': x['e_code'], 'employee': x['e_name'], 'department': x['p_department'], 'blood_group': x['blood'],
                'contact': x['name'], 'relation': x['relation'], 'phone': x['phone'], 'alt_phone': x['alt_phone'],
                'address': x['address']} for x in found]
        return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'),
                          ('blood_group', 'Blood group'), ('contact', 'Contact'), ('relation', 'Relation'), ('phone', 'Phone'),
                          ('alt_phone', 'Other phone'), ('address', 'Address')), out, 'emergency-contacts')

    if name == 'addresses':
        found = (base().annotate(province=KT('permanent_address__province'), district=KT('permanent_address__district'))
                 .order_by('emp_code')
                 .values('id', 'emp_code', 'name_en', 'p_department', 'p_branch', 'province', 'district', 'permanent_address',
                         'temporary_address'))
        out = [{'employee_id': str(x['id']), 'emp_code': x['emp_code'], 'employee': x['name_en'], 'department': x['p_department'], 'branch': x['p_branch'],
                'province': x['province'], 'district': x['district'], 'permanent_address': _address(x['permanent_address']),
                'temporary_address': _address(x['temporary_address'])} for x in found]
        return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('branch', 'Branch'),
                          ('province', 'Province'), ('district', 'District'), ('permanent_address', 'Permanent address'),
                          ('temporary_address', 'Temporary address')), out, 'addresses')

    if name == 'education':
        found = (of_people(EmployeeEducation)
                 .order_by('employee__emp_code', F('end_year').desc(nulls_last=True), 'sort')
                 .values('employee_id', 'e_code', 'e_name', 'p_department', 'level', 'degree', 'field', 'institution', 'board',
                         'start_year', 'end_year', 'result'))
        level = {'see': 'SEE', 'plus_two': '+2', 'diploma': 'Diploma', 'bachelor': 'Bachelor', 'master': 'Master',
                 'mphil': 'MPhil', 'phd': 'PhD', 'other': 'Other'}
        out = [{'employee_id': str(x['employee_id']), 'emp_code': x['e_code'], 'employee': x['e_name'],
                'department': x['p_department'], 'level': level.get(str(x['level']), x['level']), **{k: x[k] for k in ('degree', 'field', 'institution', 'board',
                                                                                       'start_year', 'end_year', 'result')}}
               for x in found]
        return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('level', 'Level'),
                          ('degree', 'Degree'), ('field', 'Field'), ('institution', 'Institution'),
                          ('board', 'Board or university'), ('start_year', 'From', 'number'), ('end_year', 'To', 'number'),
                          ('result', 'Result')), out, 'education')

    if name == 'licence-register':
        q = validate(_query('LicenceQuery', {'withinDays': serializers.IntegerField(min_value=0, max_value=3650, default=90)}),
                     _pick(query, 'withinDays'))
        on_file = lambda col: ExpressionWrapper(Q(**{f'{col}__isnull': False}), output_field=BooleanField())  # noqa: E731
        people = (base().annotate(has_passport=on_file('passport_no_enc'), has_licence=on_file('licence_no_enc'),
                                  has_citizenship=on_file('citizenship_no_enc'))
                  .values('id', 'emp_code', 'name_en', 'p_department', 'has_passport', 'passport_expiry', 'has_licence',
                          'licence_expiry', 'has_citizenship', 'citizenship_district', 'citizenship_issued_on'))
        # ID numbers are encrypted; the register shows only whether one is on file, never the number.
        found = []
        for e in people:
            who = {'employee_id': str(e['id']), 'emp_code': e['emp_code'], 'employee': e['name_en'],
                   'department': e['p_department']}
            if e['has_passport'] or e['passport_expiry']:
                found.append({**who, 'document': 'Passport', 'on_file': e['has_passport'], 'expiry': e['passport_expiry'],
                              'detail': None})
            if e['has_licence'] or e['licence_expiry']:
                found.append({**who, 'document': 'Driving licence', 'on_file': e['has_licence'], 'expiry': e['licence_expiry'],
                              'detail': None})
            if e['has_citizenship']:
                parts = [e['citizenship_district'], 'issued' if e['citizenship_issued_on'] else None]
                found.append({**who, 'document': 'Citizenship', 'on_file': True, 'expiry': None,
                              'detail': ', '.join(p for p in parts if p is not None) or None})
        state_word = {EmployeeDocument.Status.VERIFIED: 'Verified', EmployeeDocument.Status.PENDING: 'Waiting for HR'}
        for d in (EmployeeDocument.objects.for_company(cid)
                  .filter(employee__in=people_in_scope(user, f, today), is_current=True, deleted_at__isnull=True,
                          expiry_date__isnull=False)
                  .annotate(**placement(today, 'employee_id'))
                  .values('employee_id', 'employee__emp_code', 'employee__name_en', 'p_department', 'category__name', 'title',
                          'expiry_date',
                          'status')):
            found.append({'employee_id': str(d['employee_id']), 'emp_code': d['employee__emp_code'],
                          'employee': d['employee__name_en'],
                          'department': d['p_department'], 'document': f"{d['category__name']}: {d['title']}",
                          'on_file': True, 'expiry': d['expiry_date'], 'detail': state_word.get(d['status'], 'Rejected')})
        found.sort(key=lambda r: (r['expiry'] is None, r['expiry'] or date.min, collate_key(r['emp_code'])))
        limit = today + timedelta(days=q['withinDays'])

        def state(exp):
            if not exp:
                return 'No expiry'
            return 'Expired' if exp < today else 'Expiring soon' if exp <= limit else 'Valid'
        out = [{**x, 'on_file': 'Recorded' if x['on_file'] else 'Not recorded', 'state': state(x['expiry'])} for x in found]
        return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'),
                          ('document', 'Document'), ('on_file', 'Number'), ('detail', 'Detail'), ('expiry', 'Expires', 'date'),
                          ('state', 'State')), out, 'licence-register')

    if name == 'document-checklist':
        return _document_checklist(base(), cid, today, query)

    # record-completeness: RigoHR's Personal Records, a column per check (empora.people.completeness, which Know Your
    # Employee uses too), with "missing <check>" and "joined in the last N days".
    q = validate(_query('RecordQuery', {
        'missing': serializers.ChoiceField(tuple(record_checks.BY_KEY), required=False),
        'joinedWithinDays': serializers.IntegerField(min_value=1, max_value=3650, required=False)}),
        _pick(query, 'missing', 'joinedWithinDays'))
    people = record_checks.annotate(base(), cid, today)
    if q.get('missing'):
        people = record_checks.missing_filter(people, [q['missing']])
    if q.get('joinedWithinDays'):
        people = people.filter(join_date__gt=today - timedelta(days=q['joinedWithinDays']), join_date__lte=today)
    out = []
    for x in people.order_by('emp_code').values('id', 'emp_code', 'name_en', 'p_department', *record_checks.values()):
        f = record_checks.flags(x)
        out.append({'employee_id': str(x['id']), 'emp_code': x['emp_code'], 'employee': x['name_en'],
                    'department': x['p_department'], **{f'c_{k}': 'Yes' if v else MISSING for k, v in f.items()},
                    'complete': record_checks.percent(f), 'missing': ', '.join(c.label for c in record_checks.missing(f))})
    out.sort(key=lambda r: (r['complete'], str(r['emp_code'])))
    return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'),
                      *[(f'c_{c.key}', c.label, 'check') for c in record_checks.CHECKS],
                      ('complete', 'Complete (%)', 'number'), ('missing', 'Missing')), out, 'record-completeness',
                 extra={'checks': [{'key': f'c_{c.key}', 'id': c.key, 'label': c.label, 'counted': c.counted}
                                   for c in record_checks.CHECKS]})


# ---------------------------------------------------------------- birthdays and work anniversaries (RP-7)

#: RigoHR's Period choices on Employee Birthdays and Anniversaries; Next 30 Days is the default there.
BIRTHDAY_PERIODS = ('today', 'tomorrow', 'next7', 'next30', 'year', 'month')
#: RigoHR's Event choices; 'all' (or no choice) lists both, as its "All events".
BIRTHDAY_EVENTS = ('all', 'birthday', 'anniversary')
BIRTHDAY = 'Birthday'
ANNIVERSARY = 'Work Anniversary'


def ordinal(n: int) -> str:
    """1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, 22nd, 23rd, 101st, 111th."""
    suffix = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{suffix}'


def days_away(d: date, today: date) -> str:
    """RigoHR's relative column: Today, Tomorrow, "12 days later" (and "3 days ago" for a day of this year gone by)."""
    n = (d - today).days
    if n == 0:
        return 'Today'
    if n == 1:
        return 'Tomorrow'
    if n == -1:
        return '1 day ago'
    return f'{n} days later' if n > 0 else f'{-n} days ago'


def birthday_days(q: dict, today: date) -> list[date]:
    """The AD days a Period covers, in order: Today, Tomorrow, Next 7 Days (today and the six after), Next 30 Days,
    This Year (the whole current BS year) and Specific Month (that BS month of the current BS year). Without a period,
    the older `from` and `days` (up to 92) still give the window."""
    period = q.get('period')
    if period is None:
        start = date.fromisoformat(q['from'])
        return [start + timedelta(days=i) for i in range(q['days'])]
    if period in ('today', 'tomorrow', 'next7', 'next30'):
        first = today + timedelta(days=1) if period == 'tomorrow' else today
        n = {'today': 1, 'tomorrow': 1, 'next7': 7, 'next30': 30}[period]
        return [first + timedelta(days=i) for i in range(n)]
    year = ad_to_bs(today.isoformat()).year
    months = range(1, 13) if period == 'year' else [q['month']]
    return [date.fromisoformat(bs_to_ad(BsDate(year, m, day)))
            for m in months for day in range(1, days_in_bs_month(year, m) + 1)]


def _birthdays_anniversaries(user: AuthUser, f: dict, query: dict, today: date) -> Table:
    """
    Employee Birthdays and Anniversaries (RigoHR's report, kept column for column): Event (Birthday or Work
    Anniversary), Level, Job title, Branch, Department, Event Date as a BS month and day ("Mangsir 11"), how far away it
    is (Today, Tomorrow, "12 days later") and the milestone ("27th Birthday", "1st Work Anniversary"), by Period and
    Event. HR only; everyone current is listed (the opt-in decides only what colleagues see in the celebrations feed).
    """
    q = validate(_query('BirthdayQuery', {
        'from': IsoDateField(default=today.isoformat()),
        'days': serializers.IntegerField(min_value=1, max_value=92, default=30),
        'period': serializers.ChoiceField(BIRTHDAY_PERIODS, required=False),
        'month': serializers.IntegerField(min_value=1, max_value=12, required=False),
        'occasion': serializers.ChoiceField(BIRTHDAY_EVENTS, required=False),
    }), _pick(query, 'from', 'days', 'period', 'month', 'occasion'))
    if q.get('period') == 'month' and not q.get('month'):
        raise BadRequestError('choose the month')
    # Birthdays and work anniversaries repeat on the same BS month and day each BS year, as in the celebrations
    # feed (engage/services.py), so the report and the feed name the same day (B14). A BS day that this year's
    # month does not have is not in the window, as in the feed.
    window: dict[str, tuple[date, int]] = {}
    for d in birthday_days(q, today):
        b, md = bs_month_day(d)
        if b and md not in window:
            window[md] = (d, b.year)
    people = (people_in_scope(user, {**f, 'status': 'active'}, today).annotate(**placement(today))
              .values('id', 'emp_code', 'name_en', 'dob', 'join_date', 'job_level', 'designation', 'p_department',
                      'p_branch'))
    wanted = q.get('occasion')
    found = []
    for e in people:
        row = {'employee_id': str(e['id']), 'emp_code': e['emp_code'], 'name': e['name_en'], 'level': e['job_level'],
               'job_title': e['designation'],
               'department': e['p_department'], 'branch': e['p_branch']}
        events = []
        if e['dob'] and wanted != 'anniversary':
            events.append((BIRTHDAY, e['dob']))
        if e['join_date'] and wanted != 'birthday':
            events.append((ANNIVERSARY, e['join_date']))
        for occasion, since in events:
            b, md = bs_month_day(since)
            if not b or md not in window:
                continue
            d, year = window[md]
            years = year - b.year
            # Someone who joined in the current BS year has no anniversary yet.
            if years < 1:
                continue
            bs = ad_to_bs(d.isoformat())
            found.append({'occasion': occasion, 'date': d, **row, 'years': years,
                          'event_date': f'{BS_MONTH_NAMES_EN[bs.month - 1]} {bs.day}', 'days_away': days_away(d, today),
                          'milestone': f'{ordinal(years)} {occasion}'})
    found.sort(key=lambda r: (r['date'], r['occasion'], collate_key(r['name'])))
    return Table(cols(('name', 'Employee name'), ('emp_code', 'Emp code'), ('occasion', 'Event'), ('level', 'Level'),
                      ('job_title', 'Job title'), ('branch', 'Branch'), ('department', 'Department'),
                      ('event_date', 'Event Date'), ('days_away', 'When'), ('milestone', 'Milestone'),
                      ('date', 'Date', 'date'), ('years', 'Years', 'number')),
                 found, f"birthdays-anniversaries-{q.get('period') or q['from']}")


# ---------------------------------------------------------------- document checklist and reminders (RP-11)

MISSING = 'Missing'
VERIFIED, WAITING, EXPIRED = 'Verified', 'Waiting for HR', 'Expired'
#: When a person has several current documents in a category, the best state wins.
_RANK = {VERIFIED: 0, WAITING: 1, EXPIRED: 2, MISSING: 3}


def _categories(company_id: str, category_id=None) -> list[dict]:
    """The active categories, required ones first (one only, with category_id)."""
    cats = list(DocumentCategory.objects.for_company(company_id).filter(active=True)
                .order_by('-required', 'sort_order', 'name').values('id', 'name', 'required'))
    if category_id:
        cats = [c for c in cats if str(c['id']) == str(category_id)]
        if not cats:
            raise NotFoundError('document category not found')
    return cats


def _document_states(company_id: str, people, cats: list[dict], today: date) -> dict[tuple[str, str], str]:
    """(employee, category) -> Verified, Waiting for HR or Expired, from the current documents (a rejected one counts
    as missing: it has to be uploaded again)."""
    out: dict[tuple[str, str], str] = {}
    docs = (EmployeeDocument.objects.for_company(company_id)
            .filter(employee__in=people, category_id__in=[c['id'] for c in cats], is_current=True, deleted_at__isnull=True)
            .exclude(status=EmployeeDocument.Status.REJECTED)
            .values('employee_id', 'category_id', 'status', 'expiry_date'))
    for d in docs:
        state = (EXPIRED if d['expiry_date'] and d['expiry_date'] < today
                 else VERIFIED if d['status'] == EmployeeDocument.Status.VERIFIED else WAITING)
        k = (str(d['employee_id']), str(d['category_id']))
        if _RANK[state] < _RANK[out.get(k, MISSING)]:
            out[k] = state
    return out


def _document_checklist(people, company_id: str, today: date, query: dict) -> Table:
    """RigoHR's Employee Additional Documents: a row per person, a column per active category (required ones first):
    Verified, Waiting for HR, Expired or Missing. "Missing" keeps the people with a required category (the chosen one,
    or any when none is required) missing or expired."""
    q = validate(_query('DocumentChecklistQuery', {'categoryId': serializers.UUIDField(required=False),
                                                   'missing': serializers.BooleanField(required=False, default=False)}),
                 _pick(query, 'categoryId', 'missing'))
    cats = _categories(company_id, q.get('categoryId'))
    states = _document_states(company_id, people.values('pk'), cats, today)
    watch = [c for c in cats if c['required']] or cats
    out = []
    for x in people.order_by('emp_code').values('id', 'emp_code', 'name_en', 'p_department'):
        eid = str(x['id'])
        row = {f'd{i}': states.get((eid, str(c['id'])), MISSING) for i, c in enumerate(cats)}
        gaps = [c['name'] for i, c in enumerate(cats) if c in watch and row[f'd{i}'] in (MISSING, EXPIRED)]
        if q.get('missing') and not gaps:
            continue
        out.append({'employee_id': eid, 'emp_code': x['emp_code'], 'employee': x['name_en'], 'department': x['p_department'],
                    **row, 'missing': ', '.join(gaps)})
    return Table(cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'),
                      *[(f'd{i}', f"{c['name']} (required)" if c['required'] else c['name'], 'check') for i, c in enumerate(cats)],
                      ('missing', 'Missing')), out, 'document-checklist',
                 extra={'checks': [{'key': f'd{i}', 'id': str(c['id']), 'label': c['name'], 'counted': c['required']}
                                   for i, c in enumerate(cats)]})


REMIND_TEMPLATES = {'records': 'reports.records.reminder', 'documents': 'reports.documents.reminder'}
REMIND_EVERY = timedelta(hours=20)


class RemindIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)
    kind = serializers.ChoiceField(tuple(REMIND_TEMPLATES))
    # Which checks (record keys) or categories (ids) to ask about; by default the counted checks or the required
    # categories.
    items = serializers.ListField(child=serializers.CharField(max_length=80), max_length=60, required=False)


def remind(user: AuthUser, body: dict) -> dict:
    """POST /reports/people/remind (HR): tell each chosen person what is missing from their record or documents, in the
    app only (never by mail), at most once per person in 20 hours, with an audit row each."""
    if not has_role(user, 'hr'):
        raise ForbiddenError('this report is for HR only')
    b = plain(validate(RemindIn, body))
    cid = company_id_of(user)
    today = npt_today()
    ids = list(dict.fromkeys(str(x) for x in b['employeeIds']))
    items = b.get('items') or []
    people = Employee.objects.for_company(cid).filter(pk__in=ids)
    gaps: dict[str, list[str]] = {}
    if b['kind'] == 'records':
        unknown = [k for k in items if k not in record_checks.BY_KEY]
        if unknown:
            raise BadRequestError(f'unknown record check {unknown[0]}')
        wanted = [record_checks.BY_KEY[k] for k in items] if items else list(record_checks.COUNTED)
        for x in record_checks.annotate(people, cid, today).values('id', *record_checks.values()):
            f = record_checks.flags(x)
            gaps[str(x['id'])] = [c.label for c in wanted if not f[c.key]]
    else:
        cats = [c for c in _categories(cid) if (str(c['id']) in items if items else c['required'])]
        states = _document_states(cid, people.values('pk'), cats, today)
        for eid in people.values_list('pk', flat=True):
            gaps[str(eid)] = [c['name'] for c in cats if states.get((str(eid), str(c['id'])), MISSING) in (MISSING, EXPIRED)]
    counts = {'reminded': 0, 'recent': 0, 'complete': 0, 'noAccount': 0}
    with transaction.atomic():
        list(people.select_for_update().values_list('pk', flat=True))   # one reminder run per person at a time
        recent = set(str(e) for e in NotificationOutbox.objects.for_company(cid)
                     .filter(employee_id__in=ids, template__in=REMIND_TEMPLATES.values(),
                             created_at__gte=Now() - REMIND_EVERY).values_list('employee_id', flat=True))
        for eid in ids:
            missing = gaps.get(eid)
            uid = user_id_for_employee(eid) if missing else None
            if eid in recent:
                counts['recent'] += 1
            elif not missing:
                counts['complete'] += 1
            elif not uid:
                counts['noAccount'] += 1
            else:
                what = 'record' if b['kind'] == 'records' else 'documents'
                notify(company_id=cid, user_id=uid, employee_id=eid, template=REMIND_TEMPLATES[b['kind']],
                       title=f'Please complete your {what}', body=f"HR asks you to add: {', '.join(missing)}. Open My profile to add them.",
                       payload={'link': '/me/profile/documents' if b['kind'] == 'documents' else '/me/profile', 'missing': missing})
                audit('remind', 'employee_record' if b['kind'] == 'records' else 'employee_document', actor_id=user.id,
                      row_id=eid, after={'kind': b['kind'], 'missing': missing})
                counts['reminded'] += 1
    return {**counts, 'skipped': len(ids) - counts['reminded']}

