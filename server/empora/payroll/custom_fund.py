"""
Custom retirement funds (docs/rigo-parity/09-payroll-reports.md PR-22): pay heads marked as a retirement fund other
than SSF, PF and CIT (salary_component.retirement_fund).

- Rigo's Custom Retirement Fund: one fund over a range of pay months. Columns: Employee Name | EID | Status (the worker
  category saved with the latest payslip) | one column per month ("Bhadra - 2083") | Total, and a Grand Total row.
  Filters as at Rigo: the fund (required), Starting and Ending period, Employee, Status.
- The Other Fund sheet of Retirement Fund Deposit (`other_fund_rows`): every marked head of one month, one row per
  employee and fund. Its total for a fund equals that month's column of the custom fund report.
Amounts are the heads' payslip lines in locked runs (every run type).
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F

from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError
from empora.core.validation import plain, validate
from empora.db.models import PayslipLine, SalaryComponent, WorkerCategory

from .pay_lines import _require, slips_in, span, with_csv
from .report_scope import rigo_month


def fund_heads(company_id: str) -> list[dict]:
    """The heads marked as a retirement fund: [{'code', 'name'}] in payslip order."""
    return [{'code': c['code'], 'name': c['name_en']} for c in SalaryComponent.objects.for_company(company_id)
            .filter(retirement_fund=True).order_by('sort_order', 'code').values('code', 'name_en')]


def _fund_lines(company_id: str, slip_ids: list, codes: list[str]) -> list[dict]:
    return list(PayslipLine.objects.for_company(company_id).filter(payslip_id__in=slip_ids, component_code__in=codes)
                .values('payslip_id', 'component_code', 'amount'))


def custom_fund(user, query: dict) -> dict:
    """GET /payroll/reports/custom-fund?code=&from=&to=: one fund's contributions month by month. Without a code, only
    the funds to choose from."""
    from .serializers import CustomFundQueryIn
    company_id = _require(user)
    qy = plain(validate(CustomFundQueryIn, query))
    funds = fund_heads(company_id)
    if not qy.get('code'):
        return with_csv(qy, {'title': 'Custom Retirement Fund', 'funds': funds, 'columns': [], 'rows': [], 'footer': []})
    fund = next((f for f in funds if f['code'] == qy['code']), None)
    if not fund:
        raise BadRequestError('choose a pay head marked as a retirement fund (Payroll setup > Components)')
    sp = span(qy)
    slips = list(slips_in(company_id, qy, sp).order_by('run__period__start_ad', 'run__locked_at').values(
        'id', 'employee_id', bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'), name=F('employee__name_en'),
        emp_code=F('employee__emp_code'), category=F('inputs_snapshot__placement__workerCategoryId')))
    by_slip = {str(s['id']): s for s in slips}
    cats = {str(k): v for k, v in WorkerCategory.objects.for_company(company_id).values_list('id', 'name_en')}
    keys = [f'm:{y}-{m:02d}' for y, m in sp['months']]
    people: dict[str, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for ln in _fund_lines(company_id, list(by_slip), [fund['code']]):
            s = by_slip[str(ln['payslip_id'])]
            p = people.setdefault(str(s['employee_id']), {'employeeId': str(s['employee_id']), 'name': s['name'], 'empCode': s['emp_code'],
                                                         'status': '', **{k: D(0) for k in keys}})
            k = f"m:{s['bs_year']}-{s['bs_month']:02d}"
            p[k] = p[k] + D(ln['amount'])
            if s['category']:
                p['status'] = cats.get(str(s['category']), p['status'])
        rows = sorted((p for p in people.values() if any(p[k] for k in keys)),
                      key=lambda r: (collate_key(r['empCode'] or ''), collate_key(r['name'] or '')))
        grand = {k: sum((r[k] for r in rows), D(0)) for k in keys}
        for r in rows:
            r['total'] = to_fixed(sum((r[k] for k in keys), D(0)), 2)
            for k in keys:
                r[k] = to_fixed(r[k], 2)
        footer = ([{'_kind': 'total', 'name': 'Grand Total', **{k: to_fixed(v, 2) for k, v in grand.items()},
                    'total': to_fixed(sum(grand.values(), D(0)), 2)}] if rows else [])
    columns = [{'key': 'name', 'header': 'Employee Name'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'status', 'header': 'Status'},
               *[{'key': f'm:{y}-{m:02d}', 'header': rigo_month(y, m), 'money': True} for y, m in sp['months']],
               {'key': 'total', 'header': 'Total', 'money': True}]
    if qy['format'] == 'csv':
        audit('export', 'payroll_custom_fund', actor_id=user.id, after={'code': fund['code'], 'from': qy['from'], 'to': qy['to'],
                                                                       'rows': len(rows)})
    return with_csv(qy, {'filename': f"custom-retirement-fund-{fund['code'].lower()}-{qy['from']}-to-{qy['to']}",
                         'title': 'Custom Retirement Fund', 'subtitle': f"{fund['name']}, {sp['label']}", 'funds': funds,
                         'columns': columns, 'rows': rows, 'footer': footer})


def other_fund_rows(company_id: str, slips: list[dict]) -> tuple[list[dict], D]:
    """The Other Fund sheet of a month: (rows, grand total) for the marked heads of the given payslips (dicts with 'id',
    'employee_id', 'emp_code', 'name_en'), one row per employee and fund."""
    heads = {f['code']: f['name'] for f in fund_heads(company_id)}
    by_slip = {str(s['id']): s for s in slips}
    found: dict[tuple, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for ln in _fund_lines(company_id, list(by_slip), list(heads)):
            s = by_slip[str(ln['payslip_id'])]
            k = (str(s['employee_id']), ln['component_code'])
            cur = found.setdefault(k, {'employeeId': k[0], 'name': s['name_en'], 'empCode': s['emp_code'], 'code': k[1],
                                       'fund': heads[k[1]], 'amount': D(0)})
            cur['amount'] = cur['amount'] + D(ln['amount'])
        rows = sorted((r for r in found.values() if r['amount']),
                      key=lambda r: (collate_key(r['empCode'] or ''), collate_key(r['fund'])))
        total = sum((r['amount'] for r in rows), D(0))
    for n, r in enumerate(rows, 1):
        r['sn'] = n
        r['amount'] = to_fixed(r['amount'], 2)
    return rows, total


__all__ = ['custom_fund', 'fund_heads', 'other_fund_rows']
