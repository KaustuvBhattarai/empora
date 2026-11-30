"""Employee tax working (PR-14), as Rigo's Employee Tax Summary and Employee Annual Tax Details have it: one payslip's
tax worked out line by line, and the fiscal year month by month (Actual for a month with a locked regular payslip, as
stored that month; Forecast after it, the latest projection repeated). Past months are never recomputed."""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F
from rest_framework import serializers

from engines.bs_calendar import fiscal_year
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed
from engines.payroll.tax import sst_part

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import NotFoundError
from empora.core.validation import validate
from empora.db.models import Employee, PayrollRun, Payslip

from .serializers import bs_month, fiscal_year as fy_field

FY_MONTHS = [(4, 'Shrawan'), (5, 'Bhadra'), (6, 'Ashwin'), (7, 'Kartik'), (8, 'Mangsir'), (9, 'Poush'), (10, 'Magh'),
             (11, 'Falgun'), (12, 'Chaitra'), (1, 'Baishakh'), (2, 'Jestha'), (3, 'Ashadh')]
TREATMENT = {'regular': 'Regular', 'one_time': 'One time', 'add_on': 'Add-on'}


class EmployeeTaxQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    bsYear = fy_field()
    bsMonth = bs_month()


class EmployeeAnnualTaxQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    fiscalYearStart = fy_field(required=False)


def _require(user: AuthUser) -> None:
    from .compliance import _require_hr
    _require_hr(user)


def _employee(company_id: str, employee_id) -> dict:
    e = Employee.objects.for_company(company_id).filter(pk=employee_id).values('id', 'emp_code', 'name_en').first()
    if not e:
        raise NotFoundError('employee not found')
    return {'id': str(e['id']), 'code': e['emp_code'], 'name': e['name_en']}


def _slips(company_id: str, employee_id):
    return Payslip.objects.for_company(company_id).filter(employee_id=employee_id)


def _f(v) -> str:
    return to_fixed(D(v or 0), 2)


