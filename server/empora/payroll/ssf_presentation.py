"""
How the employer's SSF share is shown (docs/rigo-parity/08-payroll-setup.md PS-12). Rigo shows it as an income,
"SSF Contribution" (20% of Basic, inside gross), and deducts the whole 31% on one "SSF Deduction" line. Empora stores
the employer's 20% as an employer contribution outside gross and deducts the employee's 11%. Both give the same net,
taxable pay and TDS; only the presentation differs.

`payroll.policy.ssfPresentation`: 'in_gross' (Rigo's; HKU's choice) or 'employer_outside' (the default, so the
payslip's gross matches the gross every report reads). Only what is shown changes:
the stored payslip and its lines stay as calculated, so the SSF sheet, the fund reports, the annual summaries and the
tax figures are the same either way. The payslip, its printable page and the salary sheet follow the setting.
"""
from __future__ import annotations

from decimal import localcontext

from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.settings_store import get_setting

IN_GROSS, OUTSIDE = 'in_gross', 'employer_outside'
MODES = (IN_GROSS, OUTSIDE)
EARNING_NAME, DEDUCTION_NAME = 'SSF Contribution', 'SSF Deduction'
EARNING_NAME_NE, DEDUCTION_NAME_NE = 'सामाजिक सुरक्षा कोष योगदान', 'सामाजिक सुरक्षा कोष कट्टी'


def mode(company_id: str) -> str:
    v = (get_setting(company_id, 'payroll.policy', {}) or {}).get('ssfPresentation')
    return v if v in MODES else OUTSIDE


def _amount(lines: list[dict], code: str, type_: str) -> D:
    t = D(0)
    for ln in lines:
        if ln.get('code', ln.get('component_code')) == code and ln['type'] == type_:
            t = t + D(ln['amount'])
    return t


def present_lines(lines: list[dict], figures: dict, how: str) -> tuple[list[dict], dict]:
    """Payslip lines and figures as shown. `lines` are {code|component_code, type, name_en, name_ne?, amount, ...};
    `figures` holds 'gross', 'total_deductions' and 'employer_statutory' (strings or numbers). In 'in_gross' mode the
    employer's SSF moves into gross as an earning and into the SSF deduction; net is unchanged."""
    if how != IN_GROSS:
        return lines, figures
    with localcontext(ENGINE_CONTEXT):
        er = _amount(lines, 'SSF_ER', 'employer_contribution')
        if er.is_zero():
            return lines, figures
        out, earning_at = [], None
        for ln in lines:
            code = ln.get('code', ln.get('component_code'))
            if code == 'SSF_ER' and ln['type'] == 'employer_contribution':
                continue
            if code == 'SSF_EE' and ln['type'] == 'deduction':
                ln = {**ln, 'name_en': DEDUCTION_NAME, 'name_ne': DEDUCTION_NAME_NE, 'amount': to_fixed(D(ln['amount']) + er, 2)}
            out.append(ln)
            if ln['type'] == 'earning':
                earning_at = len(out)
        if not any(ln.get('code', ln.get('component_code')) == 'SSF_EE' and ln['type'] == 'deduction' for ln in out):
            out.append({'code': 'SSF_EE', 'type': 'deduction', 'name_en': DEDUCTION_NAME, 'name_ne': DEDUCTION_NAME_NE,
                        'amount': to_fixed(er, 2), 'basis': None, 'sort_order': 200})
        earning = {'code': 'SSF_ER', 'type': 'earning', 'name_en': EARNING_NAME, 'name_ne': EARNING_NAME_NE,
                   'amount': to_fixed(er, 2), 'basis': None, 'sort_order': 300}
        out.insert(earning_at if earning_at is not None else 0, earning)
        shown = {**figures,
                 'gross': to_fixed(D(figures['gross']) + er, 2),
                 'total_deductions': to_fixed(D(figures['total_deductions']) + er, 2),
                 'employer_statutory': to_fixed(D(figures['employer_statutory']) - er, 2)}
    return out, shown


def present_sheet(sheet: dict, how: str) -> dict:
    """The salary sheet as shown: in 'in_gross' mode the employer SSF column moves to the earnings (SSF Contribution)
    and into the SSF deduction column (SSF Deduction); net and cost to company are unchanged."""
    if how != IN_GROSS or not any(c['code'] == 'SSF_ER' for c in sheet['columns']['employer']):
        return sheet
    with localcontext(ENGINE_CONTEXT):
        cols = sheet['columns']
        cols['employer'] = [c for c in cols['employer'] if c['code'] != 'SSF_ER']
        cols['earnings'] = [*cols['earnings'], {'code': 'SSF_ER', 'name': EARNING_NAME}]
        if any(c['code'] == 'SSF_EE' for c in cols['deductions']):
            cols['deductions'] = [{**c, 'name': DEDUCTION_NAME} if c['code'] == 'SSF_EE' else c for c in cols['deductions']]
        else:
            cols['deductions'] = [{'code': 'SSF_EE', 'name': DEDUCTION_NAME}, *cols['deductions']]
        for r in [*sheet['rows'], sheet['totals']]:
            er = D(r['employer'].pop('SSF_ER', None) or 0)
            if er.is_zero() and r is not sheet['totals']:
                continue
            r['earnings']['SSF_ER'] = to_fixed(er, 2)
            r['deductions']['SSF_EE'] = to_fixed(D(r['deductions'].get('SSF_EE') or 0) + er, 2)
            r['gross'] = to_fixed(D(r['gross']) + er, 2)
            r['totalDeductions'] = to_fixed(D(r['totalDeductions']) + er, 2)
            r['employerTotal'] = to_fixed(D(r['employerTotal']) - er, 2)
        sheet['ssfPresentation'] = IN_GROSS
    return sheet
