"""
Ad-hoc report builder (port of apps/api/src/modules/reports/adhoc.ts). HR picks a dataset, columns, filters and a
sort. Nothing the user sends ever becomes SQL: datasets, columns and operators are looked up in the whitelist below,
each column is an ORM expression, and every value is a bound parameter. A query reads only the active company.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date
from functools import cached_property
from decimal import Decimal
from typing import Any, Callable

from django.db import models
from django.db.models import BooleanField, Case, DecimalField, ExpressionWrapper, F, Func, IntegerField, OuterRef, Q
from django.db.models import Count, Exists, StringAgg, Subquery, Sum, TextField, UUIDField, Value, When
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce, Concat, LPad, Lower, Replace, Upper
from django.db.models.lookups import Exact, GreaterThan, GreaterThanOrEqual, LessThan, LessThanOrEqual
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from empora.company_settings.fields import JsonBool, JsonString, StrictSerializer, plain_dict  # noqa: F401 - re-exported
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.validation import IsoDateField, validate
from empora.db.models import (
    Branch, CareerEvent, CostCentre, Designation, Employee, EmployeeAssignment, EmployeeEducation, EmployeeExperience,
    EmployeeFacility, EmployeeFamily, EmployeeVehicle, LeaveLedger, OrgUnit, PayslipLine, PerfReview, SalaryAssignment,
    SalaryComponent, WorkerCategory,
)

from engines.bs_calendar import ad_to_bs, fiscal_year_of

from . import periods as P
from .csv import Column

Expr = Callable[['Ctx'], Any]


@dataclass(frozen=True)
class Ctx:
    """What a column expression needs: the path from the dataset's rows to the employee ('' or 'employee__'), the report
    date (today in Nepal without one) and the company, for what is looked up once per run (the department tree, the
    retirement age)."""
    e: str
    today: date
    company_id: str = ''

    @cached_property
    def units(self) -> dict[str, tuple[str, str | None]]:
        """Each org unit's (department, sub-department), RigoHR's roll-up (periods.department_rollup)."""
        return P.department_rollup(self.company_id)

    @cached_property
    def career_facts(self) -> dict[str, dict]:
        """Facts read from each person's merged placement stretches on the report date (periods.career_facts)."""
        return P.career_facts(self.company_id, self.today)

    @cached_property
    def retirement_age(self) -> int:
        from empora.relations.services import relations_policy
        return int(relations_policy(self.company_id)['retirementAge'])

    def f(self, name: str) -> F:
        return F(self.e + name)

    @property
    def employee_ref(self) -> OuterRef:
        return OuterRef(self.e + 'id' if self.e else 'pk')

    def today_value(self) -> Value:
        return Value(self.today, output_field=models.DateField())


@dataclass(frozen=True)
class C:
    label: str
    expr: Expr
    type: str  # 'text' | 'number' | 'date' | 'bool'
    group: str = ''  # where the builder lists the column (RigoHR's customizer groups); '' = the dataset's own


@dataclass(frozen=True)
class Dataset:
    label: str
    description: str
    rows: Callable[[str], models.QuerySet] | None   # company id -> the dataset's rows (None: computed in Python)
    employee: str                                    # path from a row to its employee
    default_columns: tuple[str, ...]
    columns: dict[str, C]
    # A dataset computed in Python from merged placement periods: (definition, company, people, window) -> rows. It
    # takes a window and a "view by" (RigoHR's Branch Movement and Service Period).
    compute: Callable[..., list[dict]] | None = None
    roles: tuple[str, ...] = ('hr',)          # who may list and run it (has_role: admins always)
    module: str | None = None                 # a module the user must have to see the dataset (payroll lines: payroll)
    # Columns that depend on the company (one per pay head of the salary assignments): (company id, today) -> columns.
    extra: Callable[[str, date], dict[str, C]] | None = None

    def all_columns(self, company_id: str | None, today: date | None) -> dict[str, C]:
        if not self.extra or not company_id or today is None:
            return self.columns
        return {**self.columns, **self.extra(company_id, today)}


def field(name: str) -> Expr:
    return lambda c: F(name)


def emp(name: str) -> Expr:
    return lambda c: c.f(name)


def _placement_of(c: Ctx):
    """The placement of the row's employee on the report date (correlated to the outer, company-scoped rows)."""
    return EmployeeAssignment.objects.filter(employee=c.employee_ref, valid__contains=c.today)


def placed(path: str) -> Expr:
    """The employee's placement on the report date (branch, department, manager, employment type)."""
    return lambda c: Subquery(_placement_of(c).values(path)[:1])


def unit_part(i: int) -> Expr:
    """The department (0) or sub-department (1) of the unit the person is placed in on the report date."""
    def build(c: Ctx):
        whens = [When(org_unit_id=uid, then=Value(names[i])) for uid, names in c.units.items() if names[i]]
        if not whens:
            return Value(None, output_field=TextField())
        return Subquery(_placement_of(c).annotate(v=Case(*whens, default=Value(None), output_field=TextField())).values('v')[:1])
    return build


def placed_label(path: str, labels: dict[str, str]) -> Expr:
    """A code of the placement on the report date shown as its label ('contract_labour' as 'Contract labour')."""
    return lambda c: Subquery(_placement_of(c).annotate(v=Case(*[When(**{path: k}, then=Value(v)) for k, v in labels.items()],
                                                                default=Cast(F(path), TextField()), output_field=TextField()))
                              .values('v')[:1])


def on_probation(c: Ctx):
    """On probation on the report date: the probation end (the placement's, else the employee's) is on or after it, and
    the person was not confirmed by then (the coalesce of the HR milestones)."""
    ends = Coalesce(Subquery(_placement_of(c).values('probation_end')[:1]), c.f('probation_end'))
    unconfirmed = Q(**{c.e + 'confirmed_on__isnull': True}) | Q(**{c.e + 'confirmed_on__gt': c.today})
    return Case(When(Q(GreaterThanOrEqual(ends, c.today_value())) & unconfirmed, then=Value(True)), default=Value(False),
                output_field=BooleanField())


def retirement_date(c: Ctx):
    """Date of birth + the company's retirement age, as PostgreSQL adds years (the HR milestones' rule)."""
    return Func(c.f('dob'), Value(c.retirement_age, output_field=IntegerField()),
                template='(%(expressions)s::int))::date', arg_joiner=' + make_interval(years => ', output_field=models.DateField())


def address(kind: str, part: str) -> Expr:
    return lambda c: KT(f'{c.e}{kind}_address__{part}')


def is_set(name: str) -> Expr:
    return lambda c: ExpressionWrapper(Q(**{c.e + name + '__isnull': False}), output_field=BooleanField())


def salary_in_force(path: str) -> Expr:
    """The employee's salary assignment on the report date (as /payroll/assignments lists it): its structure."""
    return lambda c: Subquery(SalaryAssignment.objects.for_company(c.company_id)
                              .filter(employee=c.employee_ref, valid__contains=c.today).values(path)[:1])


def masked_account(c: Ctx):
    """'•••• 1234' from the last four digits kept in clear: the account number itself is never read."""
    return Case(When(**{c.e + 'bank_account_last4__isnull': False},
                     then=Concat(Value('•••• '), c.f('bank_account_last4'), output_field=TextField())),
                default=Value(None), output_field=TextField())


def underscores_to_spaces(expr: Expr) -> Expr:
    return lambda c: Replace(expr(c), Value('_'), Value(' '), output_field=TextField())


def years_between(start: Expr, end: Expr | None = None) -> Expr:
    """Years from start to end (today when None) to one decimal: round(((end - start) / 365.25)::numeric, 1)."""
    def build(c):
        stop = end(c) if end else c.today_value()
        return Func(stop, start(c), template='round(((%(expressions)s) / 365.25)::numeric, 1)', arg_joiner=' - ',
                    output_field=DecimalField())
    return build


# ---------------------------------------------------------------- career summary (RP-10)

def ymd_since(start: Expr) -> Expr:
    """From a date to the report date as years, months and days, "7y 10m 10d" (PostgreSQL age()); empty without it."""
    return lambda c: Func(c.today_value(), start(c), arg_joiner=', ', output_field=TextField(), template=(
        "(SELECT concat(extract(year FROM x)::int, 'y ', extract(month FROM x)::int, 'm ', extract(day FROM x)::int, 'd') "
        "FROM (SELECT age(%(expressions)s) AS x) s WHERE x IS NOT NULL)"))


APPLIED = CareerEvent.Status.APPLIED
K = CareerEvent.Kind


def _events(c: Ctx, *kinds: str):
    """The person's applied career events on or before the report date (cancelled and scheduled ones do not count)."""
    rows = CareerEvent.objects.for_company(c.company_id).filter(employee=c.employee_ref, status=APPLIED, effective_date__lte=c.today)
    return rows.filter(kind__in=kinds) if kinds else rows


