"""
The monthly deposit sheets in the layouts Rigo gives HKU (docs/rigo-parity/09-payroll-reports.md PR-1, PR-3; Rigo's
Tax Deposit Report and Retirement Fund Deposit), from every locked run of a BS month (or one run), with the shared
report filters (report_scope).

Tax Deposit Report, two sheets in the IRD e-TDS layout: PAN, Name, T Date (the period's last BS day, YYYY.MM.DD), Date
Type (BS), Payment Amount (the month's taxable pay), TDS Amount and TDS Type (20 on the TDS sheet, 33 on the SST sheet,
from the statutory rule tax.etds_codes). As at Rigo: the TDS sheet lists people with income tax above zero; the SST
sheet lists everyone paid in the month, an SSF contributor (SST waived) with an SST amount of zero.

The SST and income-tax parts of each payslip come from its stored lines (`slip_tax_parts`): a payslip with an SST
line (the exact split, PR-2) is read as it is; an older payslip with a single TDS line falls back to the share of
the 1% band in that payslip's own tax working (compliance.sst_share), as before.

Retirement Fund Deposit, one tab per fund: Social Security Fund (SSFID, Employee Name, Basic Salary, Remarks, Amount,
Addition Contribution Fund (GAP 28.33-33%), Transfer from different Pension Fund), Citizen Investment Trust (SN,
Designation, Employee Name, CIT Number, Gross Salary, CIT Contribution, Code), Provident Fund (Empora's columns until a
PF member exists) and Other Fund (no other funds are kept yet; PR-22). Amounts come from the SSF, PF, gratuity and CIT
lines, so where employer SSF sits (inside gross or not, PS-12) changes nothing here.

People missing the number a sheet needs (PAN, SSF number, CIT number, PF number) are named in `warnings`; Rigo lists
them with the number blank and so does Empora. PAN shows only its last four digits on screen; every number is in full
in the file, and every download is audited.
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F

from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed
from engines.payroll.tax import sst_part

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.validation import plain, validate
from empora.db.models import PayslipLine

from .compliance import _decrypt_pan, _require_hr
from .queries import locked_payslips
from .report_scope import scoped, slip_placements, window
from .rules import approved_value
from .serializers import FundDepositQueryIn, TaxDepositQueryIn

ETDS_KEY = 'tax.etds_codes'
# Rigo's TDS Type codes for salary (the e-TDS upload): what applies until a platform administrator approves the rule.
ETDS_DEFAULT = {'tds': '20', 'sst': '33'}

ETDS_COLUMNS = [
    {'key': 'pan', 'header': 'PAN'}, {'key': 'name', 'header': 'Name'}, {'key': 'tDate', 'header': 'T Date'},
    {'key': 'dateType', 'header': 'Date Type'}, {'key': 'paymentAmount', 'header': 'Payment Amount'},
    {'key': 'tdsAmount', 'header': 'TDS Amount'}, {'key': 'tdsType', 'header': 'TDS Type'},
]
SSF_COLUMNS = [
    {'key': 'ssfId', 'header': 'SSFID'}, {'key': 'name', 'header': 'Employee Name'}, {'key': 'basic', 'header': 'Basic Salary'},
    {'key': 'remarks', 'header': 'Remarks'}, {'key': 'amount', 'header': 'Amount'},
    {'key': 'additional', 'header': 'Addition Contribution Fund (GAP 28.33-33%)'},
    {'key': 'transfer', 'header': 'Transfer from different Pension Fund'},
]
CIT_COLUMNS = [
    {'key': 'sn', 'header': 'SN'}, {'key': 'designation', 'header': 'Designation'}, {'key': 'name', 'header': 'Employee Name'},
    {'key': 'citId', 'header': 'CIT Number'}, {'key': 'gross', 'header': 'Gross Salary'}, {'key': 'cit', 'header': 'CIT Contribution'},
    {'key': 'empCode', 'header': 'Code'},
]
PF_COLUMNS = [
    {'key': 'sn', 'header': 'SN'}, {'key': 'pfId', 'header': 'PF Number'}, {'key': 'name', 'header': 'Employee Name'},
    {'key': 'empCode', 'header': 'Code'}, {'key': 'basic', 'header': 'Basic Salary'}, {'key': 'employee', 'header': 'Employee Contribution'},
    {'key': 'employer', 'header': 'Employer Contribution'}, {'key': 'gratuity', 'header': 'Gratuity'}, {'key': 'amount', 'header': 'Total'},
]
OTHER_COLUMNS = [
    {'key': 'sn', 'header': 'SN'}, {'key': 'name', 'header': 'Employee Name'}, {'key': 'empCode', 'header': 'Code'},
    {'key': 'fund', 'header': 'Fund'}, {'key': 'amount', 'header': 'Amount'},
]
FUND_LINES = ('BASIC', 'SSF_EE', 'SSF_ER', 'PF_EE', 'PF_ER', 'GRATUITY', 'CIT')


def etds_codes(as_of_ad) -> tuple[dict, str]:
    """({'tds', 'sst'}, 'rule'|'default'): the e-TDS type codes of the approved rule version in force on the date."""
    v = approved_value(ETDS_KEY, as_of_ad)
    if isinstance(v, dict) and v.get('tds') and v.get('sst'):
        return {'tds': str(v['tds']), 'sst': str(v['sst'])}, 'rule'
    return dict(ETDS_DEFAULT), 'default'


def t_date(bs_year: int, bs_month: int, days: int) -> str:
    """The e-TDS T Date: the period's last BS day as YYYY.MM.DD (Ashwin 2083 -> 2083.06.31)."""
    return f'{bs_year:04d}.{bs_month:02d}.{days:02d}'


