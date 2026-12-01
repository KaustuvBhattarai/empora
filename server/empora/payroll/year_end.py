"""
Year-end (Ashadh) approval checks (docs/rigo-parity/07-payroll-processing.md PP-28; Rigo's "Year End Payroll
Approval" box on the Approval step in Ashadh).

In the fiscal year's last month (Ashadh, BS month 3) a regular run's pre-flight adds `yearEnd`: each check with its
count and the people it names, stored with the run's pre-flight so the Approve step shows it too. In other months, and
for other run types, there is none.

The checks, over the people the run pays:
- pending_tax_savings: tax savings declarations of the year still awaiting HR verification;
- cit_short: CIT declared for the year that the year's payslips, with this run's, will not have deducted in full (the
  declared monthly amounts of the months paid, against the CIT lines of the year's locked payslips). People with a CIT
  plan for the year are checked against their plan instead (cit_plan_short);
- festival_unpaid: no festival allowance this year, in a locked payslip or an opening balance, and none due in this
  run (Ashadh is not their festival month and no festival one-time input is entered);
- joiners_without_opening: joined during the year with no opening incomes and taxes for it (a previous employer's
  income and tax this year are then missing from the tax working).
- education_fees_pending: children's education fees of the year (PP-4) still waiting for approval: they do not reduce
  tax until approved, and after Ashadh they count for no year;
- donations_pending: donations of the year (PP-20) still waiting for a decision, for the same reason;
- cit_plan_short: CIT plans of the year (PP-18) not met: the plan's amounts for the months paid (this run's Ashadh
  included) against the CIT lines of the year's locked payslips and Ashadh's own amount. A Percent plan is a rate of
  each month's pay and has no amount to fall short of, so it is not checked;
- cit_requests_pending: CIT requests of the year (PP-18) still waiting for a decision.
More checks can be added to EXTRA_CHECKS: each is a function (company_id, run, period, employees, fiscal year)
returning a check or None.
"""
from __future__ import annotations

from decimal import localcontext
from typing import Callable

from django.db.models import Sum

from engines.bs_calendar import FiscalYear, ad_to_bs, fiscal_year_of
from engines.payroll.numeric import ENGINE_CONTEXT, D

from empora.db.models import (CitChangeRequest, CitPlan, DonationEntry, EducationFeeEntry, PayrollInput, PayrollOpeningBalance,
                              PayrollRun, PayslipLine, TaxDeclaration, TaxDeclarationRequest)

from .compliance_service import effective_cit
from .queries import in_fiscal_window, locked_payslips
from .rules import approved_value

ASHADH = 3
RunType = PayrollRun.RunType
EXTRA_CHECKS: list[Callable[..., dict | None]] = []


def _fy_index(bs_month: int) -> int:
    """Shrawan (4) is month 1 of the fiscal year, Ashadh (3) month 12."""
    return (bs_month - 4) % 12 + 1


def _check(code: str, label: str, hint: str, codes: list[str], to: str | None = None) -> dict:
    return {'code': code, 'label': label, 'hint': hint, 'count': len(codes), 'employees': sorted(codes), **({'to': to} if to else {})}


def year_end_checks(company_id: str, run: dict, p: dict, emps: list[dict]) -> dict | None:
    """The year-end checks of an Ashadh regular run, else None. `p` is the pay period, `emps` the run's employees."""
    if p['bs_month'] != ASHADH or run['run_type'] != RunType.REGULAR:
        return None
    fy = fiscal_year_of(ad_to_bs(p['start_ad']))
    paid = [e for e in emps if e.get('assignment')]
    ids = [e['id'] for e in paid]
    code_of = {str(e['id']): e['emp_code'] for e in paid}
    opening = _with_opening(company_id, fy, ids)
    year_slips = in_fiscal_window(locked_payslips().filter(employee_id__in=ids, run__company_id=company_id), fy.start_ad, p['start_ad'],
                                  inclusive=False)
    planned = {str(e) for e in CitPlan.objects.for_company(company_id).filter(employee_id__in=ids, fiscal_year_start=fy.start_year)
               .values_list('employee_id', flat=True)}
    checks = [
        _check('pending_tax_savings', 'Tax savings awaiting verification',
               'Declarations of this year HR has not verified yet; they do not reduce tax until approved.',
               [code_of[str(e)] for e in TaxDeclarationRequest.objects.for_company(company_id).filter(
                   employee_id__in=ids, fiscal_year_start=fy.start_year, status=TaxDeclarationRequest.Status.PENDING)
                .values_list('employee_id', flat=True).distinct()], '/payroll/declarations'),
        _cit_short(company_id, fy, year_slips, [i for i in ids if str(i) not in planned], code_of),
        _festival_unpaid(company_id, run, p, fy, year_slips, paid),
        _check('joiners_without_opening', 'Joined this year with no opening incomes and taxes',
               'A previous employer’s income and tax this year are missing from their tax working until entered.',
               [e['emp_code'] for e in paid if e.get('join_date') and fy.start_ad < str(e['join_date']) <= p['end_ad']
                and str(e['id']) not in opening], '/payroll/opening-balances'),
    ]
    for extra in EXTRA_CHECKS:
        c = extra(company_id, run, p, paid, fy)
        if c:
            checks.append(c)
    return {'fiscalYear': fy.label, 'checks': checks}