def working_rows(tds: str, tax: dict, ytd: dict | None) -> list[dict]:
    """Particulars | Amount | Description of one payslip's tax, from what it stored."""
    rows: list[dict] = []

    def add(particulars: str, amount, description: str = '', key: str = '') -> None:
        rows.append({'key': key or particulars, 'particulars': particulars, 'amount': _f(amount), 'description': description})

    with localcontext(ENGINE_CONTEXT):
        ytd_taxable = tax.get('ytdTaxable') or (ytd or {}).get('taxable') or '0'
        add('Taxable income in past months', ytd_taxable, 'Paid this fiscal year before this payslip', 'ytdTaxable')
        add('Taxable income this month', tax.get('monthTaxable'), '', 'monthTaxable')
        for h in tax.get('heads') or []:
            how = TREATMENT.get(h['treatment'], h['treatment'])
            desc = (f"{how}: {h['thisMonth']} now + {h['monthly']} × {h['months']} months" if D(h['monthly']) > 0
                    else f"{how}: {h['thisMonth']} now" if D(h['thisMonth']) > 0 else f'{how}: projected')
            rows.append({'key': f"head:{h['code']}", 'particulars': h['name'], 'amount': _f(D(h['thisMonth']) + D(h['projected'])),
                         'description': desc})
        add('Projected taxable income for the year', tax.get('projectedAnnualTaxable'),
            'Past months + this month + the months left', 'projected')
        if tax.get('retirementActual') is not None:
            add('Retirement contributions', tax['retirementActual'], 'Employee and employer, with CIT and other funds', 'rfActual')
            add('Retirement limit', tax['retirementLimit'], 'The cap in the rules in force', 'rfLimit')
            add('One third of income', tax['retirementOneThird'], 'Projected taxable income ÷ 3', 'rfThird')
        add('Retirement deduction', tax.get('retirementDeduction'), 'The smallest of the three', 'rfUsed')
        for k, label in (('insuranceDeduction', 'Insurance premiums'), ('remoteAreaDeduction', 'Remote area deduction'),
                         ('disabilityDeduction', 'Disability deduction'), ('donationDeduction', 'Donations'),
                         ('pmReliefFundDeduction', 'PM Disaster Relief Fund')):
            if D(tax.get(k) or 0) > 0:
                add(label, tax[k], '', k)
        add('Taxable income after deductions', tax.get('taxableAfterDeductions'), '', 'taxableAfter')
        for n, b in enumerate(tax.get('bands') or [], start=1):
            rate = D(b['rate']) * 100
            desc = f"{to_fixed(rate, 0) if rate == rate.to_integral_value() else to_fixed(rate, 2)}% of {b['slice']}"
            if b.get('waived'):
                desc += ' (social security tax waived)'
            add(f'Band {n}', b['tax'], desc, f'band{n}')
        add('Tax before rebates', tax.get('grossTax'), 'Sum of the bands', 'grossTax')
        if D(tax.get('femaleRebate') or 0) > 0:
            add('Female rebate', tax['femaleRebate'], '', 'femaleRebate')
        if D(tax.get('medicalCredit') or 0) > 0:
            add('Medical tax credit', tax['medicalCredit'], '', 'medicalCredit')
        add('Tax for the year', tax.get('annualTax'), '', 'annualTax')
        if 'annualSst' in tax:
            sst_paid, tds_paid = D(tax.get('ytdSstPaid') or 0), D(tax.get('ytdTdsPaid') or 0)
            add('Total SST for the year', tax['annualSst'], 'The 1% band', 'annualSst')
            add('Total TDS for the year', tax['annualIncomeTax'], 'Income tax', 'annualIncomeTax')
            add('SST paid in past months', sst_paid, '', 'sstPaid')
            add('TDS paid in past months', tds_paid - sst_paid, '', 'tdsPaid')
            months = tax.get('remainingMonths')
            add('SST remaining', D(tax['annualSst']) - sst_paid, f'Over {months} months', 'sstRemaining')
            add('TDS remaining', D(tax['annualIncomeTax']) - (tds_paid - sst_paid), f'Over {months} months', 'tdsRemaining')
        else:
            add('Tax paid in past months', tax.get('ytdTdsPaid'), '', 'tdsPaid')
        sst = sst_part(tds, tax)
        if 'annualSst' in tax:
            add('SST this month', sst, '', 'sstThisMonth')
            add('Income tax this month', D(tds or 0) - sst, '', 'incomeTaxThisMonth')
        if tax.get('calculatedTds') is not None:
            add('Tax adjustment', D(tax.get('tdsAdjustment') or 0) + D(tax.get('sstAdjustment') or 0),
                f"Calculated {tax['calculatedTds']}", 'adjustment')
        capped = D(tax.get('tdsThisMonth') or 0) != D(tds or 0)
        add('TDS this month', tds, 'Capped at the pay available' if capped else 'SST and income tax withheld', 'tdsThisMonth')
    return rows


def employee_tax(user: AuthUser, query: dict) -> dict:
    """Rigo's Employee Tax Summary for one month: the locked regular payslip, else the latest calculated one."""
    _require(user)
    q = validate(EmployeeTaxQueryIn, query)
    cid = company_id_of(user)
    emp = _employee(cid, q['employeeId'])
    s = (_slips(cid, q['employeeId']).filter(run__period__bs_year=q['bsYear'], run__period__bs_month=q['bsMonth'])
         .order_by('-run__locked_at', '-run__run_type', '-id')
         .values('id', 'tds', 'run_id', 'run__run_type', 'run__locked_at', tax=_tax_path(), ytd_in=_ytd_path()))
    slip = next((x for x in s if x['run__run_type'] == PayrollRun.RunType.REGULAR and x['run__locked_at']), None) or next(iter(s), None)
    if slip is None:
        raise NotFoundError('no payslip for this employee in that month')
    return {'employee': emp, 'payslipId': str(slip['id']), 'runId': str(slip['run_id']),
            'status': 'Actual' if slip['run__locked_at'] else 'Calculated', 'runType': slip['run__run_type'],
            'rows': working_rows(slip['tds'], slip['tax'] or {}, slip['ytd_in'])}