def last_event_date(*kinds: str) -> Expr:
    return lambda c: Subquery(_events(c, *kinds).order_by('-effective_date', '-created_at').values('effective_date')[:1])


def event_count(*kinds: str) -> Expr:
    return lambda c: Coalesce(Subquery(_events(c, *kinds).values('employee').annotate(n=Count('pk')).values('n')[:1]),
                              Value(0), output_field=IntegerField())


def designation_since(c: Ctx):
    """The latest promotion or designation change on or before the report date, else the join date."""
    return Coalesce(last_event_date(K.PROMOTION, K.DESIGNATION_CHANGE)(c), c.f('join_date'), output_field=models.DateField())


KIND_LABEL = {k: str(v) for k, v in K.choices}


def last_event(c: Ctx):
    rows = _events(c).exclude(kind=K.NOTE).order_by('-effective_date', '-created_at')
    return Subquery(rows.annotate(v=Case(*[When(kind=k, then=Value(v)) for k, v in KIND_LABEL.items()],
                                         default=F('kind'), output_field=TextField())).values('v')[:1])


def joined_designation(c: Ctx):
    """The designation at joining: the hire event's, else the one before the first designation change or promotion,
    else today's."""
    hire = CareerEvent.objects.for_company(c.company_id).filter(employee=c.employee_ref, kind=K.HIRE).exclude(status=CareerEvent.Status.CANCELLED)
    first_change = (CareerEvent.objects.for_company(c.company_id).filter(employee=c.employee_ref, kind__in=(K.PROMOTION, K.DESIGNATION_CHANGE),
                                               status=APPLIED).order_by('effective_date', 'created_at'))
    return Coalesce(Subquery(hire.annotate(v=KT('details__designation')).values('v')[:1]),
                    Subquery(first_change.annotate(v=KT('before__designation')).values('v')[:1]),
                    c.f('designation'), output_field=TextField())


def from_facts(key: str, output, default=None) -> Expr:
    """A fact computed in Python per person (Ctx.career_facts), looked up by the row's employee in one bound JSON map."""
    def build(c: Ctx):
        facts = {eid: f[key] for eid, f in c.career_facts.items() if f.get(key) is not None}
        found = (Cast(Func(Value(json.dumps(facts)), Cast(c.f('id'), TextField()), arg_joiner='::jsonb ->> ',
                           template='(%(expressions)s)', output_field=TextField()), output) if facts
                 else Value(None, output_field=output))
        return Coalesce(found, Value(default), output_field=output) if default is not None else found
    return build


EDUCATION_ORDER = ('other', 'see', 'plus_two', 'diploma', 'bachelor', 'master', 'mphil', 'phd')
EDUCATION_LABEL = {'see': 'SEE', 'plus_two': '+2', 'diploma': 'Diploma', 'bachelor': 'Bachelor', 'master': 'Master',
                   'mphil': 'MPhil', 'phd': 'PhD', 'other': 'Other'}


def highest_education(path: str) -> Expr:
    """Of the highest qualification (in the order SEE, +2, diploma, bachelor, master, MPhil, PhD): its level, degree or
    year."""
    def build(c: Ctx):
        rows = (EmployeeEducation.objects.for_company(c.company_id).filter(employee=c.employee_ref)
                .annotate(rank=Case(*[When(level=lv, then=Value(i)) for i, lv in enumerate(EDUCATION_ORDER)], default=Value(-1),
                                    output_field=IntegerField()),
                          label=Case(*[When(level=k, then=Value(v)) for k, v in EDUCATION_LABEL.items()], default=F('level'),
                                     output_field=TextField()))
                .order_by('-rank', F('end_year').desc(nulls_last=True)))
        return Subquery(rows.values(path)[:1])
    return build


def last_review(path: str) -> Expr:
    """Of the latest review with a final rating, in a released or closed cycle."""
    def build(c: Ctx):
        rows = (PerfReview.objects.for_company(c.company_id).filter(employee=c.employee_ref, final_rating__isnull=False,
                                          cycle__status__in=('released', 'closed'), cycle__period_end__lte=c.today)
                .order_by('-cycle__period_end', '-created_at'))
        return Subquery(rows.values(path)[:1])
    return build


# ---------------------------------------------------------------- family (RP-12)

def _family_of(c: Ctx):
    """The person's family members (company-scoped, correlated with the row's employee)."""
    return EmployeeFamily.objects.for_company(c.company_id).filter(employee=c.employee_ref)


CHILDREN = ('son', 'daughter')


def relative(*relations: str) -> Expr:
    """The name of the person's first family member with one of these relations (in the profile's order)."""
    return lambda c: Subquery(_family_of(c).filter(relation__in=relations).order_by('sort', 'name').values('name')[:1])


def family_count(**filters) -> Expr:
    return lambda c: Coalesce(Subquery(_family_of(c).filter(**filters).values('employee').annotate(n=Count('pk')).values('n')[:1]),
                              Value(0), output_field=IntegerField())


def years_to_today(dob: Expr) -> Expr:
    """Whole years from a date of birth to the report date (PostgreSQL age())."""
    return lambda c: Cast(Func(Func(c.today_value(), dob(c), function='age'), template='extract(year FROM %(expressions)s)'),
                          IntegerField())


def children_ages(c: Ctx):
    """The ages of the person's sons and daughters on the report date, oldest first: "12, 9"."""
    rows = (_family_of(c).filter(relation__in=CHILDREN, dob__isnull=False).values('employee')
            .annotate(a=StringAgg(Cast(years_to_today(field('dob'))(c), TextField()), Value(', '), order_by=('dob', 'sort'))))
    return Subquery(rows.values('a')[:1])


def age_today(c: Ctx):
    return Cast(Func(Func(c.today_value(), c.f('dob'), function='age'), template='extract(year FROM %(expressions)s)'),
                IntegerField())


WHO = {
    'emp_code': C('Emp code', emp('emp_code'), 'text', 'Who'),
    'name': C('Name', emp('name_en'), 'text', 'Who'),
    # RigoHR's Department and Sub-department: the department the unit rolls up to, and the unit below it.
    'department': C('Department', unit_part(0), 'text', 'Placement'),
    'sub_department': C('Sub-department', unit_part(1), 'text', 'Placement'),
    'branch': C('Branch', placed('branch__name_en'), 'text', 'Placement'),
    'employee_status': C('Employee status', emp('status'), 'text', 'Who'),
}

ENGAGEMENT = {k: str(v) for k, v in EmployeeAssignment.EngagementType.choices}


def _ledger(c: Ctx, booked: bool = False, **filters):
    """The employee's ledger for the row's leave type: up to the report date, or with `booked` every row (leave approved
    for a later day is already in the ledger)."""
    rows = LeaveLedger.objects.filter(employee=OuterRef('pk'), leave_type=OuterRef('_leave_type'), **filters)
    if not booked:
        rows = rows.filter(effective_date__lte=c.today)
    return rows.values('employee').annotate(n=Sum('delta_days')).values('n')[:1]


def _balance(c: Ctx):
    """The balance after booked leave: the one the leave service and the leave pages show (LV-12)."""
    return Coalesce(Subquery(_ledger(c, booked=True), output_field=DecimalField()), Value(Decimal(0)), output_field=DecimalField())


def _balance_today(c: Ctx):
    return Coalesce(Subquery(_ledger(c), output_field=DecimalField()), Value(Decimal(0)), output_field=DecimalField())


def _used(c: Ctx):
    return -Coalesce(Subquery(_ledger(c, reason='usage'), output_field=DecimalField()), Value(Decimal(0)),
                     output_field=DecimalField())


# ---------------------------------------------------------------- placement periods and transfers (RP-9)

def _window(d: dict, today: date) -> tuple[date, date]:
    """The definition's window; by default Shrawan 1 of the fiscal year to the report date, as RigoHR opens."""
    w = d.get('window') or {}
    hi = date.fromisoformat(w['to']) if w.get('to') else today
    lo = date.fromisoformat(w['from']) if w.get('from') else date.fromisoformat(fiscal_year_of(ad_to_bs(hi)).start_ad)
    if lo > hi:
        raise BadRequestError('the window starts after it ends')
    return lo, hi


def _people_rows(people: list[dict], by: str, window: tuple[date, date], company_id: str, transfers: bool) -> list[dict]:
    lo, hi = window
    periods = P.placements(company_id, [e['id'] for e in people])
    out = []
    for e in people:
        who = {'employee_id': str(e['id']), 'emp_code': e['emp_code'], 'name': e['name_en'], 'employee_status': e['status']}
        merged = P.stretches(periods.get(str(e['id']), []), by)
        if not transfers:
            for st in merged:
                span = P.clip(st, lo, hi)
                if span:
                    out.append({**who, 'value': st.value, 'start': span[0], 'end': span[1], 'days': P.days(span),
                                'period': P.ymd(*span), 'open': st.end is None})
            continue
        moves = [t for t in P.transfers(merged) if lo <= t.on <= hi]
        for t in moves:
            out.append({**who, 'date': t.on, 'from_value': t.source.value, 'to_value': t.dest.value,
                        'days_from': P.days(P.clip(t.source, lo, hi)), 'days_to': P.days(P.clip(t.dest, lo, hi)),
                        'transfers': len(moves)})
    return out