def slip_tax_parts(slip: dict, lines: dict[str, D]) -> tuple[D, D]:
    """(SST, income tax) withheld by one payslip. `lines` is the payslip's {component code: amount} for TDS and SST;
    `slip` has 'tds' (the payslip's total) and 'tax' (its stored tax working)."""
    tax = slip.get('tax') or {}
    if 'SST' in lines:
        return lines['SST'], lines.get('TDS', D(0))
    total = lines['TDS'] if 'TDS' in lines else D(slip['tds'])
    # One TDS line: the SST it withheld as the payslip recorded it, else the 1% band's share (engines.payroll.tax.sst_part).
    sst = sst_part(total, tax)
    return sst, total - sst


def _month(company_id: str, qy: dict):
    w = window(qy)
    slips = locked_payslips().filter(run__company_id=company_id, run__period__bs_year=qy['bsYear'], run__period__bs_month=qy['bsMonth'])
    if qy.get('runId'):
        slips = slips.filter(run_id=qy['runId'])
    return scoped(company_id, slips, qy, to_ad=w['toAd']), w


def _lines(slip_ids, codes) -> dict[str, dict[str, D]]:
    out: dict[str, dict[str, D]] = {}
    # Tenancy: the ids of payslips the caller read for its company.
    for ln in PayslipLine.objects.filter(payslip_id__in=list(slip_ids), component_code__in=codes).values('payslip_id', 'component_code', 'amount'):
        d = out.setdefault(str(ln['payslip_id']), {})
        d[ln['component_code']] = d.get(ln['component_code'], D(0)) + D(ln['amount'])
    return out


def _warn(rows: list[dict], what: str) -> list[dict]:
    return [{'employeeId': r['employeeId'], 'empCode': r['empCode'], 'name': r['name'], 'missing': what} for r in rows]


