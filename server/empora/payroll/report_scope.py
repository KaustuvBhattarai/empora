"""
What every payroll report shares (docs/rigo-parity/09-payroll-reports.md PR-11, PR-12):

- the period a query names: one BS month, a range of BS months or a fiscal year (`window`);
- the filters, applied to the placement SAVED WITH EACH PAYSLIP (payroll/runs.py run_placements), never to today's
  placement, so a report reprinted after a transfer still puts each person where they were paid (`scoped`);
- the names of those saved placements for display (`slip_placements`);
- the BS months and fiscal years that have locked payslips, for the pickers (`report_periods`), and the values the
  filter selects offer (`filter_options`);
- for the leave encashment and settlement reports (PR-6, PR-8), which read people rather than payslips, the branch and
  department choice of the HR reports (`ScopeIn`, `scope_filter`).

A payslip calculated before placements were kept has no saved placement: it falls back to the person's assignment on
the last day of its period, which is what such a payslip was paid under unless a change was back-dated later.
"""
from __future__ import annotations

from datetime import date

from django.db.models import Exists, F, OuterRef, Q
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN, bs_month_bounds, fiscal_year

from empora.core.auth import AuthUser, company_id_of
from empora.db.models import Branch, Employee, EmployeeAssignment, OrgUnit, PayrollRun, WorkerCategory

from .addon import run_label
from .queries import locked_payslips

# The saved placement key and the assignment column it was copied from.
SAVED = {'branchId': 'branch_id', 'orgUnitId': 'org_unit_id', 'workerCategoryId': 'worker_category_id'}


def month_label(bs_year: int, bs_month: int) -> str:
    return f'{BS_MONTH_NAMES_EN[bs_month - 1]} {bs_year}'


def rigo_month(bs_year: int, bs_month: int) -> str:
    """Rigo's way of naming a pay month ('Kartik - 2083')."""
    return f'{BS_MONTH_NAMES_EN[bs_month - 1]} - {bs_year}'


def _ym(s: str) -> tuple[int, int]:
    y, m = s.split('-')
    return int(y), int(m)


def window(qy: dict) -> dict | None:
    """The period the query names, or None: {'fromAd', 'toAd', 'label', 'kind': 'month'|'range'|'fy', ...}."""
    if qy.get('bsYear') and qy.get('bsMonth'):
        b = bs_month_bounds(qy['bsYear'], qy['bsMonth'])
        return {'kind': 'month', 'fromAd': b['startAd'], 'toAd': b['endAd'], 'days': b['days'], 'bsYear': qy['bsYear'],
                'bsMonth': qy['bsMonth'], 'label': month_label(qy['bsYear'], qy['bsMonth'])}
    if qy.get('from') or qy.get('to'):
        fy, fm = _ym(qy.get('from') or qy['to'])
        ty, tm = _ym(qy.get('to') or qy['from'])
        return {'kind': 'range', 'fromAd': bs_month_bounds(fy, fm)['startAd'], 'toAd': bs_month_bounds(ty, tm)['endAd'],
                'label': f'{month_label(fy, fm)} to {month_label(ty, tm)}'}
    if qy.get('fiscalYearStart'):
        f = fiscal_year(qy['fiscalYearStart'])
        return {'kind': 'fy', 'fromAd': f.start_ad, 'toAd': f.end_ad, 'fiscalYearStart': f.start_year, 'label': f'FY {f.label}'}
    return None


def subtree(company_id: str, unit_id) -> list[str]:
    """A department and every unit below it."""
    from empora.reports.people import _subtree
    return sorted(_subtree(company_id, str(unit_id)))


def _placed(key: str, values: list[str]) -> Q:
    """Payslips whose saved placement has one of `values` under `key`; a payslip without a saved placement matches on
    the assignment covering its period's last day."""
    col = SAVED[key]
    # Tenancy: correlated to each payslip of a queryset the caller scoped to its company.
    then = EmployeeAssignment.objects.filter(employee_id=OuterRef('employee_id'), valid__contains=OuterRef('run__period__end_ad'),
                                             **{f'{col}__in': values})
    return (Q(**{f'inputs_snapshot__placement__{key}__in': values})
            | (Q(inputs_snapshot__placement__isnull=True) & Exists(then)))


def population_q(population: str, to_ad, prefix: str = 'employee__') -> Q:
    """Active: no exit on or before the end of the period. Retired: an exit on or before it (Rigo's employee group)."""
    if population == 'active':
        return Q(**{f'{prefix}exit_date__isnull': True}) | Q(**{f'{prefix}exit_date__gt': to_ad})
    if population == 'retired':
        return Q(**{f'{prefix}exit_date__lte': to_ad})
    return Q()