def _placement_rows(transfers: bool):
    def compute(d: dict, company_id: str, people: list[dict], window: tuple[date, date]) -> list[dict]:
        return _people_rows(people, d.get('by') or 'branch', window, company_id, transfers)
    return compute


PY_WHO = {
    'emp_code': C('Emp code', None, 'text', 'Who'),
    'name': C('Name', None, 'text', 'Who'),
    'employee_status': C('Employee status', None, 'text', 'Who'),
}


def _pay_lines(cid: str) -> models.QuerySet:
    """Lines of locked payslips (statistical lines left out), with the placement saved with each payslip (PR-12)."""
    from empora.payroll.queries import locked_payslips
    return (PayslipLine.objects.for_company(cid).filter(payslip__in=locked_payslips().filter(run__company_id=cid).values('id'))
            .exclude(type=PayslipLine.Type.STATISTICAL)
            .annotate(_snap=F('payslip__inputs_snapshot'))
            .annotate(_branch_id=Cast(KT('_snap__placement__branchId'), UUIDField()),
                      _unit_id=Cast(KT('_snap__placement__orgUnitId'), UUIDField()),
                      _cat_id=Cast(KT('_snap__placement__workerCategoryId'), UUIDField())))


def _then(path: str) -> Expr:
    """The assignment on the last day of the payslip's period (a payslip from before placements were saved)."""
    # Tenancy: correlated to each line of the company's payslips (_pay_lines).
    return lambda c: Subquery(EmployeeAssignment.objects.filter(employee_id=OuterRef('payslip__employee_id'),
                                                                valid__contains=OuterRef('payslip__run__period__end_ad'))
                              .values(path)[:1])


def _saved(model, ref: str, fallback: str) -> Expr:
    """The name of the branch, department or worker category saved with the payslip."""
    def build(c):
        saved = Subquery(model.objects.filter(pk=OuterRef(ref)).values('name_en')[:1])
        return Case(When(Q(_snap__placement__isnull=True), then=_then(fallback)(c)), default=saved, output_field=TextField())
    return build


def _in_force(c: Ctx) -> models.QuerySet:
    """The employee's salary assignment in force today."""
    # Tenancy: correlated to each row of the company's employees (_assigned).
    return SalaryAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=c.today)


def _assigned(cid: str) -> models.QuerySet:
    """Employees with a salary assignment in force today (Nepal date)."""
    from empora.core.clock import npt_today
    # Tenancy: the assignment is correlated to each of the company's employees.
    return Employee.objects.for_company(cid).filter(
        Exists(SalaryAssignment.objects.filter(employee=OuterRef('pk'), valid__contains=npt_today())))


def _head_key(code: str) -> str:
    return 'pay_' + re.sub(r'[^a-z0-9_]', '_', code.lower())[:36]


def pay_heads(cid: str, today: date) -> dict[str, C]:
    """One column per pay head with an amount in an assignment in force today (Rigo's Income Head option), in the
    heads' order: the fixed monthly amount of the assignment."""
    codes: set[str] = set()
    for amounts in (SalaryAssignment.objects.for_company(cid).filter(valid__contains=today).values_list('base_amounts', flat=True)):
        codes.update(k for k in (amounts or {}) if re.fullmatch(r'[A-Z0-9_]{1,40}', k))
    names = {c['code']: c for c in SalaryComponent.objects.for_company(cid).filter(code__in=codes).values('code', 'name_en', 'sort_order')}
    order = sorted(codes, key=lambda k: (names[k]['sort_order'] if k in names else 10_000, k))

    def amount(code: str) -> Expr:
        money = DecimalField(max_digits=14, decimal_places=2)
        return lambda c: Subquery(_in_force(c).annotate(_a=Cast(KT(f'base_amounts__{code}'), money)).values('_a')[:1],
                                  output_field=money)
    return {_head_key(k): C(names[k]['name_en'] if k in names else k, amount(k), 'number') for k in order}


SALARY_ASSIGNMENTS = {
    'emp_code': C('EID', emp('emp_code'), 'text'),
    'name': C('Employee Name', emp('name_en'), 'text'),
    'ein': C('EIN', emp('alt_code'), 'text'),
    'gender': C('Gender', emp('gender'), 'text'),
    'tax_status': C('Tax status', lambda c: Case(When(marital_status='couple', then=Value('Married')),
                                                When(marital_status='single', then=Value('Single')),
                                                default=F('marital_status'), output_field=TextField()), 'text'),
    'employee_status': WHO['employee_status'],
    'job_status': C('Job status', placed('worker_category__name_en'), 'text'),
    'designation': C('Position', field('designation'), 'text'),
    'job_level': C('Level', field('job_level'), 'text'),
    'grade': C('Grade', field('grade'), 'text'),
    'branch': WHO['branch'],
    'department': WHO['department'],
    'join_date': C('Join date', field('join_date'), 'date'),
    # Masked as everywhere else: PAN is kept encrypted (on file or not), the account by its last four digits.
    'pan_on_file': C('PAN on file', is_set('pan_enc'), 'bool'),
    'pf_id': C('PF Number', field('pf_id'), 'text'),
    'cit_id': C('CIT No', field('cit_id'), 'text'),
    'ssf_id': C('SSF Number', field('ssf_id'), 'text'),
    'bank_code': C('Bank Name', field('bank_code'), 'text'),
    'bank_account': C('Bank Ac No', lambda c: Case(When(bank_account_last4__isnull=False,
                                                        then=Concat(Value('****'), F('bank_account_last4'), output_field=TextField())),
                                                   default=Value(None), output_field=TextField()), 'text'),
    'structure': C('Salary structure', lambda c: Subquery(_in_force(c).values('structure_version__structure__name_en')[:1]), 'text'),
    'assigned_from': C('Amounts from', lambda c: Subquery(_in_force(c).annotate(_f=Func(F('valid'), function='lower'))
                                                          .values('_f')[:1], output_field=models.DateField()), 'date'),
    'wage_basis': C('Wage basis', lambda c: Subquery(_in_force(c).values('wage_basis')[:1]), 'text'),
    'wage_rate': C('Wage rate', lambda c: Subquery(_in_force(c).values('wage_rate')[:1], output_field=DecimalField()), 'number'),
}


PAY_LINES = {
    'emp_code': WHO['emp_code'],
    'name': WHO['name'],
    'employee_status': WHO['employee_status'],
    'period': C('Period', lambda c: Concat(Cast(F('payslip__run__period__bs_year'), TextField()), Value('-'),
                                           LPad(Cast(F('payslip__run__period__bs_month'), TextField()), 2, Value('0')),
                                           output_field=TextField()), 'text'),
    'bs_year': C('Year', field('payslip__run__period__bs_year'), 'number'),
    'bs_month': C('Month', field('payslip__run__period__bs_month'), 'number'),
    'run_type': C('Run type', underscores_to_spaces(field('payslip__run__run_type')), 'text'),
    'branch': C('Branch', _saved(Branch, '_branch_id', 'branch__name_en'), 'text'),
    'department': C('Department', _saved(OrgUnit, '_unit_id', 'org_unit__name_en'), 'text'),
    'worker_category': C('Status', _saved(WorkerCategory, '_cat_id', 'worker_category__name_en'), 'text'),
    'job_level': C('Level', lambda c: Coalesce(KT('_snap__placement__jobLevel'), F('payslip__employee__job_level'),
                                               output_field=TextField()), 'text'),
    'designation': C('Designation', lambda c: Coalesce(KT('_snap__placement__designation'), F('payslip__employee__designation'),
                                                       output_field=TextField()), 'text'),
    'component': C('Pay head code', field('component_code'), 'text'),
    'component_name': C('Pay head', field('name_en'), 'text'),
    'line_type': C('Type', lambda c: Case(When(type='earning', then=Value('Income')), When(type='deduction', then=Value('Deduction')),
                                         When(type='employer_contribution', then=Value('Employer contribution')),
                                         default=F('type'), output_field=TextField()), 'text'),
    'amount': C('Amount', field('amount'), 'number'),
}


