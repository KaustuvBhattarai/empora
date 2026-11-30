"""
How the employer's SSF share is shown (docs/rigo-parity/08-payroll-setup.md PS-12). Rigo shows it as an income,
"SSF Contribution" (20% of Basic, inside gross), and deducts the whole 31% on one "SSF Deduction" line. Empora stores
the employer's 20% as an employer contribution outside gross and deducts the employee's 11%. Both give the same net,
taxable pay and TDS; only the presentation differs.

`payroll.policy.ssfPresentation`: 'in_gross' (Rigo's; HKU's choice) or 'employer_outside' (the default, so the
payslip's gross matches the gross stored). Only what is shown changes: the stored payslip, its lines and the run's
signed totals stay as calculated, so the SSF sheet, the fund reports and the tax figures are the same either way.

What follows the setting, so every figure agrees with the payslip, as in Rigo: the payslip, its printable page, the salary
sheet, and the reports and lists that show gross (run totals and payslip lists, My payslips, cost-centre totals, the
dashboard and insights cost, the group pay figures, the annual tax statement's monthly gross, the salary certificate and
the month-on-month review). In those, gross and deductions include the employer's SSF and employer contributions
exclude it; net and total cost are unchanged.
"""
from __future__ import annotations

from decimal import Decimal, localcontext

from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.settings_store import get_setting
from empora.db.models import PayslipLine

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


# ---------------------------------------------------------------- reports and lists

MONEY = DecimalField(max_digits=16, decimal_places=2)


def in_gross(company_id: str) -> bool:
    return mode(company_id) == IN_GROSS


def _er_lines(company_id: str):
    return PayslipLine.objects.for_company(company_id).filter(component_code='SSF_ER', type='employer_contribution')


def er_by_payslip(company_id: str, payslip_ids) -> dict[str, Decimal]:
    """{payslip id: the employer's SSF on it}, for payslips that have some."""
    rows = (_er_lines(company_id).filter(payslip_id__in=list(payslip_ids)).order_by().values('payslip_id')
            .annotate(s=Sum('amount')).values_list('payslip_id', 's'))
    return {str(pid): s for pid, s in rows if s}


def er_of_run(company_id: str, run_id) -> Decimal:
    return _er_lines(company_id).filter(payslip__run_id=run_id).aggregate(s=Sum('amount'))['s'] or Decimal(0)


def er_by_month(company_id: str, payslips) -> dict[tuple[int, int], Decimal]:
    """{(BS year, BS month): the employer's SSF} over a Payslip queryset of the company."""
    rows = (_er_lines(company_id).filter(payslip__in=payslips.values('id')).order_by()
            .values('payslip__run__period__bs_year', 'payslip__run__period__bs_month').annotate(s=Sum('amount'))
            .values_list('payslip__run__period__bs_year', 'payslip__run__period__bs_month', 's'))
    return {(y, m): s for y, m, s in rows}


def er_expr(company_id: str):
    """A per-payslip expression (for a Payslip queryset): the employer's SSF on it, 0 when none. Sum(er_expr(...))
    totals it over a grouped payslip query."""
    sub = _er_lines(company_id).filter(payslip_id=OuterRef('pk')).order_by().values('payslip_id').annotate(s=Sum('amount')).values('s')
    return Coalesce(Subquery(sub, output_field=MONEY), Value(Decimal(0)), output_field=MONEY)


def shift(row: dict, er, *, gross='gross', deductions='total_deductions', employer='employer_statutory') -> dict:
    """Moves `er` (the employer's SSF) into gross and deductions and out of employer contributions, keeping each value's
    type (Decimal, text or float). Keys missing from the row are left alone."""
    if not er:
        return row

    def move(k, sign):
        if k in row and row[k] is not None:
            v = row[k]
            if isinstance(v, str):
                row[k] = to_fixed(D(v) + sign * D(er), 2)
            elif isinstance(v, float):
                row[k] = v + sign * float(er)
            else:
                row[k] = v + sign * Decimal(er)
    move(gross, 1)
    move(deductions, 1)
    move(employer, -1)
    return row


def present_rows(company_id: str, rows: list[dict], *, id_key: str = 'id', **keys) -> list[dict]:
    """Payslip rows (gross, total_deductions, employer_statutory) as shown for the company."""
    if rows and in_gross(company_id):
        er = er_by_payslip(company_id, [r[id_key] for r in rows])
        for r in rows:
            shift(r, er.get(str(r[id_key])), **keys)
    return rows


def _shift_totals(totals, er):
    return shift(dict(totals), er, deductions='totalDeductions', employer='employerStatutory') if totals else totals


def present_run_totals(company_id: str, run: dict) -> dict | None:
    """The run's totals as shown (a copy: the stored totals are what the approval signed)."""
    if not run.get('totals') or not in_gross(company_id):
        return run.get('totals')
    return _shift_totals(run['totals'], er_of_run(company_id, run['id']))


def present_runs(company_id: str, runs: list[dict]) -> list[dict]:
    """A list of runs (each with id and totals) with their totals as shown."""
    if not runs or not in_gross(company_id):
        return runs
    er = dict(_er_lines(company_id).filter(payslip__run_id__in=[r['id'] for r in runs]).order_by()
              .values('payslip__run_id').annotate(s=Sum('amount')).values_list('payslip__run_id', 's'))
    er = {str(k): v for k, v in er.items()}
    return [{**r, 'totals': _shift_totals(r.get('totals'), er.get(str(r['id'])))} for r in runs]
