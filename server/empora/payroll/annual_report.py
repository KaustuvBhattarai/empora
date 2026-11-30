"""
Rigo's Annual Tax Calculation for HKU (docs/rigo-parity/09-payroll-reports.md PR-7): one row per employee for a fiscal
year, in Rigo's column order. Name | EID | Gender | T Status | Ref Month, the income heads, the retirement funds (with
Additional SSF, PP-3) and the other deductions (with the children's education fee, PP-4), Taxable Income, an amount and a tax column for each band of the year's tax.schedule rule version,
Total Annual Tax, Female Rebate, Medical Tax Credit, Add on SST, Add on TDS, SST/TDS Payable, SST Paid, TDS Paid and
Excess TDS. The additional view adds EIN, PAN (full only in the file), marital status and the twelve monthly TDS
figures. State Active (the default, as at Rigo) lists people still employed at the year end, Retired those who left
during it, with the month of their last payslip as Ref Month.

Every figure is read from what payroll stored, never recomputed:
- the tax working of the latest locked payslip (inputs_snapshot.result.tax: projected annual taxable income,
  deductions, bands, rebate, credit, liability, remaining months);
- the year's payslip lines. An income head's annual amount is what was paid so far plus its recurring monthly amount
  on the latest regular payslip (the line's full-month amount less any one-time input, as the engine projects it)
  for each month still to come. "Other assessable income" is the rest of the projected annual income (the employer
  retirement contribution counted as income, one-off income expected later), so the head columns add up to Annual
  Gross. Retirement funds are projected the same way; Eligible is the deduction the working allowed;
- the tax withheld: each payslip's SST and income-tax parts (deposits.slip_tax_parts: the SST line when payroll
  writes one, PR-2, else the 1% band's share). Add on SST and Add on TDS are what bonus, off-cycle and supplementary
  runs withheld; SST Paid and TDS Paid are everything withheld in the year, the opening balance's TDS included.

When the per-employee tax mode arrives (PS-6: flat rate or not taxed), a person on a flat rate shows the mode in T
Status and no band amounts; this module reads it from the tax working's `status` once PS-6 writes it there.
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F, Q

from engines.bs_calendar import fiscal_year
from engines.payroll.compute import ONE_OFF
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.validation import plain, validate
from empora.db.models import Employee, PayrollRun, PayslipLine, TaxDeclaration

from .compliance import _filtered_people, _require_hr, annual_summaries
from .deposits import slip_tax_parts
from .queries import locked_payslips
from .report_scope import rigo_month
from .rules import approved_value
from .serializers import AnnualQueryIn
from .tax_savings import current_fiscal_year_start

ADD_ON_RUNS = frozenset({PayrollRun.RunType.BONUS, PayrollRun.RunType.OFF_CYCLE, PayrollRun.RunType.SUPPLEMENTARY})
# SSF_ADD: Additional SSF (PP-3), the employee's voluntary SSF on top of the 11%, a retirement contribution for tax.
FUND_LINES = {'SSF_EE': 'ssf', 'SSF_ER': 'ssf', 'PF_EE': 'pf', 'PF_ER': 'pf', 'GRATUITY': 'pf', 'CIT': 'cit', 'SSF_ADD': 'ssfAdd'}
FY_MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
MONTH_SHORT = ('Baisakh', 'Jestha', 'Ashadh', 'Shrawan', 'Bhadra', 'Ashwin', 'Kartik', 'Mangsir', 'Poush', 'Magh', 'Falgun', 'Chaitra')
GENDER = {'female': 'Female', 'male': 'Male', 'other': 'Other'}
T_STATUS = {'single': 'Single', 'couple': 'Couple', 'non_resident': 'Non-resident'}


def _c(key: str, header: str, money: bool = True) -> dict:
    return {'key': key, 'header': header, **({'money': True} if money else {})}


def _band_label(rate: str) -> str:
    pct = (D(rate) * 100).normalize()
    return f'{pct:f}%'


def band_columns(fiscal_year_start: int) -> list[dict]:
    """An amount and a tax column for each band of the fiscal year's approved tax.schedule (single table, or the
    single taxpayer's table where the year has two)."""
    v = approved_value('tax.schedule', fiscal_year(fiscal_year_start).start_ad) or {}
    bands = (v.get('bands') or {})
    rows = bands.get('all') or bands.get('single') or []
    out = []
    for i, b in enumerate(rows):
        label = _band_label(b['rate'])
        out += [_c(f'band{i}Amount', f'{label} Amount'), _c(f'band{i}Tax', f'{label} Tax')]
    return out