ADHOC_DATASETS: dict[str, Dataset] = {
    'employees': Dataset(
        label='Employees', description='One row per employee with job, placement and personal details (no ID or bank numbers).',
        rows=lambda cid: Employee.objects.for_company(cid), employee='',
        default_columns=('emp_code', 'name', 'designation', 'department', 'branch', 'join_date'),
        columns={
            **WHO,
            'alt_code': C('Second employee number', field('alt_code'), 'text', 'Who'),
            # Job
            'designation': C('Designation', field('designation'), 'text', 'Job'),
            'grade': C('Grade', field('grade'), 'text', 'Job'),
            'job_level': C('Level', field('job_level'), 'text', 'Job'),
            # The level's place in the Levels list (CH-3): sort by it to list people by level.
            'level_rank': C('Level rank', field('job_level_ref__rank'), 'number', 'Job'),
            'job_level_since': C('Level since', field('job_level_since'), 'date', 'Job'),
            'functional_title': C('Functional title', field('functional_title'), 'text', 'Job'),
            # Job architecture (AD-11): the family and category of the person's job title (group or filter by them).
            'job_family': C('Job family', field('designation_ref__job_family__name_en'), 'text', 'Job'),
            'job_category': C('Job title category', lambda c: Case(
                *(When(**{c.e + 'designation_ref__category': v}, then=Value(label)) for v, label in
                  (('administration', 'Administration'), ('technical', 'Technical'))),
                default=Value(None), output_field=TextField()), 'text', 'Job'),
            'join_date': C('Join date', field('join_date'), 'date', 'Job'),
            'service_years': C('Years of service', years_between(field('join_date')), 'number', 'Job'),
            'confirmed_on': C('Confirmed on', field('confirmed_on'), 'date', 'Job'),
            'probation_end': C('Probation ends', field('probation_end'), 'date', 'Job'),
            'contract_end': C('Contract ends', field('contract_end'), 'date', 'Job'),
            'retirement_date': C('Retirement date', retirement_date, 'date', 'Job'),
            'exit_date': C('Exit date', field('exit_date'), 'date', 'Job'),
            'regime': C('Retirement fund', lambda c: Upper('regime'), 'text', 'Job'),
            'ot_eligible': C('Overtime eligible', field('ot_eligible'), 'bool', 'Job'),
            # How they were hired and the appointment letter (CH-2), in Rigo's words.
            'hiring_method': C('Hiring method', lambda c: Case(
                *(When(**{c.e + 'hiring_method': v}, then=Value(label)) for v, label in Employee.HiringMethod.choices),
                default=Value(None), output_field=TextField()), 'text', 'Job'),
            'hiring_reference': C('Hiring reference', field('hiring_reference'), 'text', 'Job'),
            'appointment_letter_no': C('Appointment letter number', field('appointment_letter_no'), 'text', 'Job'),
            'appointment_letter_date': C('Appointment letter date', field('appointment_letter_date'), 'date', 'Job'),
            # Placement (on the report date)
            'job_status': C('Job status', placed('worker_category__name_en'), 'text', 'Placement'),
            'on_probation': C('On probation', on_probation, 'bool', 'Placement'),
            'employment_type': C('Employment type', placed('employment_type'), 'text', 'Placement'),
            'engagement': C('Engagement', placed_label('engagement_type', ENGAGEMENT), 'text', 'Placement'),
            'cost_centre': C('Cost centre', placed('cost_centre__name_en'), 'text', 'Placement'),
            'manager': C('Manager', placed('manager__name_en'), 'text', 'Placement'),
            'branch_province': C('Branch province', placed('branch__province'), 'text', 'Placement'),
            'branch_district': C('Branch district', placed('branch__district'), 'text', 'Placement'),
            'business_unit': C('Unit', field('business_unit'), 'text', 'Placement'),
            'cluster': C('Cluster', field('cluster'), 'text', 'Placement'),
            'work_location': C('Location', field('work_location'), 'text', 'Placement'),
            # IDs on file: whether they are, never the numbers
            'pan_on_file': C('PAN on file', is_set('pan_enc'), 'bool', 'IDs on file'),
            'citizenship_on_file': C('Citizenship on file', is_set('citizenship_no_enc'), 'bool', 'IDs on file'),
            'citizenship_district': C('Citizenship district', field('citizenship_district'), 'text', 'IDs on file'),
            'citizenship_issued_on': C('Citizenship issued on', field('citizenship_issued_on'), 'date', 'IDs on file'),
            'national_id_on_file': C('National ID on file', is_set('national_id_enc'), 'bool', 'IDs on file'),
            'passport_on_file': C('Passport on file', is_set('passport_no_enc'), 'bool', 'IDs on file'),
            'passport_expiry': C('Passport expiry', field('passport_expiry'), 'date', 'IDs on file'),
            'licence_on_file': C('Driving licence on file', is_set('licence_no_enc'), 'bool', 'IDs on file'),
            'licence_expiry': C('Driving licence expiry', field('licence_expiry'), 'date', 'IDs on file'),
            'licence_category': C('Driving licence category', field('licence_category'), 'text', 'IDs on file'),
            'bank_on_file': C('Bank account on file', is_set('bank_account_enc'), 'bool', 'IDs on file'),
            'bank_code': C('Bank', field('bank_code'), 'text', 'IDs on file'),
            # Contact
            'work_email': C('Work email', field('email'), 'text', 'Contact'),
            'work_phone': C('Work phone', lambda c: Coalesce('work_phone', 'phone'), 'text', 'Contact'),
            'personal_email': C('Personal email', field('personal_email'), 'text', 'Contact'),
            'personal_phone': C('Personal phone', field('personal_phone'), 'text', 'Contact'),
            'work_extension': C('Extension', field('work_extension'), 'text', 'Contact'),
            'work_mobile': C('Office mobile', field('work_mobile'), 'text', 'Contact'),
            # Permanent address (the keys province and district predate the group: saved reports keep running)
            'province': C('Permanent province', address('permanent', 'province'), 'text', 'Permanent address'),
            'district': C('Permanent district', address('permanent', 'district'), 'text', 'Permanent address'),
            'permanent_local_body': C('Permanent local body', address('permanent', 'municipality'), 'text', 'Permanent address'),
            'permanent_ward': C('Permanent ward', address('permanent', 'ward'), 'text', 'Permanent address'),
            'permanent_locality': C('Permanent house and locality', address('permanent', 'street'), 'text', 'Permanent address'),
            # Temporary address
            'temporary_province': C('Temporary province', address('temporary', 'province'), 'text', 'Temporary address'),
            'temporary_district': C('Temporary district', address('temporary', 'district'), 'text', 'Temporary address'),
            'temporary_local_body': C('Temporary local body', address('temporary', 'municipality'), 'text', 'Temporary address'),
            'temporary_ward': C('Temporary ward', address('temporary', 'ward'), 'text', 'Temporary address'),
            'temporary_locality': C('Temporary house and locality', address('temporary', 'street'), 'text', 'Temporary address'),
            # Personal
            'gender': C('Gender', field('gender'), 'text', 'Personal'),
            'dob': C('Date of birth', field('dob'), 'date', 'Personal'),
            'age': C('Age', age_today, 'number', 'Personal'),
            # Rigo's five words (CH-10); a record with only a tax status reads it as single or married.
            'marital_status': C('Marital status', lambda c: Coalesce(
                F('civil_status'), Case(When(marital_status='couple', then=Value('married')), default=F('marital_status'),
                                        output_field=TextField()), output_field=TextField()), 'text', 'Personal'),
            'tax_status': C('Tax status', field('marital_status'), 'text', 'Personal'),
            'blood_group': C('Blood group', field('blood_group'), 'text', 'Personal'),
            'nationality': C('Nationality', field('nationality'), 'text', 'Personal'),
            'disability': C('Disability', field('disability'), 'bool', 'Personal'),
            'skills': C('Skills', lambda c: Func(F('skills'), Value(', '), function='array_to_string',
                                                 output_field=TextField()), 'text', 'Personal'),
            # Family, as RigoHR's Family HR Master shows it
            'father': C('Father', relative('father'), 'text', 'Family'),
            'mother': C('Mother', relative('mother'), 'text', 'Family'),
            'grandfather': C('Grandfather', relative('grandfather'), 'text', 'Family'),
            'spouse': C('Spouse', relative('spouse'), 'text', 'Family'),
            'children': C('Children', family_count(relation__in=CHILDREN), 'number', 'Family'),
            'children_ages': C("Children's ages", children_ages, 'text', 'Family'),
            'dependants': C('Dependants', family_count(is_dependent=True), 'number', 'Family'),
            'nominee_on_file': C('Nominee on file', lambda c: Exists(_family_of(c).filter(is_nominee=True)), 'bool', 'Family'),
            # Career, on the report date (RigoHR's Promotion Evaluation, Current Status and Service HR Master)
            'service_period': C('Service period', ymd_since(field('join_date')), 'text', 'Career'),
            'age_ymd': C('Age in years, months and days', ymd_since(field('dob')), 'text', 'Career'),
            'time_in_level': C('Time in level', ymd_since(field('job_level_since')), 'text', 'Career'),
            'designation_since': C('Designation since', designation_since, 'date', 'Career'),
            'time_in_designation': C('Time in designation', ymd_since(designation_since), 'text', 'Career'),
            'last_promotion': C('Last promotion', last_event_date(K.PROMOTION), 'date', 'Career'),
            'promotions': C('Promotions', event_count(K.PROMOTION), 'number', 'Career'),
            'transfers': C('Transfers', event_count(K.TRANSFER), 'number', 'Career'),
            'designation_changes': C('Designation changes', event_count(K.DESIGNATION_CHANGE), 'number', 'Career'),
            'branch_transfers': C('Branch transfers since joining', from_facts('branch_transfers', IntegerField(), 0),
                                  'number', 'Career'),
            'last_event': C('Last event', last_event, 'text', 'Career'),
            'last_event_date': C('Last event date', last_event_date(), 'date', 'Career'),
            'job_status_since': C('Job status since', from_facts('job_status_since', models.DateField()), 'date', 'Career'),
            'job_status_until': C('Job status until', field('contract_end'), 'date', 'Career'),
            'joined_branch': C('Joined in branch', from_facts('joined_branch', TextField()), 'text', 'Career'),
            'joined_department': C('Joined in department', from_facts('joined_department', TextField()), 'text', 'Career'),
            'joined_job_status': C('Joined as job status', from_facts('joined_job_status', TextField()), 'text', 'Career'),
            'joined_designation': C('Joined as designation', joined_designation, 'text', 'Career'),
            'highest_education': C('Highest education', highest_education('label'), 'text', 'Career'),
            'highest_degree': C('Highest degree', highest_education('degree'), 'text', 'Career'),
            'highest_education_year': C('Highest education year', highest_education('end_year'), 'number', 'Career'),
            'last_review_rating': C('Last review rating', last_review('final_rating'), 'number', 'Career'),
            'last_review_score': C("Last review manager's score", last_review('manager_score'), 'number', 'Career'),
            'last_review_cycle': C('Last review cycle', last_review('cycle__name'), 'text', 'Career'),
        },
    ),
    'education': Dataset(
        label='Education', description='One row per qualification.',
        rows=lambda cid: EmployeeEducation.objects.for_company(cid), employee='employee__',
        default_columns=('emp_code', 'name', 'level', 'degree', 'institution', 'end_year'),
        columns={
            **WHO,
            'level': C('Level', field('level'), 'text'),
            'degree': C('Degree', field('degree'), 'text'),
            'field': C('Field', field('field'), 'text'),
            'institution': C('Institution', field('institution'), 'text'),
            'board': C('Board or university', field('board'), 'text'),
            'start_year': C('From year', field('start_year'), 'number'),
            'end_year': C('To year', field('end_year'), 'number'),
            'result': C('Result', field('result'), 'text'),
        },
    ),
    'family': Dataset(
        label='Family and nominees', description='One row per family member.',
        rows=lambda cid: EmployeeFamily.objects.for_company(cid), employee='employee__',
        default_columns=('emp_code', 'name', 'member', 'relation', 'nominee', 'share'),
        columns={
            **WHO,
            'member': C('Family member', field('name'), 'text'),
            'relation': C('Relation', underscores_to_spaces(field('relation')), 'text'),
            'member_dob': C('Member date of birth', field('dob'), 'date'),
            'occupation': C('Occupation', field('occupation'), 'text'),
            'dependent': C('Dependent', field('is_dependent'), 'bool'),
            'nominee': C('Nominee', field('is_nominee'), 'bool'),
            'share': C('Nominee share (%)', field('nominee_share'), 'number'),
            # RigoHR's Family Report and Nominee form (RP-12)
            'member_age': C('Member age', years_to_today(field('dob')), 'number'),
            'member_nationality': C('Member nationality', field('nationality'), 'text'),
            'insurance_eligible': C('Eligible for health insurance', field('insurance_eligible'), 'bool'),
            'member_phone': C('Member phone', field('phone'), 'text'),
            'member_province': C('Province', lambda c: KT('nominee_address__province'), 'text'),
            'member_district': C('District', lambda c: KT('nominee_address__district'), 'text'),
            'member_local_body': C('Local body', lambda c: KT('nominee_address__municipality'), 'text'),
            'member_ward': C('Ward', lambda c: KT('nominee_address__ward'), 'text'),
            'member_locality': C('House and locality', lambda c: KT('nominee_address__street'), 'text'),
        },
    ),
    'experience': Dataset(
        label='Previous employment', description='One row per earlier job.',
        rows=lambda cid: EmployeeExperience.objects.for_company(cid), employee='employee__',
        default_columns=('emp_code', 'name', 'organisation', 'job_title', 'from_date', 'to_date'),
        columns={
            **WHO,
            'organisation': C('Organisation', field('organisation'), 'text'),
            'job_title': C('Designation there', field('designation'), 'text'),
            'from_date': C('From', field('from_date'), 'date'),
            'to_date': C('To', field('to_date'), 'date'),
            'years': C('Years', years_between(field('from_date'),
                                              lambda c: Coalesce(F('to_date'), c.today_value())), 'number'),
            'reason_for_leaving': C('Reason for leaving', field('reason_for_leaving'), 'text'),
        },
    ),
    'career_events': Dataset(
        label='Career events', description='Hires, promotions, transfers, confirmations and separations.',
        rows=lambda cid: CareerEvent.objects.for_company(cid).exclude(status=CareerEvent.Status.CANCELLED),
        employee='employee__',
        default_columns=('emp_code', 'name', 'event', 'effective_date', 'new_designation'),
        columns={
            **WHO,
            'event': C('Event', underscores_to_spaces(field('kind')), 'text'),
            'effective_date': C('Effective date', field('effective_date'), 'date'),
            'event_status': C('Event status', field('status'), 'text'),
            'new_designation': C('New designation', lambda c: KT('details__designation'), 'text'),
            'new_grade': C('New grade', lambda c: KT('details__grade'), 'text'),
            'separation_type': C('Separation type', underscores_to_spaces(lambda c: KT('details__separationType')), 'text'),
            'note': C('Note', field('note'), 'text'),
        },
    ),
    'placements': Dataset(
        label='Placement periods',
        description='One row per stretch in the same branch, department or job status, inside the window.',
        rows=None, employee='', compute=_placement_rows(False),
        default_columns=('emp_code', 'name', 'value', 'start', 'end', 'days', 'period'),
        columns={
            **PY_WHO,
            'value': C('Branch, department or job status', None, 'text', 'Placement'),
            'start': C('From', None, 'date', 'Placement'),
            'end': C('To', None, 'date', 'Placement'),
            'days': C('Days', None, 'number', 'Placement'),
            'period': C('Years, months, days', None, 'text', 'Placement'),
            'open': C('Still there', None, 'bool', 'Placement'),
        },
    ),
    'transfers': Dataset(
        label='Transfers',
        description='One row per move to another branch, department or job status inside the window.',
        rows=None, employee='', compute=_placement_rows(True),
        default_columns=('emp_code', 'name', 'date', 'from_value', 'to_value', 'days_from', 'days_to', 'transfers'),
        columns={
            **PY_WHO,
            'date': C('Date', None, 'date', 'Transfer'),
            'from_value': C('From', None, 'text', 'Transfer'),
            'to_value': C('To', None, 'text', 'Transfer'),
            'days_from': C('Days in from', None, 'number', 'Transfer'),
            'days_to': C('Days in to', None, 'number', 'Transfer'),
            'transfers': C('Transfers in the window', None, 'number', 'Transfer'),
        },
    ),
    'leave_balances': Dataset(
        label='Leave balances', description='One row per employee and leave type, with the balance after booked leave.',
        # One row per employee and each leave type of their company (the join through company).
        rows=lambda cid: Employee.objects.for_company(cid).annotate(_leave_type=F('company__leave_types__id'))
        .filter(_leave_type__isnull=False),
        employee='',
        default_columns=('emp_code', 'name', 'leave_type', 'balance'),
        columns={
            **WHO,
            'leave_type': C('Leave type', field('company__leave_types__name_en'), 'text'),
            'leave_code': C('Leave code', field('company__leave_types__code'), 'text'),
            'balance': C('Balance (days)', _balance, 'number'),
            'balance_today': C('Balance today (days)', _balance_today, 'number'),
            'used': C('Used (days)', _used, 'number'),
            'paid': C('Paid leave', field('company__leave_types__paid'), 'bool'),
        },
    ),
    # Rigo's Profile › Assets (CH-14): facilities and personal vehicles (the report builder is HR only).
    'facilities': Dataset(
        label='Facilities', description='One row per facility given to an employee, current and ended.',
        rows=lambda cid: EmployeeFacility.objects.for_company(cid), employee='employee__',
        default_columns=('emp_code', 'name', 'facility', 'start_date', 'end_date'),
        columns={
            **WHO,
            'facility': C('Facility', field('name'), 'text'),
            'description': C('Description', field('description'), 'text'),
            'start_date': C('Start date', field('start_date'), 'date'),
            'end_date': C('End date', field('end_date'), 'date'),
            'current': C('Current', lambda c: ExpressionWrapper(Q(end_date__isnull=True) | Q(end_date__gte=c.today),
                                                                output_field=BooleanField()), 'bool'),
            'note': C('Internal note', field('note'), 'text'),
        },
    ),
    'vehicles': Dataset(
        label='Personal vehicles', description='One row per personal vehicle of an employee.',
        rows=lambda cid: EmployeeVehicle.objects.for_company(cid), employee='employee__',
        default_columns=('emp_code', 'name', 'vehicle_type', 'brand', 'model', 'number'),
        columns={
            **WHO,
            'vehicle_type': C('Vehicle type', lambda c: Func(F('vehicle_type'), function='initcap', output_field=TextField()), 'text'),
            'brand': C('Brand', field('brand'), 'text'),
            'model': C('Model', field('model'), 'text'),
            'number': C('Vehicle number', field('number'), 'text'),
        },
    ),
    'payslip_lines': Dataset(
        label='Pay lines', description='One row per pay head of each locked payslip, with the branch, department and level it was paid under.',
        rows=_pay_lines, employee='payslip__employee__',
        default_columns=('period', 'run_type', 'emp_code', 'name', 'branch', 'component_name', 'line_type', 'amount'),
        columns=PAY_LINES, module='payroll',
    ),
    'salary_assignments': Dataset(
        label='Employee pay master',
        description="One row per employee with a salary assignment in force today: identifiers, placement, and each pay head's "
                    'fixed monthly amount.',
        rows=_assigned, employee='',
        default_columns=('name', 'emp_code', 'ein', 'gender', 'tax_status'),
        columns=SALARY_ASSIGNMENTS, module='payroll', extra=pay_heads,
    ),
    # Rigo's Employee Pay Master, for the cut-over check (docs/rigo-parity RP-1): job status, fund and statutory numbers,
    # bank and salary structure side by side. No encrypted value is read: PAN, bank account and citizenship number are
    # only checked for being on file, and the account shows its last four digits.
    'pay_master': Dataset(
        label='Pay master', roles=('hr', 'payroll_admin'),
        description='One row per employee with job status, retirement fund, SSF, PF and CIT numbers, bank and salary '
                    'structure (no full PAN or account numbers).',
        rows=lambda cid: Employee.objects.for_company(cid), employee='',
        default_columns=('emp_code', 'name', 'worker_category', 'regime', 'ssf_id', 'pf_id', 'bank_code', 'bank_account',
                         'pan_on_file', 'structure'),
        columns={
            **WHO,
            'designation': C('Designation', field('designation'), 'text'),
            'grade': C('Grade', field('grade'), 'text'),
            'job_level': C('Level', field('job_level'), 'text'),
            'level_rank': C('Level rank', field('job_level_ref__rank'), 'number'),
            'worker_category': C('Job status', placed('worker_category__name_en'), 'text'),
            'payroll_eligible': C('Payroll eligible', placed('worker_category__payroll_eligible'), 'bool'),
            'engagement_type': C('Engagement', underscores_to_spaces(placed('engagement_type')), 'text'),
            'employment_type': C('Employment type', underscores_to_spaces(placed('employment_type')), 'text'),
            'regime': C('Retirement fund', lambda c: Upper('regime'), 'text'),
            'ssf_id': C('SSF No', field('ssf_id'), 'text'),
            'pf_id': C('PF No', field('pf_id'), 'text'),
            'cit_id': C('CIT No', field('cit_id'), 'text'),
            'cit_code': C('CIT code', field('cit_code'), 'text'),
            'pay_mode': C('Payment mode', lambda c: Case(When(pay_mode='bank', then=Value('Bank Deposit')),
                                                         When(pay_mode='cash', then=Value('Cash')), default=Value(None),
                                                         output_field=TextField()), 'text'),
            'bank_code': C('Bank', field('bank_code'), 'text'),
            'bank_branch': C('Bank branch', field('bank_branch'), 'text'),
            'bank_account': C('Bank account', masked_account, 'text'),
            'account_last_digits': C('Account last 4 digits', field('bank_account_last4'), 'text'),
            'bank_on_file': C('Bank account on file', is_set('bank_account_enc'), 'bool'),
            'pan_on_file': C('PAN on file', is_set('pan_enc'), 'bool'),
            'citizenship_on_file': C('Citizenship no. on file', is_set('citizenship_no_enc'), 'bool'),
            'is_resident': C('Resident', field('is_resident'), 'bool'),
            'remote_area_class': C('Remote area class', field('remote_area_class'), 'text'),
            'disability': C('Disability', field('disability'), 'bool'),
            'structure': C('Salary structure', salary_in_force('structure_version__structure__code'), 'text'),
            'structure_name': C('Salary structure name', salary_in_force('structure_version__structure__name_en'), 'text'),
            'structure_version': C('Structure version', salary_in_force('structure_version__version'), 'number'),
        },
    ),
}