def _with_opening(company_id: str, fy: FiscalYear, ids: list) -> set[str]:
    return {str(e) for e in PayrollOpeningBalance.objects.for_company(company_id).filter(employee_id__in=ids, fiscal_year_start=fy.start_year)
            .values_list('employee_id', flat=True)}


def _cit_short(company_id: str, fy: FiscalYear, year_slips, ids: list, code_of: dict) -> dict:
    decls = {str(d['employee_id']): d for d in TaxDeclaration.objects.for_company(company_id).filter(
        employee_id__in=ids, fiscal_year_start=fy.start_year, status=TaxDeclaration.Status.VERIFIED)
        .values('employee_id', 'cit_monthly', 'cit_from_month', 'cit_prev_monthly')}
    months: dict[str, set[int]] = {}
    for eid, m in year_slips.filter(run__run_type=RunType.REGULAR).values_list('employee_id', 'run__period__bs_month'):
        months.setdefault(str(eid), set()).add(_fy_index(m))
    deducted = {str(r['payslip__employee_id']): D(r['n']) for r in PayslipLine.objects.for_company(company_id)
                .filter(payslip__in=year_slips, component_code='CIT').values('payslip__employee_id').annotate(n=Sum('amount'))}
    short = []
    with localcontext(ENGINE_CONTEXT):
        for eid, d in decls.items():
            paid_months = months.get(eid, set()) | {12}
            planned = sum((D(effective_cit(d, i)) for i in paid_months), D(0))
            if planned > 0 and deducted.get(eid, D(0)) + D(effective_cit(d, 12)) < planned:
                short.append(code_of[eid])
    return _check('cit_short', 'CIT declared but not fully deducted',
                  'The year’s payslips deducted less CIT than declared for the months paid; this run deducts only Ashadh’s amount.',
                  short, '/payroll/declarations')


def _employees_with(qs, code_of: dict) -> list[str]:
    return [code_of[str(e)] for e in qs.values_list('employee_id', flat=True).distinct() if str(e) in code_of]


def _codes(paid: list[dict]) -> dict:
    return {str(e['id']): e['emp_code'] for e in paid}


def _education_fees_pending(company_id: str, run: dict, p: dict, paid: list[dict], fy: FiscalYear) -> dict:
    code_of = _codes(paid)
    return _check('education_fees_pending', 'Children’s education fees awaiting approval',
                  'Fees of this year not approved yet; they do not reduce tax until approved, and after Ashadh they count '
                  'for no year.',
                  _employees_with(EducationFeeEntry.objects.for_company(company_id).filter(
                      employee_id__in=list(code_of), fiscal_year_start=fy.start_year, status=EducationFeeEntry.Status.PENDING),
                      code_of), '/payroll/education-fees')


def _donations_pending(company_id: str, run: dict, p: dict, paid: list[dict], fy: FiscalYear) -> dict:
    code_of = _codes(paid)
    return _check('donations_pending', 'Donations awaiting a decision',
                  'Donations of this year not approved yet; they do not reduce tax until approved, and after Ashadh they '
                  'count for no year.',
                  _employees_with(DonationEntry.objects.for_company(company_id).filter(
                      employee_id__in=list(code_of), fiscal_year_start=fy.start_year, status=DonationEntry.Status.PENDING),
                      code_of), '/payroll/declarations')