def scoped(company_id: str, slips, qy: dict, *, to_ad=None):
    """Payslips narrowed by the shared filters of the query. `to_ad` is the end of the period for the employee group
    (the query's own window when not given)."""
    if qy.get('employeeId'):
        slips = slips.filter(employee_id=qy['employeeId'])
    if qy.get('branchId'):
        slips = slips.filter(_placed('branchId', [str(qy['branchId'])]))
    if qy.get('orgUnitId'):
        slips = slips.filter(_placed('orgUnitId', subtree(company_id, qy['orgUnitId'])))
    if qy.get('workerCategoryId'):
        slips = slips.filter(_placed('workerCategoryId', [str(qy['workerCategoryId'])]))
    if qy.get('jobLevel'):
        lvl = qy['jobLevel']
        slips = slips.filter(Q(inputs_snapshot__placement__jobLevel=lvl)
                             | (~Q(inputs_snapshot__placement__has_key='jobLevel') & Q(employee__job_level__iexact=lvl)))
    if qy.get('bank'):
        slips = slips.filter(employee__bank_code__iexact=qy['bank'])
    if qy.get('businessUnit'):
        slips = slips.filter(employee__business_unit__iexact=qy['businessUnit'])
    pop = qy.get('population') or 'all'
    if pop != 'all':
        end = to_ad or (window(qy) or {}).get('toAd')
        if end:
            slips = slips.filter(population_q(pop, end))
    return slips


def slip_placements(company_id: str, rows: list[dict]) -> dict[str, dict]:
    """
    {payslip id: {'branchId', 'branch', 'orgUnitId', 'department', 'designation', 'jobLevel', 'saved'}} for rows with
    'id', 'employee_id', 'placement' (the saved snapshot or None), 'end_ad' (the period's last day) and, for the
    fallbacks, 'designation' and 'job_level' (the employee's own). `saved` is False when the payslip predates saved
    placements and the assignment on its period's last day stands in.
    """
    missing: dict[str, set[str]] = {}
    for r in rows:
        if not r.get('placement'):
            missing.setdefault(str(r['end_ad']), set()).add(str(r['employee_id']))
    fallback: dict[tuple[str, str], dict] = {}
    for day, ids in missing.items():
        for a in (EmployeeAssignment.objects.for_company(company_id).filter(employee_id__in=list(ids), valid__contains=date.fromisoformat(day))
                  .values('employee_id', 'branch_id', 'org_unit_id')):
            fallback[(day, str(a['employee_id']))] = {'branchId': str(a['branch_id']) if a['branch_id'] else None,
                                                     'orgUnitId': str(a['org_unit_id']) if a['org_unit_id'] else None}
    places: dict[str, dict] = {}
    branch_ids, unit_ids = set(), set()
    for r in rows:
        p = r.get('placement')
        saved = bool(p)
        if not p:
            p = fallback.get((str(r['end_ad']), str(r['employee_id'])), {})
        place = {'branchId': p.get('branchId'), 'orgUnitId': p.get('orgUnitId'), 'saved': saved,
                 'designation': p['designation'] if 'designation' in p else r.get('designation'),
                 'jobLevel': p['jobLevel'] if 'jobLevel' in p else r.get('job_level')}
        if place['branchId']:
            branch_ids.add(place['branchId'])
        if place['orgUnitId']:
            unit_ids.add(place['orgUnitId'])
        places[str(r['id'])] = place
    branches = dict(Branch.objects.for_company(company_id).filter(pk__in=list(branch_ids)).values_list('id', 'name_en'))
    units = dict(OrgUnit.objects.for_company(company_id).filter(pk__in=list(unit_ids)).values_list('id', 'name_en'))
    branches = {str(k): v for k, v in branches.items()}
    units = {str(k): v for k, v in units.items()}
    for place in places.values():
        place['branch'] = branches.get(place['branchId']) if place['branchId'] else None
        place['department'] = units.get(place['orgUnitId']) if place['orgUnitId'] else None
    return places


def slip_rows(slips) -> list[dict]:
    """The fields `slip_placements` needs, from a payslip queryset."""
    return list(slips.values('id', 'employee_id', placement=F('inputs_snapshot__placement'), end_ad=F('run__period__end_ad'),
                             designation=F('employee__designation'), job_level=F('employee__job_level')))


# ---------------------------------------------------------------- pickers