OPS = ('eq', 'neq', 'contains', 'starts', 'gt', 'gte', 'lt', 'lte', 'empty', 'not_empty', 'in', 'not_in')
LIST_OPS = ('in', 'not_in')   # "is any of" / "is none of" (RigoHR's Include / Leave out)


# ---------------------------------------------------------------- pick lists (RP-3)

DISTINCT = 'distinct'   # the values the column takes in the company


def _names(model) -> Callable[[Ctx], list]:
    return lambda c: list(model.objects.for_company(c.company_id).values_list('name_en', flat=True))


def _codes(choices) -> Callable[[Ctx], list]:
    return lambda c: [k for k, _ in choices]


#: Where a text column's pick list comes from: a master of the company, a fixed list of what the column shows, or the
#: distinct values it takes. A column not listed has no pick list (free text: "contains" and "starts with").
OPTIONS: dict[str, Any] = {
    'branch': _names(Branch),
    'department': lambda c: sorted({names[0] for names in c.units.values()}),
    'sub_department': lambda c: sorted({names[1] for names in c.units.values() if names[1]}),
    'employee_status': _codes(Employee.Status.choices),
    'designation': lambda c: [*_names(Designation)(c), *Employee.objects.for_company(c.company_id)
                              .exclude(designation__isnull=True).values_list('designation', flat=True).distinct()],
    'job_status': _names(WorkerCategory),
    'cost_centre': _names(CostCentre),
    'employment_type': _codes(EmployeeAssignment.EmploymentType.choices),
    'engagement': lambda c: [str(v) for _, v in EmployeeAssignment.EngagementType.choices],
    'gender': _codes(Employee.Gender.choices),
    'marital_status': lambda c: sorted({'married' if k == 'couple' else k for k, _ in Employee.MaritalStatus.choices}
                                       | {k for k, _ in Employee.CivilStatus.choices}),
    'tax_status': _codes(Employee.MaritalStatus.choices),
    'hiring_method': lambda c: [str(v) for _, v in Employee.HiringMethod.choices],
    'blood_group': _codes(Employee.BloodGroup.choices),
    'regime': lambda c: [k.upper() for k, _ in Employee.Regime.choices],
    **{k: DISTINCT for k in (
        'job_level', 'job_family', 'job_category', 'grade', 'functional_title', 'business_unit', 'cluster', 'work_location', 'nationality', 'province',
        'district', 'permanent_local_body', 'temporary_province', 'temporary_district', 'temporary_local_body',
        'branch_province', 'branch_district', 'citizenship_district', 'licence_category', 'manager',
        # the other datasets
        'level', 'relation', 'event', 'event_status', 'separation_type', 'leave_type', 'leave_code')},
}
MAX_OPTIONS = 500


