"""
Rigo's Annual Tax Summary and Retirement Fund Statement (docs/rigo-parity/09-payroll-reports.md PR-15), as HKU sees them.

Annual Tax Summary ("Consolidated Tax Summary (TDS)" / "(SST)"): one row per employee paid in the range, one column per
pay month with the tax withheld, then Total Tax and a Grand Total. With Add on tax "Show separately" (Rigo's default) an
add-on run (bonus, off-cycle, supplementary) is its own column after the month it ran in ("Shrawan - 83"); with "Combine
in months" it is added into its month ("Shrawan-2083"). The tax of each payslip is split into SST and income tax as the
e-TDS deposit sheets split it (deposits.slip_tax_parts), so each month's column totals equal those sheets.

Retirement Fund Statement: one employee over a range, Year | Month | one column per retirement fund deduction the
employee has (SSF Deduction, Deduction PF, CIT, as Rigo shows them) | Total. Total is the sum of the fund columns (Rigo
showed "-" there).
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F

from engines.bs_calendar import BS_MONTH_NAMES_EN
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.errors import NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import Employee, PayslipLine

from .annual_report import ADD_ON_RUNS
from .deposits import _lines, slip_tax_parts
from .pay_lines import RF_CODES, _require, slips_in, span, with_csv
from .salary_sheet import RUN_TYPE


def _short(bs_year: int, bs_month: int) -> str:
    """Rigo's column for a month shown separately: 'Shrawan - 83'."""
    return f'{BS_MONTH_NAMES_EN[bs_month - 1]} - {str(bs_year)[-2:]}'


def _combined(bs_year: int, bs_month: int) -> str:
    """Rigo's column for a month with its add-on tax: 'Shrawan-2083'."""
    return f'{BS_MONTH_NAMES_EN[bs_month - 1]}-{bs_year}'


