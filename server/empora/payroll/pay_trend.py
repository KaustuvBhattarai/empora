"""
Rigo's Pay Variance and Pay Trend Analysis over a range of pay months (docs/rigo-parity/09-payroll-reports.md PR-17).

Pay Variance ("Employee Pay Variance"): Scope Employee (Rigo's default), Organization, Branch, Department or Level, the
last three on the placement saved with each payslip (PR-12). One row per locked run in the range, add-on runs included,
with every pay head (incomes, Gross Income, deductions, Total Deduction, Net Salary); then Total, Amount Change (last
row - first row) and % Change (the change / the first row x 100). For one employee, Empora's reasons stay: each run
says what changed against the person's previous regular run (salary revision, unpaid days, overtime, one-time pay,
tax, leaving).

Pay Trend Analysis: up to three components (a pay head, Gross Income, Total Deduction or Net Salary) month by month for
the organisation or one branch, department or level, with Total, Amount Change and % Change and a line chart.
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F
from django.db.models.fields.json import KT

from engines.payroll.numeric import ENGINE_CONTEXT, D, js_str, to_fixed

from empora.core.audit import audit
from empora.core.validation import plain, validate
from empora.db.models import Payslip

from .pay_lines import (GROSS, NET, TOTAL_DED, _require, change_rows, columns_for, figures, head_col, head_list, load, slips_in, span,
                        with_csv)
from .report_scope import rigo_month
from .salary_sheet import RUN_TYPE

SPECIAL = {'GROSS': GROSS, 'TOTAL_DEDUCTION': TOTAL_DED, 'NET': NET}


def _label(run_type: str, bs_year: int, bs_month: int) -> str:
    """A run's row: the month for the regular run ('Bhadra - 2083'), the run named for any other ('Bonus (Bhadra - 2083)')."""
    month = rigo_month(bs_year, bs_month)
    return month if run_type == 'regular' else f"{RUN_TYPE.get(run_type, run_type)} ({month})"


def reasons(cur: dict, prev: dict | None) -> list[str]:
    """Why a person's pay changed against their previous regular payslip (Empora's reasons)."""
    flags = cur['flags'] if isinstance(cur.get('flags'), list) else []
    if not prev:
        return ['New in payroll']
    out: list[str] = []
    if cur['basic'] != prev['basic'] or 'SalaryRevised' in flags:
        out.append('Salary revision')
    if D(cur['lop_days']) != D(prev['lop_days']):
        out.append(f"Unpaid days {js_str(D(prev['lop_days']))} → {js_str(D(cur['lop_days']))}")
    if D(cur['ot_hours']) != D(prev['ot_hours']):
        out.append(f"Overtime {js_str(D(prev['ot_hours']))} h → {js_str(D(cur['ot_hours']))} h")
    if cur['inputs'] > 0 or prev['inputs'] > 0:
        out.append('One-time pay or deductions')
    if D(cur['tds']) != D(prev['tds']):
        out.append('Tax changed')
    if 'LastMonth' in flags:
        out.append('Leaving this month')
    return out


def _change_footer(rows: list[dict], keys: list[str], lead: str) -> list[dict]:
    """Total, Amount Change (last - first) and % Change (change / first x 100) under the rows."""
    if not rows:
        return []
    total = {'_kind': 'total', lead: 'Total'}
    for k in keys:
        total[k] = to_fixed(sum((D(r.get(k) or 0) for r in rows), D(0)), 2) if k != 'count' else sum(int(r.get(k) or 0) for r in rows)
    ch, pct = change_rows(rows[0], rows[-1], keys, 'Amount Change')
    ch[lead], pct[lead] = ch.pop('label'), pct.pop('label')
    return [total, ch, pct]