def column_options(dataset: str, column: str, company_id: str, today: date) -> list[str]:
    """The pick list of a builder column: at most 500 values, from the active company only."""
    ds = ADHOC_DATASETS.get(dataset)
    if not ds:
        raise BadRequestError('unknown dataset')
    c = ds.columns.get(column)
    src = OPTIONS.get(column) if c and c.type == 'text' else None
    if not c:
        raise BadRequestError(f'unknown column "{column}" for {ds.label}')
    if not src:
        raise BadRequestError(f'{c.label} has no list of values')
    ctx = Ctx(ds.employee, today, company_id)
    if ds.compute:
        return []   # computed per window: typed, not picked
    if src == DISTINCT:
        values = (ds.rows(company_id).annotate(v=c.expr(ctx)).exclude(v__isnull=True).order_by('v')
                  .values_list('v', flat=True).distinct()[:MAX_OPTIONS])
    else:
        values = src(ctx)
    return sorted({str(v) for v in values if v not in (None, '')}, key=str.lower)[:MAX_OPTIONS]
KEY = r'^[a-z_][a-z0-9_]{0,39}$'


def _key(**kw) -> JsonString:
    return JsonString(pattern=KEY, **kw)


@extend_schema_field(OpenApiTypes.ANY)
class FilterValue(serializers.Field):
    """A filter value: a string of at most 200 characters, a number or a boolean (or nothing); for "is any of" and "is
    none of", a list of at most 200 such strings."""

    def to_internal_value(self, v):
        if isinstance(v, list):
            if not 0 < len(v) <= 200 or not all(isinstance(x, str) and len(x) <= 200 for x in v):
                raise serializers.ValidationError('Invalid input')
            return v
        if isinstance(v, str):
            if len(v) > 200:
                raise serializers.ValidationError('Invalid input')
            return v
        if isinstance(v, (bool, int, float)):
            return v
        raise serializers.ValidationError('Invalid input')

    def to_representation(self, value):
        return value


