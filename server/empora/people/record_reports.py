"""Employee record reports (RP-18): company-wide lists of the education, previous employment and references on file,
each with the person's placement, as the screen table (`{items, total, page, pageSize}`) and as a CSV with Bikram
Sambat dates. Mirrors the People reports (empora.reports.people) but reads the profile sub-records directly, so the
new RP-18 fields (education country, major subjects and passed month; experience city; the structured references)
show without the report builder.
"""
from __future__ import annotations

from django.db.models import F, OuterRef, Q, Subquery
from django.http import HttpResponse
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import (Employee, EmployeeAssignment, EmployeeEducation, EmployeeExperience, EmployeeReference)
from empora.reports.csv import Table, cols, table_response
from empora.reports.service import placed_in

from .service import _hr

KINDS = ('education', 'experience', 'references')
CSV_LIMIT = 10000

# Rigo's qualification levels in words (people.serializers EDUCATION_LEVELS), for the screen and the CSV.
LEVEL_LABEL = {'see': 'SEE', 'plus_two': '+2', 'diploma': 'Diploma', 'bachelor': 'Bachelor', 'master': 'Master',
               'mphil': 'MPhil', 'phd': 'PhD', 'school': 'School level', 'vocational': 'Vocational',
               'professional': 'Professional', 'literate': 'Literate', 'illiterate': 'Illiterate', 'other': 'Other'}


class RecordReportQuery(serializers.Serializer):
    """The filter bar: a text search over the employee's name or code, a branch and department, the job status, and
    the page. Empty strings are dropped before validation (ApiView `_query`)."""
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(('active', 'exited', 'all'), default='active')
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=200, default=50)


def _placement(cid: str, today):
    """The employee's branch and department on a Nepal date, as annotations on a record (its `employee_id`)."""
    a = EmployeeAssignment.objects.for_company(cid).filter(employee=OuterRef('employee_id'), valid__contains=today)
    return {'branch': Subquery(a.values('branch__name_en')[:1]), 'department': Subquery(a.values('org_unit__name_en')[:1])}


def _scoped(model, cid: str, f: dict, today):
    """Records of the active company whose employee is in scope (status, branch and department) and matches the
    search, with the employee's code, name and current placement annotated."""
    qs = model.objects.for_company(cid).filter(placed_in(cid, f, ref='employee_id', on=today))
    if f['status'] == 'active':
        qs = qs.filter(employee__status=Employee.Status.ACTIVE)
    elif f['status'] == 'exited':
        qs = qs.filter(employee__status=Employee.Status.EXITED)
    s = (f.get('q') or '').strip()
    if s:
        qs = qs.filter(Q(employee__name_en__icontains=s) | Q(employee__emp_code__icontains=s))
    return qs.annotate(e_code=F('employee__emp_code'), e_name=F('employee__name_en'), **_placement(cid, today))


def _common(x: dict) -> dict:
    return {'id': str(x['id']), 'employee_id': str(x['employee_id']), 'emp_code': x['e_code'], 'employee': x['e_name'],
            'branch': x['branch'], 'department': x['department']}


def _education(cid: str, f: dict, today):
    found = (_scoped(EmployeeEducation, cid, f, today)
             .order_by('employee__emp_code', F('end_year').desc(nulls_last=True), 'sort')
             .values('id', 'employee_id', 'e_code', 'e_name', 'branch', 'department', 'level', 'degree', 'field', 'institution',
                     'board', 'country', 'passed_month', 'end_year', 'major_subjects', 'result'))
    rows = [{**_common(x), 'level': LEVEL_LABEL.get(x['level'], x['level']), 'degree': x['degree'], 'field': x['field'],
             'institution': x['institution'], 'board': x['board'], 'country': x['country'], 'passed_month': x['passed_month'],
             'passed_year': x['end_year'], 'major_subjects': x['major_subjects'], 'result': x['result']} for x in found]
    columns = cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('branch', 'Branch'),
                   ('level', 'Level'), ('degree', 'Degree'), ('field', 'Field'), ('institution', 'Institution'),
                   ('board', 'Board or university'), ('country', 'Country'), ('passed_month', 'Passed month', 'number'),
                   ('passed_year', 'Passed year', 'number'), ('major_subjects', 'Major subjects'), ('result', 'Result'))
    return columns, rows


def _experience(cid: str, f: dict, today):
    found = (_scoped(EmployeeExperience, cid, f, today)
             .order_by('employee__emp_code', F('from_date').desc(nulls_last=True), 'sort')
             .values('id', 'employee_id', 'e_code', 'e_name', 'branch', 'department', 'organisation', 'designation', 'place',
                     'country', 'from_date', 'to_date', 'responsibilities', 'reason_for_leaving'))
    rows = [{**_common(x), 'organisation': x['organisation'], 'designation': x['designation'], 'city': x['place'],
             'country': x['country'], 'from_date': x['from_date'], 'to_date': x['to_date'],
             'responsibilities': x['responsibilities'], 'reason_for_leaving': x['reason_for_leaving']} for x in found]
    columns = cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('branch', 'Branch'),
                   ('organisation', 'Organisation'), ('designation', 'Designation'), ('city', 'City'), ('country', 'Country'),
                   ('from_date', 'From', 'date'), ('to_date', 'To', 'date'), ('responsibilities', 'Responsibilities'),
                   ('reason_for_leaving', 'Reason for leaving'))
    return columns, rows


def _references(cid: str, f: dict, today):
    found = (_scoped(EmployeeReference, cid, f, today)
             .order_by('employee__emp_code', 'sort', 'name')
             .values('id', 'employee_id', 'e_code', 'e_name', 'branch', 'department', 'name', 'organisation', 'position',
                     'phone', 'email'))
    rows = [{**_common(x), 'reference': x['name'], 'organisation': x['organisation'], 'position': x['position'],
             'phone': x['phone'], 'email': x['email']} for x in found]
    columns = cols(('emp_code', 'Emp code'), ('employee', 'Employee'), ('department', 'Department'), ('branch', 'Branch'),
                   ('reference', 'Reference'), ('organisation', 'Organisation'), ('position', 'Position'), ('phone', 'Phone'),
                   ('email', 'Email'))
    return columns, rows


_BUILDERS = {'education': _education, 'experience': _experience, 'references': _references}


def _run(user: AuthUser, kind: str, query: dict):
    _hr(user)
    if kind not in _BUILDERS:
        raise NotFoundError('not found')
    cid = company_id_of(user)
    f = plain(validate(RecordReportQuery, query or {}))
    return cid, f, _BUILDERS[kind](cid, f, npt_today())


def report(user: AuthUser, kind: str, query: dict | None = None) -> dict:
    """GET /people/record-reports/<kind>: a page of the records on file, newest first, with the total (HR)."""
    _cid, f, (_columns, rows) = _run(user, kind, query)
    size, page = f['pageSize'], f['page']
    return {'items': rows[(page - 1) * size:page * size], 'total': len(rows), 'page': page, 'pageSize': size}


def report_csv(user: AuthUser, kind: str, query: dict | None = None) -> HttpResponse:
    """GET /people/record-reports/<kind>.csv: every record of the filters (no paging), dates in Bikram Sambat (HR)."""
    _cid, f, (columns, rows) = _run(user, kind, query)
    rows = rows[:CSV_LIMIT]
    audit('export', f'employee_{kind}', actor_id=user.id,
          after={'rows': len(rows), 'filters': {k: v for k, v in f.items() if k not in ('page', 'pageSize')}})
    return table_response(Table(columns, rows, f'employee-{kind}'))
