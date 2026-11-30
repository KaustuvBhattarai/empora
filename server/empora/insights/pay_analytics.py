"""
Pay Analytics in Insights (docs/rigo-parity/09-payroll-reports.md PR-20; Rigo's Pay Analytics, five tabs: Pay Component,
Branch, Department, Organization Variance and Department Variance).

The last six months with locked pay up to the end of the Insights range, from the payslips of the people the filters
select: for the organisation, and for each branch and department where the payslip was paid (the placement saved
with it), Rigo's components:
- Basic Salary: the BASIC lines; Gross Salary: payslip gross; Net Pay: payslip net;
- Taxes: the TDS and SST lines (SST + TDS), else the payslip's TDS;
- RF Deduction: the employee's retirement fund deductions (SSF, PF, CIT and heads marked as a retirement fund);
- Other Deduction: every other deduction (total deductions less taxes and RF).
Change is the latest month less the one before, and % divides it by the one before (x 100): a fall is negative,
unlike Rigo's. Only HR and payroll administrators see it.

Each chart's CSV (`export`) is built from the same figures in the same unit (thousands or lakhs, two decimals, halves
up) as the page's table (frontend/src/lib/payAnalytics.js).
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F, Q
from rest_framework import serializers

from engines.payroll.numeric import ENGINE_CONTEXT, D

from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError
from empora.core.numbers import round_half_up
from empora.core.validation import plain, validate
from empora.db.models import Payslip, PayslipLine, PayrollRun, SalaryComponent

# Organization Variance's order; Pay Component Analytics shows all but Basic, in CHART_COMPONENTS' order.
COMPONENTS = [('basic', 'Basic Salary'), ('gross', 'Gross Salary'), ('taxes', 'Taxes'), ('rf', 'RF Deduction'),
              ('other', 'Other Deduction'), ('net', 'Net Pay')]
LABEL = dict(COMPONENTS)
CHART_COMPONENTS = ('gross', 'net', 'other', 'rf', 'taxes')
METRICS = ('gross', 'net', 'taxes')
UNITS = {'thousands': ('Rs thousand', 1_000), 'lakhs': ('Rs lakh', 100_000)}
PAY_FINAL = (PayrollRun.Status.LOCKED, PayrollRun.Status.DISBURSED, PayrollRun.Status.FILED)
TAX_CODES = ('TDS', 'SST')
RF_CODES = ('SSF_EE', 'PF_EE', 'CIT')
MONTHS, SHORT = 6, 3


def _change(values: list[float]) -> tuple[float | None, float | None]:
    """(latest - previous, that / previous x 100), None without two months, and no % when the previous is zero."""
    if len(values) < 2:
        return None, None
    prev, last = values[-2], values[-1]
    change = round_half_up(last - prev, 2)
    return change, (round_half_up(change / prev * 100, 2) if prev else None)


def _series(acc: dict, n: int) -> dict:
    out = {}
    for k, _ in COMPONENTS:
        values = [float(round_half_up(float(acc.get((k, i), D(0))), 2)) for i in range(n)]
        change, pct = _change(values)
        out[k] = {'values': values, 'change': change, 'pct': pct}
    return out


def pay_analytics(f: dict, people) -> dict:
    """The analytics for the Insights filters `f` (company, range end, today) and the `people` they select."""
    from empora.payroll.report_scope import slip_placements
    from .services import months_between
    c = f['companyId']
    end = months_between(f.get('from'), f.get('to'), f['today'])[-1]['key']
    ey, em = (int(x) for x in end.split('-'))
    slips = Payslip.objects.for_company(c).filter(
        Q(run__period__bs_year__lt=ey) | Q(run__period__bs_year=ey, run__period__bs_month__lte=em),
        run__status__in=PAY_FINAL, employee__in=people)
    keys = list(slips.order_by('-run__period__bs_year', '-run__period__bs_month')
                .values_list('run__period__bs_year', 'run__period__bs_month').distinct()[:MONTHS])[::-1]
    months = [{'key': f'{y}-{m:02d}', 'label': bs_month_name(y, m), 'short': bs_month_name(y, m).split(' ')[0]} for y, m in keys]
    index = {k: i for i, k in enumerate(keys)}
    month_q = Q(pk__in=[])
    for y, m in keys:
        month_q |= Q(run__period__bs_year=y, run__period__bs_month=m)
    rows = list(slips.filter(month_q).values(
        'id', 'employee_id', 'gross', 'net', 'tds', 'total_deductions', y=F('run__period__bs_year'), m=F('run__period__bs_month'),
        placement=F('inputs_snapshot__placement'), end_ad=F('run__period__end_ad'), designation=F('employee__designation'),
        job_level=F('employee__job_level')))
    rf_codes = [*RF_CODES, *SalaryComponent.objects.for_company(c).filter(retirement_fund=True, type='deduction')
                .exclude(code__in=RF_CODES).values_list('code', flat=True)]
    lines: dict[str, dict[str, D]] = {}
    for ln in (PayslipLine.objects.for_company(c).filter(payslip_id__in=[r['id'] for r in rows],
                                                         component_code__in=['BASIC', *TAX_CODES, *rf_codes])
               .values('payslip_id', 'component_code', 'amount')):
        d = lines.setdefault(str(ln['payslip_id']), {})
        d[ln['component_code']] = d.get(ln['component_code'], D(0)) + D(ln['amount'])
    places = slip_placements(c, rows)
    org: dict = {}
    groups: dict[str, dict[str, dict]] = {'branch': {}, 'department': {}}
    names: dict[str, dict[str, str]] = {'branch': {}, 'department': {}}
    with localcontext(ENGINE_CONTEXT):
        for r in rows:
            i = index[(r['y'], r['m'])]
            ln = lines.get(str(r['id']), {})
            taxed = [ln[k] for k in TAX_CODES if k in ln]
            taxes = sum(taxed, D(0)) if taxed else D(r['tds'])
            rf = sum((ln.get(k, D(0)) for k in rf_codes), D(0))
            figures = {'basic': ln.get('BASIC', D(0)), 'gross': D(r['gross']), 'net': D(r['net']), 'taxes': taxes, 'rf': rf,
                       'other': max(D(0), D(r['total_deductions']) - taxes - rf)}
            p = places[str(r['id'])]
            targets = [org]
            for scope, gid, label in (('branch', p['branchId'], p['branch']), ('department', p['orgUnitId'], p['department'])):
                key = gid or 'none'
                names[scope][key] = label or ('No branch' if scope == 'branch' else 'No department')
                targets.append(groups[scope].setdefault(key, {}))
            for acc in targets:
                for k, v in figures.items():
                    acc[(k, i)] = acc.get((k, i), D(0)) + v
    n = len(keys)

    def group_rows(scope: str) -> list[dict]:
        out = [{'id': None if gid == 'none' else gid, 'label': names[scope][gid], 'components': _series(acc, n)}
               for gid, acc in groups[scope].items()]
        return sorted(out, key=lambda g: (-(g['components']['gross']['values'][-1] if n else 0), g['label']))

    return {'months': months, 'components': [{'key': k, 'label': v} for k, v in COMPONENTS],
            'organization': {'id': None, 'label': 'Organisation', 'components': _series(org, n)},
            'branches': group_rows('branch'), 'departments': group_rows('department')}


# ---------------------------------------------------------------- the CSV of each chart

def in_unit(v: float | None, unit: str) -> float | int | None:
    """Rupees in thousands or lakhs, two decimals with halves up (the page's `inUnit`)."""
    return None if v is None else round_half_up(v / UNITS[unit][1], 2)


class PayAnalyticsQueryIn(serializers.Serializer):
    scope = serializers.RegexField(r'^(organization|(branch|department):([0-9a-f-]{36}|none))$', required=False)
    metric = serializers.ChoiceField(METRICS, required=False, default='gross')
    unit = serializers.ChoiceField(list(UNITS), required=False, default='thousands')


def _scoped(pa: dict, scope: str | None) -> dict:
    if not scope or scope == 'organization':
        return pa['organization']
    kind, _, gid = scope.partition(':')
    group = next((g for g in pa['branches' if kind == 'branch' else 'departments'] if (g['id'] or 'none') == gid), None)
    if group is None:
        raise BadRequestError(f'no pay in these months for that {kind}')
    return group


def _month_columns(months: list[dict], unit: str) -> list[dict]:
    return [{'key': f'm{i}', 'header': f"{m['label']} ({UNITS[unit][0]})"} for i, m in enumerate(months)]


def _values(series: dict, k: int, unit: str) -> dict:
    return {f'm{i}': in_unit(v, unit) for i, v in enumerate(series['values'][-k:])}


def _with_change(series: dict, unit: str) -> dict:
    return {'change': in_unit(series['change'], unit), 'pct': series['pct']}


CHANGE = [{'key': 'change', 'header': 'Change'}, {'key': 'pct', 'header': 'Change %'}]


def export(name: str, pa: dict, query: dict) -> tuple[str, list[dict], list[dict]]:
    """(filename, columns, rows) of one Pay Analytics chart for ?scope=&metric=&unit=, in the chart's unit."""
    p = plain(validate(PayAnalyticsQueryIn, {k: v for k, v in query.items() if k in ('scope', 'metric', 'unit') and v}))
    unit, metric = p['unit'], p['metric']
    short, full = pa['months'][-SHORT:], pa['months']
    if name == 'payComponents':
        group = _scoped(pa, p.get('scope'))
        rows = [{'label': LABEL[k], **_values(group['components'][k], SHORT, unit)} for k in CHART_COMPONENTS]
        return (f"pay-components-{unit}", [{'key': 'label', 'header': 'Component'}, *_month_columns(short, unit)], rows)
    if name in ('payBranches', 'payDepartments'):
        groups, head = (pa['branches'], 'Branch') if name == 'payBranches' else (pa['departments'], 'Department')
        rows = [{'label': g['label'], **_values(g['components'][metric], SHORT, unit)} for g in groups]
        return (f"pay-{head.lower()}-{metric}-{unit}", [{'key': 'label', 'header': head}, *_month_columns(short, unit)], rows)
    if name == 'payVariance':
        comps = pa['organization']['components']
        rows = [{'label': LABEL[k], **_values(comps[k], MONTHS, unit), **_with_change(comps[k], unit)} for k, _ in COMPONENTS]
        return (f"pay-variance-{unit}", [{'key': 'label', 'header': 'Component'}, *_month_columns(full, unit), *CHANGE], rows)
    rows = [{'label': g['label'], **_values(g['components'][metric], MONTHS, unit), **_with_change(g['components'][metric], unit)}
            for g in pa['departments']]
    return (f"pay-department-variance-{metric}-{unit}",
            [{'key': 'label', 'header': 'Department'}, *_month_columns(full, unit), *CHANGE], rows)


DATASETS = ('payComponents', 'payBranches', 'payDepartments', 'payVariance', 'payDepartmentVariance')

__all__ = ['COMPONENTS', 'DATASETS', 'export', 'in_unit', 'pay_analytics']