class FilterIn(StrictSerializer):
    column = _key()
    op = serializers.ChoiceField(OPS)
    value = FilterValue(required=False, allow_null=True)


class SortIn(StrictSerializer):
    column = _key()
    dir = serializers.ChoiceField(('asc', 'desc'), default='asc')


#: RigoHR's HR Master Scope (Active / Retired / All), decided by dates on the report date.
SCOPES = ('current', 'left', 'everyone')


# {"from": ..., "to": ...}: "from" is a Python keyword, so the class is built with type().
WindowIn = type('WindowIn', (StrictSerializer,), {'from': IsoDateField(required=False, allow_null=True),
                                                 'to': IsoDateField(required=False, allow_null=True)})


class SummaryIn(StrictSerializer):
    """RigoHR's Employee Count: count the rows by one or two columns, optionally split into columns by a third."""
    rows = serializers.ListField(child=_key(), min_length=1, max_length=2)
    pivot = _key(required=False, allow_null=True)
    measure = serializers.ChoiceField(('count', 'sum', 'avg'), default='count')
    of = _key(required=False, allow_null=True)      # the number column summed or averaged


class AdhocDefinitionIn(StrictSerializer):
    dataset = _key()
    columns = serializers.ListField(child=_key(), min_length=1, max_length=30)
    filters = serializers.ListField(child=FilterIn(), max_length=15, default=list)
    sort = SortIn(required=False, allow_null=True)
    includeExited = JsonBool(default=False)
    # RigoHR's Report Date and Scope. A definition with neither runs as before: today, the active people (everyone
    # with includeExited).
    asOf = IsoDateField(required=False, allow_null=True)
    scope = serializers.ChoiceField(SCOPES, required=False, allow_null=True)
    # Placement periods and Transfers: the window (default Shrawan 1 to the report date) and the view by.
    window = WindowIn(required=False, allow_null=True)
    by = serializers.ChoiceField(P.BY, required=False, allow_null=True)
    # Counts instead of rows (RP-5).
    summary = SummaryIn(required=False, allow_null=True)


def _in_scope(d: dict, path: str, on: date) -> Q:
    """Who a definition lists. With a scope or a report date, by dates as headcount-on-date counts: current on D =
    joined on or before D and not left before it; left = left before D (or marked as left with no date); everyone.
    Without either, the active people today (or everyone with includeExited), as before."""
    scope = d.get('scope') or ('everyone' if d.get('includeExited') else None if not d.get('asOf') else 'current')
    if scope is None:
        return Q(**{path + 'status': Employee.Status.ACTIVE})
    if scope == 'everyone':
        return Q()
    left = Q(**{path + 'exit_date__lt': on}) | Q(**{path + 'exit_date__isnull': True, path + 'status': Employee.Status.EXITED})
    if scope == 'left':
        return left
    joined = Q(**{path + 'join_date__isnull': True}) | Q(**{path + 'join_date__lte': on})
    return joined & ~left


def parse_definition(data: Any) -> dict:
    return plain_dict(validate(AdhocDefinitionIn, data))


def _coerce(type_: str, v: Any, column: str) -> Any:
    if v is None or v == '':
        raise BadRequestError(f'enter a value for the filter on {column}')
    if type_ == 'number':
        try:
            n = float(v)
        except (TypeError, ValueError):
            raise BadRequestError(f'{column} needs a number')
        if n != n or n in (float('inf'), float('-inf')):
            raise BadRequestError(f'{column} needs a number')
        return int(n) if n.is_integer() else n
    if type_ == 'date':
        s = str(v)
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
            raise BadRequestError(f'{column} needs a date')
        return s
    if type_ == 'bool':
        if v is True or v in ('true', 'yes'):
            return True
        if v is False or v in ('false', 'no'):
            return False
        raise BadRequestError(f'{column} needs yes or no')
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


@dataclass(frozen=True)
class BuiltQuery:
    rows: models.QuerySet        # limited, ordered, values() of the chosen columns (as `c_<key>`) and the employee
    count: models.QuerySet       # the same rows without limit, for the total
    keys: list[str]
    columns: list[Column]

    def fetch(self) -> list[dict]:
        """The rows, each with its employee's id (hidden: it opens the record and is not a column of the CSV)."""
        return [{**{k: r[f'c_{k}'] for k in self.keys}, 'employee_id': str(r['row_employee'])} for r in self.rows]


_COMPARE = {'eq': Exact, 'gt': GreaterThan, 'gte': GreaterThanOrEqual, 'lt': LessThan, 'lte': LessThanOrEqual}


def _as_text(expr):
    return Cast(expr, TextField())


def _dataset(d: dict, company_id: str, today: str, allowed: Callable[[str], bool] = lambda module: True) -> tuple[Dataset, Ctx]:
    """The definition's dataset, with the company's own columns (pay heads) added, and its context. `allowed` says
    whether the user has a module the dataset needs."""
    ds = ADHOC_DATASETS.get(d['dataset'])
    if not ds:
        raise BadRequestError('unknown dataset')
    if ds.module and not allowed(ds.module):
        raise ForbiddenError(f'{ds.label} needs the {ds.module} module')
    # Placement, age, years of service and balances on the report date (today without one).
    ctx = Ctx(ds.employee, date.fromisoformat(d.get('asOf') or today), company_id)
    if ds.extra:
        ds = replace(ds, columns=ds.all_columns(company_id, ctx.today), extra=None)
    return ds, ctx


def _column(ds: Dataset, k: str) -> C:
    c = ds.columns.get(k)
    if not c:
        raise BadRequestError(f'unknown column "{k}" for {ds.label}')
    return c


def build_adhoc_query(d: dict, company_id: str, today: str, limit: int,
                      allowed: Callable[[str], bool] = lambda module: True) -> BuiltQuery:
    """The queryset for a parsed definition, scoped to the company: the chosen columns, the filters (bound values) and
    the sort, at most `limit` rows. `allowed` says whether the user has a module a dataset needs."""
    ds, ctx = _dataset(d, company_id, today, allowed)
    if ds.compute:
        return _build_computed(d, ds, ctx, limit)
    keys = list(dict.fromkeys(d['columns']))
    qs = _filtered(d, ds, ctx, keys + ([d['sort']['column']] if d.get('sort') else []))
    col = lambda k: _column(ds, k)  # noqa: E731
    emp_code = F(ds.employee + 'emp_code').asc()
    sort = d.get('sort')
    if sort:
        by = F(f'c_{sort["column"]}')
        qs = qs.order_by(by.desc(nulls_last=True) if sort.get('dir') == 'desc' else by.asc(nulls_last=True), emp_code)
    else:
        qs = qs.order_by(emp_code)
    lim = max(1, min(limit, 10_000))
    who = F(ds.employee + 'id') if ds.employee else F('pk')
    return BuiltQuery(rows=qs.values(*(f'c_{k}' for k in keys), row_employee=who)[:lim], count=qs.order_by(), keys=keys,
                      columns=[Column(k, col(k).label, col(k).type) for k in keys])