def tax_summary(user, query: dict) -> dict:
    """GET /payroll/reports/tax-summary?from=&to=&tax=tds|sst&addOn=separate|combined, with the report filters."""
    from .serializers import TaxSummaryQueryIn
    company_id = _require(user)
    qy = plain(validate(TaxSummaryQueryIn, query))
    sp = span(qy)
    slips = list(slips_in(company_id, qy, sp).order_by('employee__emp_code', 'run__period__start_ad', 'run__locked_at').values(
        'id', 'employee_id', 'run_id', 'tds', run_type=F('run__run_type'), bs_year=F('run__period__bs_year'),
        bs_month=F('run__period__bs_month'), emp_code=F('employee__emp_code'), name=F('employee__name_en'),
        tax=F('inputs_snapshot__result__tax')))
    lines = _lines([s['id'] for s in slips], ('TDS', 'SST'))
    separate = qy['addOn'] == 'separate'
    cols: dict[str, dict] = {}
    order: dict[str, tuple] = {}
    rows: dict[str, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for s in slips:
            sst, income = slip_tax_parts(s, lines.get(str(s['id']), {}))
            amount = income if qy['tax'] == 'tds' else sst
            ym = (s['bs_year'], s['bs_month'])
            add_on = separate and s['run_type'] in ADD_ON_RUNS
            if add_on:
                key = f"r:{s['run_id']}"
                header = f"{RUN_TYPE.get(s['run_type'], s['run_type'])} ({_short(*ym)})"
                order.setdefault(key, (ym, 1, str(s['run_id'])))
            else:
                key = f'm:{ym[0]}-{ym[1]:02d}'
                header = _short(*ym) if separate else _combined(*ym)
                order.setdefault(key, (ym, 0, ''))
            cols.setdefault(key, {'key': key, 'header': header, 'money': True})
            eid = str(s['employee_id'])
            r = rows.setdefault(eid, {'employeeId': eid, 'name': s['name'], 'empCode': s['emp_code'], '_t': {}})
            r['_t'][key] = r['_t'].get(key, D(0)) + amount
        money = [cols[k] for k in sorted(cols, key=lambda k: order[k])]
        out = []
        for r in rows.values():
            t = r.pop('_t')
            for c in money:
                r[c['key']] = to_fixed(t.get(c['key'], D(0)), 2)
            r['total'] = to_fixed(sum((t.values()), D(0)), 2)
            out.append(r)
        grand = {'_kind': 'total', 'name': 'Grand Total'}
        for k in [*(c['key'] for c in money), 'total']:
            grand[k] = to_fixed(sum((D(r[k]) for r in out), D(0)), 2)
    columns = [{'key': 'name', 'header': 'Employee Name'}, {'key': 'empCode', 'header': 'EID'}, *money,
               {'key': 'total', 'header': 'Total Tax', 'money': True}]
    tab = qy['tax'].upper()
    if qy['format'] == 'csv':
        audit('export', 'payroll_tax_summary', actor_id=user.id,
              after={'from': qy['from'], 'to': qy['to'], 'tax': qy['tax'], 'addOn': qy['addOn'], 'rows': len(out)})
    return with_csv(qy, {'filename': f"tax-summary-{qy['tax']}-{qy['from']}-to-{qy['to']}", 'title': f'Consolidated Tax Summary ({tab})',
                         'subtitle': sp['label'], 'columns': columns, 'rows': out, 'footer': [grand] if out else []})


def retirement_statement(user, query: dict) -> dict:
    """GET /payroll/reports/retirement-statement?employeeId=&from=&to=&funds=: one employee's retirement fund deductions
    month by month."""
    from .serializers import RetirementStatementQueryIn
    company_id = _require(user)
    qy = plain(validate(RetirementStatementQueryIn, query))
    emp = Employee.objects.for_company(company_id).filter(pk=qy['employeeId']).values('name_en', 'emp_code').first()
    if not emp:
        raise NotFoundError('employee not found')
    sp = span(qy)
    slips = slips_in(company_id, qy, sp)
    found = list(PayslipLine.objects.for_company(company_id).filter(payslip__in=slips.values('id'), component_code__in=RF_CODES, type='deduction')
                 .values('component_code', 'name_en', 'sort_order', 'amount', bs_year=F('payslip__run__period__bs_year'),
                         bs_month=F('payslip__run__period__bs_month')))
    heads: dict[str, dict] = {}
    for ln in found:
        h = heads.get(ln['component_code'])
        if not h or ln['sort_order'] < h['order']:
            heads[ln['component_code']] = {'code': ln['component_code'], 'name': ln['name_en'], 'order': ln['sort_order']}
    available = sorted(heads.values(), key=lambda h: (h['order'], h['code']))
    wanted = set(qy.get('funds') or [h['code'] for h in available])
    shown = [h for h in available if h['code'] in wanted]
    months = sorted({(s['run__period__bs_year'], s['run__period__bs_month'])
                     for s in slips.values('run__period__bs_year', 'run__period__bs_month')})
    rows = []
    with localcontext(ENGINE_CONTEXT):
        sums: dict[tuple, dict[str, D]] = {}
        for ln in found:
            m = sums.setdefault((ln['bs_year'], ln['bs_month']), {})
            m[ln['component_code']] = m.get(ln['component_code'], D(0)) + D(ln['amount'])
        for ym in months:
            m = sums.get(ym, {})
            row = {'year': ym[0], 'month': BS_MONTH_NAMES_EN[ym[1] - 1]}
            total = D(0)
            for h in shown:
                v = m.get(h['code'], D(0))
                row[f"h:{h['code']}"] = to_fixed(v, 2)
                total = total + v
            row['total'] = to_fixed(total, 2)
            rows.append(row)
        grand = {'_kind': 'total', 'year': 'Grand Total', 'month': ''}
        for k in [*(f"h:{h['code']}" for h in shown), 'total']:
            grand[k] = to_fixed(sum((D(r[k]) for r in rows), D(0)), 2)
    columns = [{'key': 'year', 'header': 'Year'}, {'key': 'month', 'header': 'Month'},
               *[{'key': f"h:{h['code']}", 'header': h['name'], 'money': True} for h in shown],
               {'key': 'total', 'header': 'Total', 'money': True}]
    if qy['format'] == 'csv':
        audit('export', 'payroll_retirement_statement', actor_id=user.id, row_id=str(qy['employeeId']),
              after={'from': qy['from'], 'to': qy['to'], 'funds': [h['code'] for h in shown]})
    return with_csv(qy, {'filename': f"retirement-fund-statement-{emp['emp_code']}-{qy['from']}-to-{qy['to']}",
                         'title': 'Retirement Fund Statement', 'subtitle': sp['label'],
                         'heading': f"{emp['name_en']} - EID {emp['emp_code']}", 'columns': columns, 'rows': rows,
                         'footer': [grand] if rows else [],
                         'funds': [{'code': h['code'], 'name': h['name']} for h in available]})


__all__ = ['retirement_statement', 'tax_summary']