def report_periods(user: AuthUser) -> dict:
    """GET /payroll/reports/periods: the BS months and fiscal years that have locked payslips, newest first, with the
    locked runs of each month; `latest` is the newest locked month (the pickers' default)."""
    from .compliance import _require_hr
    _require_hr(user)
    company_id = company_id_of(user)
    with_slips = Exists(locked_payslips().filter(run_id=OuterRef('pk')))
    runs = (PayrollRun.objects.for_company(company_id).filter(with_slips, locked_at__isnull=False)
            .order_by('-period__bs_year', '-period__bs_month', 'locked_at')
            .values('id', 'run_type', 'status', 'locked_at', 'name', bs_year=F('period__bs_year'), bs_month=F('period__bs_month')))
    months: dict[tuple[int, int], dict] = {}
    years: set[int] = set()
    for r in runs:
        key = (r['bs_year'], r['bs_month'])
        m = months.setdefault(key, {'bsYear': key[0], 'bsMonth': key[1], 'label': month_label(*key), 'runs': []})
        m['runs'].append({'id': str(r['id']), 'type': r['run_type'], 'status': r['status'], 'name': r['name'],
                          'label': run_label(r, r['bs_year'], r['bs_month']),
                          'lockedAt': r['locked_at'].isoformat() if r['locked_at'] else None})
        years.add(key[0] if key[1] >= 4 else key[0] - 1)
    month_list = list(months.values())
    return {'months': month_list, 'latest': ({'bsYear': month_list[0]['bsYear'], 'bsMonth': month_list[0]['bsMonth']} if month_list else None),
            'fiscalYears': [{'start': y, 'label': f'FY {fiscal_year(y).label}'} for y in sorted(years, reverse=True)]}


def filter_options(user: AuthUser) -> dict:
    """GET /payroll/reports/filter-options: what the filter bar's selects offer (Rigo's Unit, Branch, Department,
    Level, Status and Bank)."""
    from .compliance import _require_hr
    _require_hr(user)
    company_id = company_id_of(user)
    emps = Employee.objects.for_company(company_id)

    def distinct(col):
        return sorted({v.strip() for v in emps.exclude(**{f'{col}__isnull': True}).values_list(col, flat=True) if v and v.strip()},
                      key=str.lower)
    return {
        'branches': [{'id': str(i), 'name': n} for i, n in Branch.objects.for_company(company_id).order_by('name_en').values_list('id', 'name_en')],
        'departments': [{'id': str(i), 'name': n} for i, n in OrgUnit.objects.for_company(company_id).order_by('name_en').values_list('id', 'name_en')],
        'categories': [{'id': str(i), 'name': n} for i, n in
                       WorkerCategory.objects.for_company(company_id).order_by('name_en').values_list('id', 'name_en')],
        'levels': distinct('job_level'), 'banks': distinct('bank_code'), 'units': distinct('business_unit'),
    }


class ScopeIn(serializers.Serializer):
    """The filter fields these reports accept: branch and department (scope_filter), and the other shared report
    filters (PR-11: people_on for a date, beyond_placement for payslips)."""
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    workerCategoryId = serializers.UUIDField(required=False)
    jobLevel = serializers.CharField(max_length=80, required=False)
    bank = serializers.CharField(max_length=80, required=False)
    businessUnit = serializers.CharField(max_length=80, required=False)
    population = serializers.ChoiceField(('all', 'active', 'retired'), default='all')
    employeeId = serializers.UUIDField(required=False)


def scope_filter(company_id: str, q: dict, *, ref: str = 'employee_id', on=None, period=None) -> Q:
    """Rows whose employee is in the chosen branch and department on `on` (or at any time in `period`); every row when
    nothing is chosen."""
    from empora.reports.service import placed_in
    picked = {k: str(q[k]) for k in ('branchId', 'orgUnitId') if q.get(k)}
    return placed_in(company_id, picked, ref=ref, on=on, period=period)


def people_on(company_id: str, qy: dict, on) -> Q:
    """The shared report filters (PR-11) for a report about people on a date (no payslip): their assignment that day.
    Rows reach their employee through `employee_id` / `employee__`."""
    q = Q()
    if qy.get('employeeId'):
        q &= Q(employee_id=qy['employeeId'])
    a = EmployeeAssignment.objects.filter(employee_id=OuterRef('employee_id'), valid__contains=on)
    placed = False
    if qy.get('branchId'):
        a, placed = a.filter(branch_id=qy['branchId']), True
    if qy.get('orgUnitId'):
        a, placed = a.filter(org_unit_id__in=subtree(company_id, qy['orgUnitId'])), True
    if qy.get('workerCategoryId'):
        a, placed = a.filter(worker_category_id=qy['workerCategoryId']), True
    if placed:
        q &= Q(Exists(a))
    if qy.get('jobLevel'):
        q &= Q(employee__job_level__iexact=qy['jobLevel'])
    if qy.get('bank'):
        q &= Q(employee__bank_code__iexact=qy['bank'])
    if qy.get('businessUnit'):
        q &= Q(employee__business_unit__iexact=qy['businessUnit'])
    return q & population_q(qy.get('population') or 'all', on)


def beyond_placement(company_id: str, slips, q: dict, to_ad):
    """Payslips narrowed by the shared report filters (PR-11) other than branch and department, for the reports that
    place people with scope_filter."""
    return scoped(company_id, slips, {k: v for k, v in q.items() if k not in ('branchId', 'orgUnitId')}, to_ad=to_ad)