def _filtered(d: dict, ds: Dataset, ctx: Ctx, keys: list[str]):
    """The dataset's rows with the columns in `keys` and in the filters annotated (as `c_<key>`), in the definition's
    scope on the report date, and filtered."""
    company_id = ctx.company_id
    col = lambda k: _column(ds, k)  # noqa: E731
    used = list(dict.fromkeys(list(keys) + [f['column'] for f in d.get('filters', [])]))
    qs = ds.rows(company_id).annotate(**{f'c_{k}': col(k).expr(ctx) for k in used})
    qs = qs.filter(_in_scope(d, ds.employee, ctx.today))
    for f in d.get('filters', []):
        c = col(f['column'])
        alias, op = f'c_{f["column"]}', f['op']
        ref = F(alias)
        if op in ('empty', 'not_empty'):
            blank = (Q(**{f'{alias}__isnull': True}) | Q(Exact(_as_text(ref), Value(''))) if c.type == 'text'
                     else Q(**{f'{alias}__isnull': True}))
            qs = qs.filter(blank if op == 'empty' else ~blank)
        elif op in LIST_OPS:
            # "is any of" / "is none of", case-insensitive like "is". "Is none of" keeps the rows with no value, as
            # RigoHR's Leave out does ("is not" keeps dropping them).
            values = f.get('value')
            if c.type != 'text':
                raise BadRequestError(f'{c.label} cannot be matched against a list')
            if not isinstance(values, list) or not values:
                raise BadRequestError(f'choose at least one value for the filter on {c.label}')
            lower = f'{alias}_lower'
            qs = qs.alias(**{lower: Lower(_as_text(ref))})
            match = Q(**{f'{lower}__in': [v.lower() for v in values]})
            qs = qs.filter(match if op == 'in' else Q(**{f'{alias}__isnull': True}) | Q(**{lower: ''}) | ~match)
        elif isinstance(f.get('value'), list):
            raise BadRequestError(f'a list of values needs "is any of" or "is none of" ({c.label})')
        elif op in ('contains', 'starts'):
            s = str(_coerce('text', f.get('value'), c.label))
            text = f'{alias}_text'
            qs = qs.alias(**{text: _as_text(ref)}).filter(**{f'{text}__{"icontains" if op == "contains" else "istartswith"}': s})
        else:
            v = _coerce(c.type, f.get('value'), c.label)
            lookup = _COMPARE.get('eq' if op == 'neq' else op)
            if c.type == 'text' and op in ('eq', 'neq'):
                cond = Exact(Lower(_as_text(ref)), Lower(Value(v)))
            elif c.type == 'text':
                cond = lookup(_as_text(ref), Value(v))
            elif c.type == 'date':
                cond = lookup(ref, Value(date.fromisoformat(v), output_field=models.DateField()))
            elif c.type == 'bool':
                if op not in ('eq', 'neq'):
                    raise BadRequestError(f'{c.label} can only be compared with "is" or "is not"')
                cond = Exact(ref, Value(v, output_field=BooleanField()))
            else:
                cond = lookup(ref, Value(Decimal(str(v)), output_field=DecimalField()))
            # `<>` is NOT (=): a row whose value is empty matches neither, as in SQL.
            qs = qs.filter(~Q(cond) if op == 'neq' else cond)
    return qs


#: At most this many groups in a summary.
MAX_GROUPS = 5_000


@dataclass
class Group:
    values: tuple            # the value of each grouping column
    n: int                   # rows counted
    total: Decimal | None    # the sum of the measured column (None: no value, or nothing measured)
    measured: int            # rows with a value in the measured column


def grouped(d: dict, company_id: str, today: str, keys: list[str], of: str | None,
            allowed: Callable[[str], bool] = lambda module: True) -> tuple[list[Column], list[Group]]:
    """The definition's rows, in scope and filtered as a run lists them, counted by the columns in `keys` (with the
    sum of the number column `of`): the columns and one Group per combination of values."""
    ds, ctx = _dataset(d, company_id, today, allowed)
    for k in keys:
        _column(ds, k)
    if of and _column(ds, of).type != 'number':
        raise BadRequestError(f'{_column(ds, of).label} is not a number: count instead, or choose a number column')
    if ds.compute:
        rows, columns = _computed_rows(d, ds, ctx)
        acc: dict[tuple, Group] = {}
        for r in rows:
            g = acc.setdefault(tuple(r.get(k) for k in keys), Group(tuple(r.get(k) for k in keys), 0, None, 0))
            g.n += 1
            if of and r.get(of) is not None:
                g.total, g.measured = (g.total or 0) + Decimal(str(r[of])), g.measured + 1
        found = list(acc.values())
    else:
        columns = {k: Column(k, c.label, c.type) for k, c in ds.columns.items()}
        qs = _filtered(d, ds, ctx, keys + ([of] if of else []))
        agg = {'n': Count('pk')} | ({'s': Sum(F(f'c_{of}')), 'k': Count(F(f'c_{of}'))} if of else {})
        found = [Group(tuple(r[f'c_{k}'] for k in keys), r['n'], r.get('s'), r.get('k') or 0)
                 for r in qs.order_by().values(*(f'c_{k}' for k in keys)).annotate(**agg)[:MAX_GROUPS + 1]]
    if len(found) > MAX_GROUPS:
        raise BadRequestError('too many groups: choose columns with fewer values to count by')
    return [columns[k] for k in keys + ([of] if of else [])], found


class _Total:
    def __init__(self, n: int):
        self.n = n

    def count(self) -> int:
        return self.n


@dataclass(frozen=True)
class ComputedQuery:
    """The rows of a computed dataset, already filtered and sorted, with the BuiltQuery interface."""
    found: list[dict]
    total: int
    keys: list[str]
    columns: list[Column]

    @property
    def count(self) -> _Total:
        return _Total(self.total)

    def fetch(self) -> list[dict]:
        return [{**{k: r.get(k) for k in self.keys}, 'employee_id': r['employee_id']} for r in self.found]


def _py_match(c: C, op: str, have: Any, want: Any) -> bool:
    """One filter on a computed row, as the SQL filters decide it (text case-insensitive; an empty value matches
    neither "is" nor "is not", but does match "is none of")."""
    empty = have is None or have == ''
    if op in ('empty', 'not_empty'):
        return empty == (op == 'empty')
    if op in LIST_OPS:
        if c.type != 'text':
            raise BadRequestError(f'{c.label} cannot be matched against a list')
        if not isinstance(want, list) or not want:
            raise BadRequestError(f'choose at least one value for the filter on {c.label}')
        inside = not empty and str(have).lower() in {str(v).lower() for v in want}
        return inside if op == 'in' else not inside
    if isinstance(want, list):
        raise BadRequestError(f'a list of values needs "is any of" or "is none of" ({c.label})')
    if op in ('contains', 'starts'):
        s = str(_coerce('text', want, c.label)).lower()
        return not empty and (s in str(have).lower() if op == 'contains' else str(have).lower().startswith(s))
    v = _coerce(c.type, want, c.label)
    if empty:
        return False
    if c.type == 'text':
        a, b = str(have).lower(), str(v).lower()
    elif c.type == 'date':
        a, b = have, date.fromisoformat(v)
    elif c.type == 'bool':
        if op not in ('eq', 'neq'):
            raise BadRequestError(f'{c.label} can only be compared with "is" or "is not"')
        a, b = bool(have), v
    else:
        a, b = Decimal(str(have)), Decimal(str(v))
    return {'eq': a == b, 'neq': a != b, 'gt': a > b, 'gte': a >= b, 'lt': a < b, 'lte': a <= b}[op]


def _build_computed(d: dict, ds: Dataset, ctx: Ctx, limit: int) -> ComputedQuery:
    keys = list(dict.fromkeys(d['columns']))
    for k in keys:
        _column(ds, k)
    rows, columns = _computed_rows(d, ds, ctx)
    lim = max(1, min(limit, 10_000))
    return ComputedQuery(rows[:lim], len(rows), keys, [columns[k] for k in keys])


def _computed_rows(d: dict, ds: Dataset, ctx: Ctx) -> tuple[list[dict], dict[str, Column]]:
    """A computed dataset's rows in scope, filtered and sorted, and its columns (their labels follow the view by)."""
    col = lambda k: _column(ds, k)  # noqa: E731
    window = _window(d, ctx.today)
    people = list(Employee.objects.for_company(ctx.company_id).filter(_in_scope(d, '', window[1]))
                  .values('id', 'emp_code', 'name_en', 'status'))
    rows = ds.compute(d, ctx.company_id, people, window)
    for f in d.get('filters', []):
        c = col(f['column'])
        rows = [r for r in rows if _py_match(c, f['op'], r.get(f['column']), f.get('value'))]
    sort = d.get('sort')
    rows.sort(key=lambda r: r['emp_code'] or '')
    if sort:
        col(sort['column'])
        k, desc = sort['column'], sort.get('dir') == 'desc'
        present = sorted((r for r in rows if r.get(k) is not None), key=lambda r: r[k], reverse=desc)
        rows = present + [r for r in rows if r.get(k) is None]
    by = d.get('by') or 'branch'
    label = {'value': P.BY_LABEL[by]} if d['dataset'] == 'placements' else {
        'from_value': f'From {P.BY_LABEL[by].lower()}', 'to_value': f'To {P.BY_LABEL[by].lower()}'}
    return rows, {k: Column(k, label.get(k, c.label), c.type) for k, c in ds.columns.items()}


def datasets(allowed: Callable[[str], bool] = lambda module: True, company_id: str | None = None, today: date | None = None,
             *, may: Callable[[Dataset], bool] = lambda d: True) -> dict:
    """What the builder can offer: datasets with their whitelisted columns (and the company's pay heads, given the
    company and today), and the operators. A dataset that needs a module the user lacks, or that `may` refuses (its
    roles), is left out."""
    return {'datasets': [{'key': k, 'label': d.label, 'description': d.description,
                          'columns': [{'key': ck, 'label': c.label, 'type': c.type, 'group': c.group or d.label,
                                       'options': c.type == 'text' and ck in OPTIONS and not d.compute}
                                      for ck, c in d.all_columns(company_id, today).items()],
                          'window': d.compute is not None,
                          'defaultColumns': list(d.default_columns)} for k, d in ADHOC_DATASETS.items()
                         if (not d.module or allowed(d.module)) and may(d)],
            'operators': list(OPS)}