def variance_range(user, query: dict) -> dict:
    """GET /payroll/reports/pay-variance?from=&to=&scope=&...: Rigo's Pay Variance over a range."""
    from .serializers import VarianceRangeQueryIn
    company_id = _require(user)
    qy = plain(validate(VarianceRangeQueryIn, query))
    sp = span(qy)
    qs = slips_in(company_id, qy, sp)
    slips, heads = load(company_id, qs)
    money = columns_for(heads, 'everything')
    keys = [c['key'] for c in money]
    one = qy['scope'] == 'employee'
    runs: dict[str, list[dict]] = {}
    for s in slips:
        runs.setdefault(str(s['run_id']), []).append(s)
    ordered = sorted(runs.values(), key=lambda g: (g[0]['bs_year'], g[0]['bs_month'], g[0]['run_type'] != 'regular', g[0]['locked_at']))
    detail = {}
    if one:
        detail = {str(d['id']): d for d in Payslip.objects.for_company(company_id).filter(pk__in=[s['id'] for s in slips]).values(
            'id', 'tds', 'lop_days', 'ot_hours', 'flags', basic=KT('inputs_snapshot__input__baseAmounts__BASIC'),
            one_offs=F('inputs_snapshot__input__inputs'))}
        for d in detail.values():
            d['inputs'] = len(d.pop('one_offs') or [])
    rows = []
    prev_regular = None
    with localcontext(ENGINE_CONTEXT):
        for group in ordered:
            g = group[0]
            row = {'runId': str(g['run_id']), 'period': _label(g['run_type'], g['bs_year'], g['bs_month']), **figures(group, money)}
            row.pop('count')
            if one:
                d = detail[str(g['id'])]
                if g['run_type'] == 'regular':
                    row['why'] = '; '.join(reasons(d, prev_regular)) or 'No change'
                    prev_regular = d
                else:
                    row['why'] = f"{RUN_TYPE.get(g['run_type'], g['run_type'])} run"
            rows.append(row)
        footer = _change_footer(rows, keys, 'period')
    columns = [{'key': 'period', 'header': 'Period'}, *money, *([{'key': 'why', 'header': 'Why'}] if one else [])]
    if qy['format'] == 'csv':
        audit('export', 'payroll_pay_variance', actor_id=user.id,
              after={'from': qy['from'], 'to': qy['to'], 'scope': qy['scope'], 'rows': len(rows)})
    name = None
    if one and slips:
        name = f"{slips[0]['name']} - EID {slips[0]['emp_code']}"
    return with_csv(qy, {'filename': f"pay-variance-{qy['from']}-to-{qy['to']}", 'title': 'Employee Pay Variance' if one else 'Pay Variance',
                         'subtitle': sp['label'], 'heading': name, 'columns': columns, 'rows': rows, 'footer': footer})


def pay_trend(user, query: dict) -> dict:
    """GET /payroll/reports/pay-trend?from=&to=&scope=&components=: Rigo's Pay Trend Analysis."""
    from .serializers import PayTrendQueryIn
    company_id = _require(user)
    qy = plain(validate(PayTrendQueryIn, query))
    sp = span(qy)
    slips, heads = load(company_id, slips_in(company_id, qy, sp))
    by_code = {h['code']: h for h in heads.values()}
    cols = []
    for code in qy['components']:
        if code in SPECIAL:
            cols.append(SPECIAL[code])
        elif code in by_code:
            cols.append(head_col(by_code[code]))
        else:
            cols.append({'key': f'h:{code}', 'header': code, 'money': True, 'code': code})
    keys = [c['key'] for c in cols]
    rows = []
    with localcontext(ENGINE_CONTEXT):
        for ym in sp['months']:
            mine = [s for s in slips if (s['bs_year'], s['bs_month']) == ym]
            if not mine:
                continue
            row = {'period': rigo_month(*ym), **figures(mine, cols)}
            row.pop('count')
            rows.append(row)
        footer = _change_footer(rows, keys, 'period')
    inc, ded = head_list(heads)
    options = [{'code': 'GROSS', 'name': 'Gross Income'}, {'code': 'TOTAL_DEDUCTION', 'name': 'Total Deduction'},
               {'code': 'NET', 'name': 'Net Salary'},
               *[{'code': h['code'], 'name': f"{h['name']} ({'Income' if h['type'] == 'earning' else 'Deduction'})"} for h in [*inc, *ded]]]
    if qy['format'] == 'csv':
        audit('export', 'payroll_pay_trend', actor_id=user.id,
              after={'from': qy['from'], 'to': qy['to'], 'scope': qy['scope'], 'components': qy['components']})
    return with_csv(qy, {'filename': f"pay-trend-{qy['from']}-to-{qy['to']}", 'title': 'Pay Trend Analysis', 'subtitle': sp['label'],
                         'columns': [{'key': 'period', 'header': 'Period'}, *cols], 'rows': rows, 'footer': footer,
                         'components': options})


__all__ = ['pay_trend', 'reasons', 'variance_range']