def _plan_month(plan: dict, i: int) -> D:
    """A CIT plan's amount for fiscal-year month i (Shrawan = 1): its month, else its monthly amount."""
    months = plan['months']
    return D(str(months[i - 1] if isinstance(months, list) and len(months) == 12 else (plan['amount'] or 0)))


def _cit_plan_short(company_id: str, run: dict, p: dict, paid: list[dict], fy: FiscalYear) -> dict:
    code_of = _codes(paid)
    ids = list(code_of)
    plans = {str(r['employee_id']): r for r in CitPlan.objects.for_company(company_id).filter(
        employee_id__in=ids, fiscal_year_start=fy.start_year).exclude(method=CitPlan.Method.PERCENT)
        .values('employee_id', 'amount', 'months')}
    year_slips = in_fiscal_window(locked_payslips().filter(employee_id__in=list(plans), run__company_id=company_id), fy.start_ad,
                                  p['start_ad'], inclusive=False)
    months: dict[str, set[int]] = {}
    for eid, m in year_slips.filter(run__run_type=RunType.REGULAR).values_list('employee_id', 'run__period__bs_month'):
        months.setdefault(str(eid), set()).add(_fy_index(m))
    deducted = {str(r['payslip__employee_id']): D(r['n']) for r in PayslipLine.objects.for_company(company_id)
                .filter(payslip__in=year_slips, component_code='CIT').values('payslip__employee_id').annotate(n=Sum('amount'))}
    short = []
    with localcontext(ENGINE_CONTEXT):
        for eid, plan in plans.items():
            wanted = sum((_plan_month(plan, i) for i in months.get(eid, set()) | {12}), D(0))
            if wanted > 0 and deducted.get(eid, D(0)) + _plan_month(plan, 12) < wanted:
                short.append(code_of[eid])
    return _check('cit_plan_short', 'CIT plan not met',
                  'The year’s payslips deducted less CIT than the plan for the months paid; this run deducts only '
                  'Ashadh’s amount.', short, '/payroll/declarations?view=cit')


def _cit_requests_pending(company_id: str, run: dict, p: dict, paid: list[dict], fy: FiscalYear) -> dict:
    code_of = _codes(paid)
    return _check('cit_requests_pending', 'CIT requests awaiting a decision',
                  'A CIT request decided after this run does not change the CIT this year’s payslips deducted.',
                  _employees_with(CitChangeRequest.objects.for_company(company_id).filter(
                      employee_id__in=list(code_of), fiscal_year_start=fy.start_year, status=CitChangeRequest.Status.PENDING),
                      code_of), '/payroll/declarations?view=cit')


def _festival_unpaid(company_id: str, run: dict, p: dict, fy: FiscalYear, year_slips, paid: list[dict]) -> dict:
    ids = [e['id'] for e in paid]
    got = {str(e) for e in PayslipLine.objects.for_company(company_id).filter(payslip__in=year_slips, component_code='FESTIVAL')
           .values_list('payslip__employee_id', flat=True)}
    got |= {str(e) for e in PayrollOpeningBalance.objects.for_company(company_id).filter(
        employee_id__in=ids, fiscal_year_start=fy.start_year, festival_paid=True).values_list('employee_id', flat=True)}
    got |= {str(e) for e in PayrollInput.objects.for_company(company_id).filter(run_id=run['id'], component_code='FESTIVAL')
            .values_list('employee_id', flat=True)}
    default = (approved_value('festival.allowance', p['end_ad']) or {}).get('defaultBsMonth')
    due_now = {str(e['id']) for e in paid if (e.get('festival_month') or default) == ASHADH}
    return _check('festival_unpaid', 'Festival allowance not paid this year',
                  'No festival allowance in a locked payslip or an opening balance this year, and none due in this run. '
                  'Add it as a one-time input if it is owed.',
                  [e['emp_code'] for e in paid if str(e['id']) not in got | due_now])


EXTRA_CHECKS.extend([_education_fees_pending, _donations_pending, _cit_plan_short, _cit_requests_pending])

__all__ = ['EXTRA_CHECKS', 'year_end_checks']