def _tax_path():
    return F('inputs_snapshot__result__tax')


def _ytd_path():
    return F('inputs_snapshot__input__ytd')


ANNUAL_ROWS = (('monthTaxable', 'Taxable income this month'), ('projected', 'Projected taxable income for the year'),
               ('annualTax', 'Tax for the year'), ('sst', 'SST'), ('incomeTax', 'Income tax (TDS)'), ('tds', 'Total withheld'))


def employee_annual_tax(user: AuthUser, query: dict) -> dict:
    """Rigo's Employee Annual Tax Details: each month of the fiscal year, Actual (all locked payslips of the month, the
    regular payslip's projection as stored) or Forecast (the latest projection, its expected SST and income tax)."""
    from .tax_savings import current_fiscal_year_start
    _require(user)
    q = validate(EmployeeAnnualTaxQueryIn, query)
    cid = company_id_of(user)
    emp = _employee(cid, q['employeeId'])
    fy = q.get('fiscalYearStart') or current_fiscal_year_start()
    window = fiscal_year(fy)
    slips = list(_slips(cid, q['employeeId']).filter(run__locked_at__isnull=False, run__period__start_ad__gte=window.start_ad,
                                                    run__period__start_ad__lte=window.end_ad)
                 .order_by('run__locked_at').values('tds', 'taxable', 'run__run_type', 'run__period__bs_year',
                                                     'run__period__bs_month', tax=_tax_path()))
    months = []
    latest = None
    with localcontext(ENGINE_CONTEXT):
        for bs_m, label in FY_MONTHS:
            bs_y = fy if bs_m >= 4 else fy + 1
            mine = [s for s in slips if (s['run__period__bs_year'], s['run__period__bs_month']) == (bs_y, bs_m)]
            regular = next((s for s in mine if s['run__run_type'] == PayrollRun.RunType.REGULAR), None)
            if regular is not None:
                t = regular['tax'] or {}
                tds = sst = taxable = D(0)
                for s in mine:
                    tds, taxable = tds + D(s['tds']), taxable + D(s['taxable'])
                    sst = sst + sst_part(s['tds'], s['tax'])
                latest = t
                months.append({'bsYear': bs_y, 'bsMonth': bs_m, 'label': f'{label} {bs_y}', 'kind': 'Actual',
                               'values': {'monthTaxable': _f(taxable), 'projected': _f(t.get('projectedAnnualTaxable')),
                                          'annualTax': _f(t.get('annualTax')), 'sst': _f(sst), 'incomeTax': _f(tds - sst),
                                          'tds': _f(tds)}})
            else:
                months.append({'bsYear': bs_y, 'bsMonth': bs_m, 'label': f'{label} {bs_y}', 'kind': 'Forecast', 'values': None})
        # A month before the last Actual one without a payslip paid nothing. Forecast months repeat the latest projection:
        # the monthly taxable income and the SST and income tax expected each month (the year's tax left over the months
        # left).
        last = max((n for n, m in enumerate(months) if m['kind'] == 'Actual'), default=-1)
        for n, m in enumerate(months):
            if m['values'] is not None:
                continue
            if n < last:
                m['kind'] = 'Actual'
                m['values'] = {k: '0.00' for k, _ in ANNUAL_ROWS}
                continue
            t = latest or {}
            sst = D(t.get('sstThisMonth') or 0)
            it = D(t.get('incomeTaxThisMonth') if 'incomeTaxThisMonth' in t else t.get('tdsThisMonth') or 0)
            m['values'] = {'monthTaxable': _f(t.get('recurringTaxable')), 'projected': _f(t.get('projectedAnnualTaxable')),
                           'annualTax': _f(t.get('annualTax')), 'sst': _f(sst), 'incomeTax': _f(it), 'tds': _f(sst + it)}
    return {'employee': emp, 'fiscalYearStart': fy, 'months': months,
            'rows': [{'key': k, 'particulars': label} for k, label in ANNUAL_ROWS]}