def t_status(status: str | None, marital: str | None) -> str:
    """Rigo's T Status: the table the tax working used (single, couple, non-resident); a year with one table for
    everyone (FY 2083/84) shows the person's marital status."""
    if status in T_STATUS:
        return T_STATUS[status]
    return T_STATUS.get(marital or '', '')


def _head_lines(slip_ids: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    # Tenancy: the ids of payslips the caller read with locked_payslips() of its company.
    for ln in (PayslipLine.objects.filter(payslip_id__in=slip_ids)
               .filter(Q(type=PayslipLine.Type.EARNING) | Q(component_code__in=list(FUND_LINES)) | Q(component_code__in=('TDS', 'SST')))
               .values('payslip_id', 'component_code', 'type', 'name_en', 'amount', 'basis', 'sort_order')):
        out.setdefault(str(ln['payslip_id']), []).append(ln)
    return out


def _recurring(ln: dict) -> D:
    """A line's monthly amount for the months still to come: its full-month amount less any one-time input."""
    b = ln.get('basis') or {}
    full = D((b.get('prorated') or {}).get('from') or ln['amount'])
    once = D(b.get('inputs') or 0)
    return max(D(0), full - once)


def annual_tax_calculation(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/annual-tax?fiscalYearStart=&view=standard|additional&state=active|retired|all"""
    _require_hr(user)
    qy = plain(validate(AnnualQueryIn, query))
    company_id = company_id_of(user)
    fy_start = qy.get('fiscalYearStart') or current_fiscal_year_start()
    fy = fiscal_year(fy_start)
    csv = qy['format'] == 'csv'
    additional = qy['view'] == 'additional'
    people = _filtered_people(company_id, fy_start, qy)
    summaries = annual_summaries(company_id, fy_start, people, reveal_ids=csv)
    ids = [s['employee']['id'] for s in summaries]
    emp = {str(e['id']): e for e in Employee.objects.for_company(company_id).filter(pk__in=ids).values(
        'id', 'gender', 'marital_status', 'alt_code', 'exit_date')}
    state = qy['state']
    left = {k: e['exit_date'].isoformat() if e['exit_date'] else None for k, e in emp.items()}
    start, end = str(fy.start_ad), str(fy.end_ad)
    if state == 'active':
        summaries = [s for s in summaries if not left[s['employee']['id']] or left[s['employee']['id']] > end]
    elif state == 'retired':
        summaries = [s for s in summaries if left[s['employee']['id']] and start <= left[s['employee']['id']] <= end]
    ids = [s['employee']['id'] for s in summaries]
    slips = list(locked_payslips().filter(run__company_id=company_id, employee_id__in=ids,
                                          run__period__start_ad__range=(fy.start_ad, fy.end_ad))
                 .order_by('run__period__start_ad', 'run__locked_at')
                 .values('id', 'employee_id', 'tds', run_type=F('run__run_type'), bs_year=F('run__period__bs_year'),
                         bs_month=F('run__period__bs_month'), tax=F('inputs_snapshot__result__tax')))
    lines = _head_lines([sl['id'] for sl in slips])
    other_rf = dict(TaxDeclaration.objects.for_company(company_id).filter(employee_id__in=ids, fiscal_year_start=fy_start)
                    .values_list('employee_id', 'other_retirement_annual'))
    other_rf = {str(k): v for k, v in other_rf.items()}
    bands = band_columns(fy_start)

    heads: dict[str, dict] = {}       # code -> {name, order}, every taxable income head paid in the year
    rows = []
    with localcontext(ENGINE_CONTEXT):
        for s in summaries:
            eid = s['employee']['id']
            mine = [sl for sl in slips if str(sl['employee_id']) == eid]
            regular = [sl for sl in mine if sl['run_type'] == PayrollRun.RunType.REGULAR]
            last = mine[-1] if mine else None
            tax = (last or {}).get('tax') or {}
            future = max(0, int(tax.get('remainingMonths') or 1) - 1)
            paid: dict[str, D] = {}
            ahead: dict[str, D] = {}
            fund = {'ssf': D(0), 'pf': D(0), 'cit': D(0), 'ssfAdd': D(0)}
            fund_ahead = {'ssf': D(0), 'pf': D(0), 'cit': D(0), 'ssfAdd': D(0)}
            sst_paid = tds_paid = add_sst = add_tds = D(0)
            monthly = {m: D(0) for m in FY_MONTHS}
            for sl in mine:
                own = lines.get(str(sl['id']), [])
                for ln in own:
                    code = ln['component_code']
                    if ln['type'] == PayslipLine.Type.EARNING and code != 'ROUNDING':
                        heads.setdefault(code, {'name': ln['name_en'], 'order': ln['sort_order']})
                        paid[code] = paid.get(code, D(0)) + D(ln['amount'])
                    if code in FUND_LINES:
                        fund[FUND_LINES[code]] = fund[FUND_LINES[code]] + D(ln['amount'])
                parts = {ln['component_code']: D(ln['amount']) for ln in own if ln['component_code'] in ('TDS', 'SST')}
                sst, income = slip_tax_parts(sl, parts)
                sst_paid, tds_paid = sst_paid + sst, tds_paid + income
                if sl['run_type'] in ADD_ON_RUNS:
                    add_sst, add_tds = add_sst + sst, add_tds + income
                monthly[sl['bs_month']] = monthly[sl['bs_month']] + D(sl['tds'])
            if regular and future:
                for ln in lines.get(str(regular[-1]['id']), []):
                    code = ln['component_code']
                    if ln['type'] == PayslipLine.Type.EARNING and code not in ONE_OFF and code != 'ROUNDING':
                        ahead[code] = ahead.get(code, D(0)) + _recurring(ln) * future
                    if code in FUND_LINES:
                        fund_ahead[FUND_LINES[code]] = fund_ahead[FUND_LINES[code]] + D(ln['amount']) * future
            opening = s['opening'] or {}
            opening_income = D(opening.get('taxable') or 0)
            opening_rf = D(opening.get('retirementEmployee') or 0) + D(opening.get('retirementEmployer') or 0)
            opening_tds = D(opening.get('tds') or 0)
            tds_paid = tds_paid + opening_tds
            annual_gross = D(tax.get('projectedAnnualTaxable') or 0)
            head_total = sum((paid.get(c, D(0)) + ahead.get(c, D(0)) for c in set(paid) | set(ahead)), D(0))
            row = {'employeeId': eid, 'name': s['employee']['name'], 'empCode': s['employee']['code'],
                   'gender': GENDER.get(emp[eid]['gender'] or '', ''),
                   'tStatus': t_status(tax.get('status'), emp[eid]['marital_status']),
                   'refMonth': rigo_month(last['bs_year'], last['bs_month']) if last else ''}
            for code in set(paid) | set(ahead):
                row[f'head:{code}'] = to_fixed(paid.get(code, D(0)) + ahead.get(code, D(0)), 2)
            rf = {k: fund[k] + fund_ahead[k] for k in fund}
            declared = D(other_rf.get(eid) or 0)
            rf_total = rf['ssf'] + rf['pf'] + rf['cit'] + rf['ssfAdd'] + declared + opening_rf
            band_rows = tax.get('bands') or []
            row.update({
                'otherIncome': to_fixed(annual_gross - head_total - opening_income, 2) if tax else '0.00',
                'openingIncome': to_fixed(opening_income, 2), 'annualGross': to_fixed(annual_gross, 2),
                'rfSsf': to_fixed(rf['ssf'], 2), 'rfPf': to_fixed(rf['pf'], 2), 'rfCit': to_fixed(rf['cit'], 2),
                'rfSsfAdditional': to_fixed(rf['ssfAdd'], 2),
                'rfOther': to_fixed(declared, 2), 'rfOpening': to_fixed(opening_rf, 2), 'rfTotal': to_fixed(rf_total, 2),
                'rfEligible': to_fixed(D(tax.get('retirementDeduction') or 0), 2),
                'remoteArea': to_fixed(D(tax.get('remoteAreaDeduction') or 0), 2),
                'insurance': to_fixed(D(tax.get('insuranceDeduction') or 0), 2),
                'educationFee': to_fixed(D(tax.get('educationFeeDeduction') or 0), 2),
                'donation': to_fixed(D(tax.get('donationDeduction') or 0), 2),
                'disability': to_fixed(D(tax.get('disabilityDeduction') or 0), 2),
                'taxableIncome': to_fixed(D(tax.get('taxableAfterDeductions') or 0), 2),
                'totalAnnualTax': to_fixed(D(tax.get('grossTax') or 0), 2),
                'femaleRebate': to_fixed(D(tax.get('femaleRebate') or 0), 2),
                'medicalCredit': to_fixed(D(tax.get('medicalCredit') or 0), 2),
                'addOnSst': to_fixed(add_sst, 2), 'addOnTds': to_fixed(add_tds, 2),
                'payable': to_fixed(D(tax.get('annualTax') or 0), 2),
                'sstPaid': to_fixed(sst_paid, 2), 'tdsPaid': to_fixed(tds_paid, 2),
                'excessTds': to_fixed(max(D(0), sst_paid + tds_paid - D(tax.get('annualTax') or 0)), 2),
            })
            for i in range(len(bands) // 2):
                b = band_rows[i] if i < len(band_rows) else None
                row[f'band{i}Amount'] = to_fixed(D(b['slice']), 2) if b else '0.00'
                row[f'band{i}Tax'] = to_fixed(D(b['tax']), 2) if b else '0.00'
            if additional:
                pan = s['employee']['pan'] or ''
                row.update({'ein': emp[eid]['alt_code'] or '', 'pan': pan,
                            'maritalStatus': (emp[eid]['marital_status'] or '').capitalize()})
                for m in FY_MONTHS:
                    row[f'tds{m}'] = to_fixed(monthly[m], 2)
            rows.append(row)

    head_cols = [_c(f'head:{code}', h['name']) for code, h in sorted(heads.items(), key=lambda kv: (kv[1]['order'], kv[0]))]
    for r in rows:
        for c in head_cols:
            r.setdefault(c['key'], '0.00')
    columns = ([_c('name', 'Name', False), _c('empCode', 'EID', False)]
               + ([_c('ein', 'EIN', False), _c('pan', 'PAN', False), _c('maritalStatus', 'Marital Status', False)] if additional else [])
               + [_c('gender', 'Gender', False), _c('tStatus', 'T Status', False), _c('refMonth', 'Ref Month', False)]
               + head_cols
               + [_c('otherIncome', 'Other Assessable Income'), _c('openingIncome', 'Opening Income'), _c('annualGross', 'Annual Gross'),
                  _c('rfSsf', 'SSF'), _c('rfPf', 'PF'), _c('rfCit', 'CIT'), _c('rfSsfAdditional', 'Additional SSF'),
                  _c('rfOther', 'Other Fund'), _c('rfOpening', 'Opening RF'),
                  _c('rfTotal', 'Total RF'), _c('rfEligible', 'Eligible RF'), _c('remoteArea', 'Remote Area'),
                  _c('insurance', 'Insurance'), _c('educationFee', 'Education Fee'),
                  _c('donation', 'Donation'), _c('disability', 'Disability'),
                  _c('taxableIncome', 'Taxable Income')]
               + bands
               + [_c('totalAnnualTax', 'Total Annual Tax'), _c('femaleRebate', 'Female Rebate'), _c('medicalCredit', 'Medical Tax Credit'),
                  _c('addOnSst', 'Add on SST'), _c('addOnTds', 'Add on TDS'), _c('payable', 'SST/TDS Payable'), _c('sstPaid', 'SST Paid'),
                  _c('tdsPaid', 'TDS Paid'), _c('excessTds', 'Excess TDS')]
               + ([_c(f'tds{m}', f'TDS {MONTH_SHORT[m - 1]}') for m in FY_MONTHS] if additional else []))
    with localcontext(ENGINE_CONTEXT):
        grand = {c['key']: to_fixed(sum((D(r.get(c['key']) or 0) for r in rows), D(0)), 2) for c in columns if c.get('money')}
    if csv:
        audit('export', 'payroll_annual_tax', actor_id=user.id,
              after={'fiscalYearStart': fy_start, 'view': qy['view'], 'state': state, 'rows': len(rows)})
    return {'format': qy['format'], 'filename': f"annual-tax-{fy_start}{'-additional' if additional else ''}", 'columns': columns,
            'rows': rows, 'grandTotal': grand, 'fiscalYearStart': fy_start, 'view': qy['view'], 'state': state}


__all__ = ['annual_tax_calculation', 'band_columns']