def tax_deposit(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/tax-deposit?bsYear=&bsMonth=&sheet=tds|sst: one e-TDS sheet for the month."""
    _require_hr(user)
    qy = plain(validate(TaxDepositQueryIn, query))
    company_id = company_id_of(user)
    slips, w = _month(company_id, qy)
    rows = list(slips.order_by('employee__emp_code', 'run__locked_at').values(
        'id', 'employee_id', 'taxable', 'tds', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
        pan_enc=F('employee__pan_enc'), tax=F('inputs_snapshot__result__tax')))
    lines = _lines([r['id'] for r in rows], ('TDS', 'SST'))
    codes, source = etds_codes(w['toAd'])
    sheet = qy['sheet']
    csv = qy['format'] == 'csv'
    by: dict[str, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for r in rows:
            eid = str(r['employee_id'])
            cur = by.get(eid) or {'employeeId': eid, 'empCode': r['emp_code'], 'name': r['name_en'], 'pan': _decrypt_pan(r['pan_enc'], eid),
                                  'taxable': D(0), 'sst': D(0), 'income': D(0)}
            sst, income = slip_tax_parts(r, lines.get(str(r['id']), {}))
            cur['taxable'] = cur['taxable'] + D(r['taxable'])
            cur['sst'] = cur['sst'] + sst
            cur['income'] = cur['income'] + income
            by[eid] = cur
        people = list(by.values())
        totals = {'sst': to_fixed(sum((p['sst'] for p in people), D(0)), 2), 'tds': to_fixed(sum((p['income'] for p in people), D(0)), 2)}
        totals['all'] = to_fixed(D(totals['sst']) + D(totals['tds']), 2)
        listed = [p for p in people if (p['income'] > 0 if sheet == 'tds' else p['taxable'] > 0)]
        out = []
        for p in listed:
            pan = p['pan'] or ''
            out.append({'employeeId': p['employeeId'], 'empCode': p['empCode'], 'pan': pan if csv else (f'*****{pan[-4:]}' if pan else ''),
                        'name': p['name'], 'tDate': t_date(qy['bsYear'], qy['bsMonth'], w['days']), 'dateType': 'BS',
                        'paymentAmount': to_fixed(p['taxable'], 2), 'tdsAmount': to_fixed(p['income'] if sheet == 'tds' else p['sst'], 2),
                        'tdsType': codes[sheet]})
        grand = {'paymentAmount': to_fixed(sum((D(r['paymentAmount']) for r in out), D(0)), 2),
                 'tdsAmount': to_fixed(sum((D(r['tdsAmount']) for r in out), D(0)), 2)}
    if csv:
        audit('export', 'payroll_tax_deposit', actor_id=user.id,
              after={'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth'], 'sheet': sheet, 'rows': len(out)})
    return {'format': qy['format'], 'filename': f"{sheet}-deposit-{qy['bsYear']}-{qy['bsMonth']:02d}", 'columns': ETDS_COLUMNS,
            'rows': out, 'sheet': sheet, 'tdsType': codes[sheet], 'codesFrom': source, 'grandTotal': grand, 'withheld': totals,
            'warnings': _warn([r for r in out if not r['pan']], 'PAN')}


def retirement_deposit(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/retirement-deposit?bsYear=&bsMonth=&fund=ssf|cit|pf|other: one fund's deposit sheet."""
    _require_hr(user)
    qy = plain(validate(FundDepositQueryIn, query))
    company_id = company_id_of(user)
    slips, w = _month(company_id, qy)
    fund = qy['fund']
    csv = qy['format'] == 'csv'
    base = {'format': qy['format'], 'filename': f"{fund}-deposit-{qy['bsYear']}-{qy['bsMonth']:02d}", 'fund': fund}
    if fund == 'other':
        # Heads marked as a retirement fund (PR-22): one row per employee and fund.
        from .custom_fund import other_fund_rows
        found = list(slips.values('id', 'employee_id', emp_code=F('employee__emp_code'), name_en=F('employee__name_en')))
        out, total = other_fund_rows(company_id, found)
        if csv:
            audit('export', 'payroll_retirement_deposit', actor_id=user.id,
                  after={'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth'], 'fund': fund, 'rows': len(out)})
        return {**base, 'columns': OTHER_COLUMNS, 'rows': out, 'warnings': [], 'grandTotal': {'amount': to_fixed(total, 2)}}
    rows = list(slips.order_by('employee__emp_code', 'run__locked_at').values(
        'id', 'employee_id', 'gross', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'), ssf_id=F('employee__ssf_id'),
        pf_id=F('employee__pf_id'), cit_id=F('employee__cit_id'), placement=F('inputs_snapshot__placement'),
        end_ad=F('run__period__end_ad'), designation=F('employee__designation'), job_level=F('employee__job_level')))
    lines = _lines([r['id'] for r in rows], FUND_LINES)
    places = slip_placements(company_id, rows) if fund == 'cit' else {}
    by: dict[str, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for r in rows:
            eid = str(r['employee_id'])
            cur = by.get(eid) or {'employeeId': eid, 'empCode': r['emp_code'], 'name': r['name_en'], 'ssfId': r['ssf_id'] or '',
                                  'pfId': r['pf_id'] or '', 'citId': r['cit_id'] or '', 'gross': D(0),
                                  'designation': None, **{c: D(0) for c in FUND_LINES}}
            cur['gross'] = cur['gross'] + D(r['gross'])
            for code, amt in lines.get(str(r['id']), {}).items():
                cur[code] = cur[code] + amt
            if fund == 'cit':
                cur['designation'] = places[str(r['id'])]['designation'] or cur['designation']
            by[eid] = cur
        people = list(by.values())
        if fund == 'ssf':
            columns, key, number = SSF_COLUMNS, 'ssfId', 'SSF number'
            out = [{'employeeId': p['employeeId'], 'empCode': p['empCode'], 'ssfId': p['ssfId'], 'name': p['name'],
                    'basic': to_fixed(p['BASIC'], 2), 'remarks': '', 'amount': to_fixed(p['SSF_EE'] + p['SSF_ER'], 2),
                    'employee': to_fixed(p['SSF_EE'], 2), 'employer': to_fixed(p['SSF_ER'], 2), 'additional': '0.00', 'transfer': ''}
                   for p in people if p['SSF_EE'] + p['SSF_ER'] > 0]
        elif fund == 'cit':
            columns, key, number = CIT_COLUMNS, 'citId', 'CIT number'
            out = [{'employeeId': p['employeeId'], 'sn': 0, 'designation': p['designation'] or '', 'name': p['name'], 'citId': p['citId'],
                    'gross': to_fixed(p['gross'], 2), 'cit': to_fixed(p['CIT'], 2), 'empCode': p['empCode']}
                   for p in people if p['CIT'] > 0]
        else:
            columns, key, number = PF_COLUMNS, 'pfId', 'PF number'
            out = [{'employeeId': p['employeeId'], 'sn': 0, 'pfId': p['pfId'], 'name': p['name'], 'empCode': p['empCode'],
                    'basic': to_fixed(p['BASIC'], 2), 'employee': to_fixed(p['PF_EE'], 2), 'employer': to_fixed(p['PF_ER'], 2),
                    'gratuity': to_fixed(p['GRATUITY'], 2), 'amount': to_fixed(p['PF_EE'] + p['PF_ER'] + p['GRATUITY'], 2)}
                   for p in people if p['PF_EE'] + p['PF_ER'] + p['GRATUITY'] > 0]
        for i, r in enumerate(out):
            if 'sn' in r:
                r['sn'] = i + 1
        money = {'ssf': ('basic', 'amount', 'employee', 'employer', 'additional'), 'cit': ('gross', 'cit'),
                 'pf': ('basic', 'employee', 'employer', 'gratuity', 'amount')}[fund]
        grand = {k: to_fixed(sum((D(r[k]) for r in out), D(0)), 2) for k in money}
    if csv:
        audit('export', 'payroll_retirement_deposit', actor_id=user.id,
              after={'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth'], 'fund': fund, 'rows': len(out)})
    return {**base, 'columns': columns, 'rows': out, 'grandTotal': grand, 'warnings': _warn([r for r in out if not r[key]], number)}


__all__ = ['tax_deposit', 'retirement_deposit', 'slip_tax_parts', 'etds_codes', 't_date', 'ETDS_DEFAULT', 'ETDS_KEY']
