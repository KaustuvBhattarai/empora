"""
Pay runs (port of payroll/service.ts): periods from the BS calendar, pre-flight checks, computing every payslip with
engines.payroll, HR review, approval and lock, publishing payslips, and the Bonus Act allocation. Every function takes
the ACTIVE company id and reads only that company's rows.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from typing import Any

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import (BooleanField, Case, Count, DecimalField, Exists, ExpressionWrapper, F, OuterRef, Prefetch, Q,
                              Subquery, Sum, UUIDField, Value, When)
from django.db.models.functions import Coalesce, Greatest, Now

from engines.bs_calendar import BsRangeError, ad_to_bs, bs_month_bounds, fiscal_year, fiscal_year_of
from engines.payroll import PayrollError, compute_payslip
from engines.payroll.encashment import encashment_divisor
from engines.payroll.formula import FormulaError
from engines.payroll.numeric import ENGINE_CONTEXT, D, dmin, to_dp, to_fixed
from engines.payroll.tax import sst_part

from empora.core.audit import audit
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, UnprocessableError
from empora.core.scoping import as_uuid
from empora.core.signing import require_payroll_approval, sign_approval
from empora.core.settings_store import get_setting
from empora.db.models import (AttendanceChangeRequest, AttendanceDay, AuditLog, Employee, LeaveLedger, LeaveRequest, Loan, LoanInstallment,
                              OtSlip, PayrollInput,
                              PayrollPeriod, PayrollRun, Payslip, PayslipLine, RegularisationRequest, SalaryAssignment,
                              SalaryComponent, SalaryStructureVersion, TaxDeclaration, TaxDeclarationRequest)
from empora.notifications.service import notify, user_id_for_employee

from . import arrears as arrears_mod
from . import deferrals
from . import (calc_errors, completeness, donations, education_fee, medical, pay_events, pay_heads, pay_profile, pay_stops,
               period_order, run_steps, salary_attendance, separation, settlement, ssf_additional)
from .compliance_service import (claim_releases, effective_cit, hold_preflight, opening_balance, release_run_claims,
                                 settle_run_releases, sync_run_holds, with_release_component)
from .lop import lop_detail_in
from .numbers import fx, iso, iso_ms, range_text, round_half_up
from .queries import MONEY, count_of, in_fiscal_window, latest_days, locked_payslips, sum_of, tuple_before
from .rules import pending_in_force, resolve_rules

Run = PayrollRun
RunType, RunStatus = PayrollRun.RunType, PayrollRun.Status
Day = AttendanceDay.Status
COMPUTABLE = (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED)
RETIREMENT_EE = ('SSF_EE', 'PF_EE', 'CIT')
DECL_AMOUNTS = ('life_premium', 'health_premium', 'cit_monthly', 'medical_cost', 'other_retirement_annual', 'donation', 'cit_prev_monthly',
                'external_cit', 'housing_premium')


def _period(r: dict) -> dict:
    out = dict(r)
    out['id'] = str(out['id'])
    out['company_id'] = str(out['company_id'])
    out['start_ad'] = iso(out['start_ad'])
    out['end_ad'] = iso(out['end_ad'])
    if 'attendance_cutoff' in out:
        out['attendance_cutoff'] = iso(out['attendance_cutoff']) if out['attendance_cutoff'] else None
    return out


def _run(r: dict) -> dict:
    out = dict(r)
    for k in ('id', 'company_id', 'period_id', 'references_run_id', 'maker_id', 'checker_id'):
        if out.get(k) is not None:
            out[k] = str(out[k])
    out['params'] = out.get('params') or {}
    return out


def periods(company_id: str):
    return PayrollPeriod.objects.for_company(company_id)


def runs(company_id: str):
    return PayrollRun.objects.for_company(company_id)


def get_period(company_id: str, period_id: str) -> dict:
    r = periods(company_id).filter(pk=as_uuid(period_id)).values().first()
    if not r:
        raise NotFoundError('payroll period not found')
    return _period(r)


def ensure_period(company_id: str, bs_year: int, bs_month: int) -> dict:
    """Raises BsRangeError outside the calendar table (the route turns it into a 400)."""
    b = bs_month_bounds(bs_year, bs_month)
    p, _ = PayrollPeriod.objects.update_or_create(
        company_id=company_id, bs_year=bs_year, bs_month=bs_month, defaults={'days': b['days']},
        create_defaults={'days': b['days'], 'start_ad': b['startAd'], 'end_ad': b['endAd']})
    return _period(periods(company_id).filter(pk=p.pk).values().get())


def get_run(company_id: str, run_id: str) -> dict:
    r = runs(company_id).filter(pk=as_uuid(run_id)).values().first()
    if not r:
        raise NotFoundError('payroll run not found')
    return _run(r)


def payroll_policy(company_id: str) -> dict:
    v = get_setting(company_id, 'payroll.policy', {}) or {}
    num = lambda k, d: v[k] if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool) else d  # noqa: E731
    enc = v.get('encashmentDivisor')
    return {
        'prorationBasis': v.get('prorationBasis') or 'bs_calendar_days',
        'hourlyDivisor': num('hourlyDivisor', 208),
        'rounding': 'paisa' if v.get('rounding') == 'paisa' else 'half_up_rupee',
        'includeEmployerContributionInIncome': v.get('includeEmployerContributionInIncome') is not False,
        'fullTime': True,
        'payDay': num('payDay', 25),
        # Four-eyes is on unless an administrator saved it off (SEC-A-04; a company that never saved the setting has it on).
        'separateApprover': v.get('separateApprover') is not False,
        'encashmentDivisor': 'bs_days' if enc is None else (str(enc) if not isinstance(enc, bool) else str(enc).lower()),
        'publishOnLock': v.get('publishOnLock') is True,
        # How working days with no shift, roster or shift assignment are paid (SEC-C-05; completeness.py). Every company
        # is 'undecided' until HR chooses, and pre-flight stops while such days exist.
        'unscheduledDays': v['unscheduledDays'] if v.get('unscheduledDays') in completeness.POLICIES else 'undecided',
        # Daily and hourly wages (docs/industrial-baseline.md §6; defaults for the company to confirm): the days a daily
        # wage pays ('paid_days': the days a monthly salary pays, weekly offs and holidays included; 'worked_days':
        # without them) and the hours of a wage day (an hourly rate's day, a daily rate's hour).
        'dailyWageDays': 'worked_days' if v.get('dailyWageDays') == 'worked_days' else 'paid_days',
        'dailyWageHours': num('dailyWageHours', 8) if 0 < num('dailyWageHours', 8) <= 24 else 8,
        # Stopped pay (PP-5): not paid back when pay resumes (Rigo's Stop Payment), unless the company pays it back.
        'stoppedPay': 'paid_on_resume' if v.get('stoppedPay') == 'paid_on_resume' else 'not_paid',
        # Per-step sign-off before Mark reviewed (PP-22; run_steps.py), off unless the company turns it on.
        'stepSignOff': v.get('stepSignOff') is True,
        # The tax an add-on run's pay causes (PS-1): recovered now and over the remaining months (Rigo's default), or now.
        'addOnTaxRecovery': 'full' if v.get('addOnTaxRecovery') == 'full' else 'distribute',
        # Rigo's "Female rebate for all female employees" (couple filers too) and "Allow negative net salary"; both off
        # unless the company turns them on (HKU: on).
        'femaleRebateAll': v.get('femaleRebateAll') is True,
        'allowNegativeNet': v.get('allowNegativeNet') is True,
    }


# ---------------------------------------------------------------- pre-flight (plan §13.6 step 1)

EMPLOYEE_FIELDS = ('id', 'emp_code', 'name_en', 'name_ne', 'gender', 'marital_status', 'is_resident', 'regime', 'remote_area_class',
                   'disability', 'ot_eligible', 'festival_month', 'join_date', 'exit_date', 'tax_mode', 'flat_tax_rate',
                   'ssf_pay_to_employee', 'pf_method', 'pf_value', 'pf_base_codes')


def _window_segments(assignments, start: date, end: date) -> tuple[dict | None, list[dict] | None]:
    """The assignment that applies to the window (open-ended first, then the latest start) and every overlapping one
    clipped to the window, oldest first."""
    if not assignments:
        return None, None
    stop = end + timedelta(days=1)
    pick = max(assignments, key=lambda a: (a.valid.upper is None, a.valid.lower or date.min))
    segs = []
    for a in sorted(assignments, key=lambda a: a.valid.lower or date.min):
        lo = max(a.valid.lower or start, start)
        hi = min(a.valid.upper or stop, stop)
        segs.append({'base_amounts': a.base_amounts, 'from': lo.isoformat(), 'days': (hi - lo).days,
                     'wage_basis': a.wage_basis, 'wage_rate': _rate(a.wage_rate), 'matrix_codes': list(a.matrix_codes or [])})
    return {'structure_version_id': str(pick.structure_version_id), 'base_amounts': pick.base_amounts,
            'valid': range_text(pick.valid), 'wage_basis': pick.wage_basis, 'wage_rate': _rate(pick.wage_rate),
            'matrix_codes': list(pick.matrix_codes or [])}, segs


def _rate(v) -> str | None:
    return None if v is None else to_fixed(D(v), 2)


def mixed_wage(segments: list[dict] | None) -> bool:
    """Whether the salary in a period changes to, from or within a daily or hourly wage (pay runs refuse it)."""
    segs = [s for s in segments or [] if s['days'] > 0]
    return len(segs) > 1 and any((s.get('wage_basis') or 'monthly') != 'monthly' for s in segs)


def wage_rates(assignment: dict, base_amounts: dict, policy: dict) -> tuple[Decimal, Decimal]:
    """(hourly wage, day's wage) as overtime uses them: a monthly salary's basic ÷ the hourly divisor, a daily rate ÷ the
    hours of a wage day, an hourly rate; the day's wage is the hourly wage times the hours of a wage day, or the daily
    rate (docs/industrial-baseline.md §6)."""
    hours = D(policy['dailyWageHours'])
    basis = assignment.get('wage_basis') or 'monthly'
    if basis == 'daily':
        rate = D(assignment['wage_rate'])
        return rate / hours, rate
    if basis == 'hourly':
        rate = D(assignment['wage_rate'])
        return rate, rate * hours
    hourly = D(base_amounts.get('BASIC') or 0) / D(policy['hourlyDivisor'])
    return hourly, hourly * hours


# Paid leave days of a period (for an hourly wage): leave and half-day leave that is not unpaid.
PAID_LEAVE = Coalesce(Sum(Case(
    When(status=AttendanceDay.Status.ON_LEAVE, flags__contains=[{'kind': 'UnpaidLeave'}], then=Value(Decimal('0'))),
    When(status=AttendanceDay.Status.ON_LEAVE, then=Value(Decimal('1'))),
    When(status=AttendanceDay.Status.HALF_DAY_LEAVE, flags__contains=[{'kind': 'UnpaidLeave'}], then=Value(Decimal('0'))),
    When(status=AttendanceDay.Status.HALF_DAY_LEAVE, then=Value(Decimal('0.5'))),
    When(status=AttendanceDay.Status.ABSENT, flags__contains=[{'kind': 'HalfDayLeave'}],
         then=Case(When(flags__contains=[{'kind': 'UnpaidLeave'}], then=Value(Decimal('0'))), default=Value(Decimal('0.5')))),
    default=Value(Decimal('0')), output_field=DecimalField())), Value(Decimal('0')), output_field=DecimalField())


def rate_units(employee_id: str, basis: str, from_: str, to: str) -> Decimal:
    """The days or hours attendance gives a rate head (PS-21) in [from, to]: days worked, a half day counting 0.5; or
    the hours worked in normal time (overtime pays the rest). Per-unit heads take units from run inputs only."""
    days = latest_days().filter(employee_id=employee_id, local_date__range=(from_, to))
    if basis == 'day':
        a = days.aggregate(n=Coalesce(Sum(Case(
            When(status__in=(AttendanceDay.Status.PRESENT, AttendanceDay.Status.WFH), then=Value(Decimal('1'))),
            When(status__in=(AttendanceDay.Status.HALF_DAY, AttendanceDay.Status.HALF_DAY_LEAVE), then=Value(Decimal('0.5'))),
            default=Value(Decimal('0')), output_field=DecimalField())), Value(Decimal('0')), output_field=DecimalField()))
        return D(a['n'])
    if basis == 'hour':
        a = days.aggregate(normal=Coalesce(Sum(Greatest(F('worked_min') - F('ot_min'), Value(0))), Value(0)))
        return to_dp(D(a['normal']) / D(60), 2)
    return D(0)


def wage_units(employee_id: str, basis: str, from_: str, to: str, paid_days: Decimal, policy: dict) -> Decimal:
    """
    The days or hours a daily or hourly wage pays in [from, to] (docs/industrial-baseline.md §6):
    - daily: the paid days of a monthly salary (days employed less loss of pay); with dailyWageDays 'worked_days', less
      the weekly offs, holidays and off-shift days among them (work on those days is overtime, paid by day type).
    - hourly: the hours worked in normal time (worked minutes less the overtime minutes, which overtime pays) plus paid
      leave at the hours of a wage day.
    """
    days = latest_days().filter(employee_id=employee_id, local_date__range=(from_, to))
    if basis == 'daily':
        if policy['dailyWageDays'] != 'worked_days':
            return max(D(0), paid_days)
        off = days.filter(status__in=(Day.WEEKLY_OFF, Day.HOLIDAY, Day.OFF_SHIFT)).count()
        return max(D(0), paid_days - D(off))
    a = days.aggregate(normal=Coalesce(Sum(Greatest(F('worked_min') - F('ot_min'), Value(0))), Value(0)), leave=PAID_LEAVE)
    return to_dp(D(a['normal']) / D(60) + D(a['leave']) * D(policy['dailyWageHours']), 2)


def run_placements(company_id: str, emps: list[dict], end_ad: str) -> dict[str, dict]:
    """Where each person worked on their last employed day of the period (docs/industrial-baseline.md §1): the
    placement a payslip keeps, so labour cost stays with the cost centre it was paid under. Someone with no assignment
    that day gets a placement with no cost centre."""
    from empora.db.models import Contractor, CostCentre, WorkerCategory
    from empora.workforce.placement import placements
    by_day: dict[str, list[str]] = {}
    for e in emps:
        last = min(end_ad, e['exit_date']) if e['exit_date'] else end_ad
        by_day.setdefault(last, []).append(e['id'])
    found: dict[str, dict] = {}
    for day, ids in by_day.items():
        for eid, p in placements(company_id, date.fromisoformat(day), ids).items():
            found[eid] = {**p, 'on': day}
    names = lambda model, col, ids: {str(i): (c, n) for i, c, n in model.objects.for_company(company_id)  # noqa: E731
                                     .filter(pk__in=ids).values_list('id', 'code', col)}
    cc = names(CostCentre, 'name_en', {p['cost_centre_id'] for p in found.values() if p['cost_centre_id']})
    cat = names(WorkerCategory, 'name_en', {p['worker_category_id'] for p in found.values() if p['worker_category_id']})
    sup = names(Contractor, 'name', {p['contractor_id'] for p in found.values() if p['contractor_id']})
    # The designation and level the person was paid under, kept with the payslip like the rest of the placement, so a
    # report printed after a promotion still shows them as they were (docs/rigo-parity/09-payroll-reports.md PR-12).
    job = {str(i): (d, lvl) for i, d, lvl in Employee.objects.for_company(company_id).filter(pk__in=[e['id'] for e in emps])
           .values_list('id', 'designation', 'job_level')}
    # The level, unit and location on the day, dated by career events (AD-13, people/career.py).
    from empora.people.career import job_on
    dated: dict[str, dict] = {}
    out = {}
    for day, ids in by_day.items():
        dated.update(job_on(company_id, ids, date.fromisoformat(day)))
        for eid in ids:
            found.setdefault(eid, {'on': day, 'org_unit_id': None, 'branch_id': None, 'cost_centre_id': None,
                                   'cost_centre_source': None, 'worker_category_id': None, 'engagement_type': None,
                                   'contractor_id': None})
    for eid, p in found.items():
        c, k, s = cc.get(p['cost_centre_id']), cat.get(p['worker_category_id']), sup.get(p['contractor_id'])
        out[eid] = {'on': p['on'], 'orgUnitId': p['org_unit_id'], 'branchId': p['branch_id'],
                    'costCentreId': p['cost_centre_id'], 'costCentreCode': c[0] if c else None, 'costCentreName': c[1] if c else None,
                    'costCentreSource': p['cost_centre_source'], 'workerCategoryId': p['worker_category_id'],
                    'workerCategory': k[1] if k else None, 'engagementType': p['engagement_type'],
                    'employmentType': p.get('employment_type'),
                    'contractorId': p['contractor_id'], 'contractor': s[1] if s else None,
                    'designation': job.get(eid, (None, None))[0],
                    'jobLevel': dated[eid]['job_level'] if eid in dated else job.get(eid, (None, None))[1],
                    'businessUnit': (dated.get(eid) or {}).get('business_unit'),
                    'workLocation': (dated.get(eid) or {}).get('work_location')}
    return out


def active_employees(company_id: str, p: dict, run: dict) -> list[dict]:
    """Employees employed during the period (or the run's named ones), with their salary assignment for the period
    and every assignment overlapping it (a revision inside the month)."""
    only = run.get('params', {}).get('employeeIds')
    start, end = date.fromisoformat(p['start_ad']), date.fromisoformat(p['end_ad'])
    window = SalaryAssignment.objects.filter(valid__overlap=DateRange(start, end, '[]'))
    qs = (Employee.objects.for_company(company_id)
          .filter(Q(join_date__isnull=True) | Q(join_date__lte=end), Q(exit_date__isnull=True) | Q(exit_date__gte=start))
          .prefetch_related(Prefetch('salary_assignments', queryset=window, to_attr='in_window'))
          .order_by('emp_code').only(*EMPLOYEE_FIELDS))
    if isinstance(only, list):
        qs = qs.filter(pk__in=[as_uuid(i) for i in only])
    if run.get('run_type') == RunType.REGULAR:
        # A leaver whose final settlement pays this period is not paid again by the regular run (audit 05 §4.1).
        settled = settlement.settled_employee_ids(company_id, p['start_ad'], p['end_ad'])
        if settled:
            qs = qs.exclude(pk__in=[as_uuid(i) for i in settled])
        # RigoHR's "Do not process pay" on a separation: left out from the separation month (EV-5).
        held = separation.not_processed(company_id, p['start_ad'], p['end_ad'])
        if held:
            qs = qs.exclude(pk__in=[as_uuid(i) for i in held])
    out = []
    for e in qs:
        row = {k: getattr(e, k) for k in EMPLOYEE_FIELDS}
        row['id'] = str(e.id)
        row['join_date'], row['exit_date'] = iso(e.join_date), iso(e.exit_date)
        row['assignment'], row['segments'] = _window_segments(e.in_window, start, end)
        out.append(row)
    if run.get('run_type'):
        # Contract labour of a supplier not paid through payroll, and worker categories marked not paid through
        # payroll, are not in pay runs (docs/industrial-baseline.md §2); pre-flight lists them.
        from empora.workforce.eligibility import ot_overrides, payroll_exclusions
        left_out = payroll_exclusions(company_id, out, end)
        # Rigo's "Do not calculate salary" = Yes leaves the person out too (Accounts & Tax, PS-13).
        left_out = {**left_out, **dict.fromkeys(pay_profile.no_salary(company_id, [r['id'] for r in out]), 'no salary')}
        out = [r for r in out if r['id'] not in left_out]
        # A worker category may override overtime eligibility; attendance applied the same rule day by day.
        over = ot_overrides(company_id, out, end)
        for r in out:
            r['ot_eligible'] = over.get(r['id'], r['ot_eligible'])
        # Days of a standing stop of pay (PP-5) are paid like days outside employment.
        stops = pay_stops.stopped_ranges(company_id, [r['id'] for r in out], start, end)
        for r in out:
            r['stops'] = stops.get(r['id'], [])
        if run['run_type'] == RunType.REGULAR:
            out = [r for r in out if not pay_stops.fully_stopped(r, p['start_ad'], p['end_ad'])]
    return out


def left_out_of_payroll(company_id: str, p: dict, run: dict) -> dict[str, str]:
    """{emp_code: reason} for the people employed in the period whom pay runs leave out (worker category or contract
    labour; workforce/eligibility.py)."""
    from empora.workforce.eligibility import payroll_exclusions
    rows = active_employees(company_id, p, {**run, 'run_type': None})
    reasons = payroll_exclusions(company_id, rows, date.fromisoformat(p['end_ad']))
    for eid in pay_profile.no_salary(company_id, [r['id'] for r in rows]):
        reasons.setdefault(eid, 'Do not calculate salary (Accounts & Tax)')
    return {r['emp_code']: reasons[r['id']] for r in rows if r['id'] in reasons}


def settlement_exit(company_id: str, run: dict) -> str | None:
    """The exit date (ISO) of the employee a final settlement run settles, if the employee has one."""
    if run['run_type'] != RunType.FINAL_SETTLEMENT:
        return None
    only = run['params'].get('employeeIds') or []
    ex = (Employee.objects.for_company(company_id).filter(pk__in=[as_uuid(i) for i in only])
          .values_list('exit_date', flat=True).first())
    return iso(ex) if ex else None


def pay_period(company_id: str, run: dict, p: dict) -> dict:
    """The period whose days a run pays. A final settlement pays the month of the exit (the settled period), which
    may be before the period the run was created in (settling a month later is common); every other run pays its own
    period. Tax, year-to-date figures and statutory rules always follow the run's own period (when it is paid)."""
    exit_ = settlement_exit(company_id, run)
    if not exit_ or exit_ >= p['start_ad']:
        return p
    return settlement.settled_period(company_id, exit_)


def components_for(company_id: str, structure_version_id: str) -> list[dict]:
    v = (SalaryStructureVersion.objects.for_company(company_id).filter(pk=as_uuid(structure_version_id))
         .values_list('components', flat=True).first())
    if v is None:
        raise BadRequestError('salary structure version not found')
    codes = [c['code'] for c in v]
    if 'TDS' in codes and 'SST' not in codes:
        # Social security tax is withheld on its own line wherever income tax is (PR-2).
        codes.append('SST')
    return component_rows(company_id, codes)


def component_rows(company_id: str, codes: list[str]) -> list[dict]:
    """The engine's rows of the company's active components with these codes."""
    r = SalaryComponent.objects.for_company(company_id).filter(code__in=codes, active=True).values()
    return [{'code': c['code'], 'type': c['type'], 'nameEn': c['name_en'], 'nameNe': c['name_ne'], 'formula': c['formula'],
             'condition': c['condition'], 'dependsOnPaymentDays': c['depends_on_payment_days'], 'taxable': c['taxable'],
             'statutory': c['statutory'], 'rounding': c['rounding'], 'sortOrder': c['sort_order'],
             'taxTreatment': c['tax_treatment'], 'taxOnPayment': c['tax_on_payment'], 'prorateService': c['prorate_service'],
             **({'rateBasis': c['rate_basis']} if c['rate_basis'] else {}),
             **({'allowNegative': True} if c['allow_negative'] and c['type'] == SalaryComponent.Type.EARNING else {}),
             **({'retirementFund': True} if c['retirement_fund'] else {})} for c in r]


def with_pf_component(company_id: str, components: list[dict]) -> list[dict]:
    """A PF of a fixed amount or percentage (PS-17) needs the PF line even where the structure has none."""
    if any(c['code'] == 'PF_EE' for c in components):
        return components
    return [*components, *component_rows(company_id, ['PF_EE'])]


def salary_day_employees(company_id: str, run: dict, pp: dict, emps: list[dict]) -> list[dict]:
    """The employees (with a salary assignment) whose salary days this run pays: everyone in a regular run; in a final
    settlement, the leaver unless a locked regular run already paid the settled month. Other runs pay no days."""
    if run['run_type'] == RunType.REGULAR:
        return [e for e in emps if e['assignment']]
    if run['run_type'] == RunType.FINAL_SETTLEMENT:
        return [e for e in emps if e['assignment'] and not settlement.regular_payslip(company_id, e['id'], pp['id'])]
    return []


def no_shift_link(p: dict) -> str:
    """The no-shift report of a period on screen."""
    return f"/payroll/no-shift?year={p['bs_year']}&month={p['bs_month']}"


def _settlement_checks(company_id: str, run: dict, run_period: dict, pp: dict, blockers: list[dict], warnings: list[dict]) -> None:
    """Pre-flight of a final settlement: the exit must be inside (or before) the run's period, and the salary of the
    settled period is paid once: by a locked regular run, or by this settlement."""
    exit_ = settlement_exit(company_id, run)
    if not exit_:
        return
    if exit_ > run_period['end_ad']:
        blockers.append({'code': 'exit_after_period', 'message': f'The exit date ({exit_}) is after this period; settle the employee in '
                                                                 'the period that contains the exit date or a later one', 'count': 1})
        return
    eid = str(run['params']['employeeIds'][0])
    label = f"{bs_month_name(pp['bs_year'], pp['bs_month'])} {pp['bs_year']}"
    due = settlement.dues_deadline(exit_)
    if due:
        late = due['daysLeft'] < 0
        warnings.append({'code': 'settlement_late' if late else 'settlement_due', 'count': 1, 'dueDate': due['dueDate'],
                         'message': f"Final dues are due within {due['days']} days of the exit ({exit_}), by {due['dueDate']} "
                                    '(Labour Act Sec 148)'
                                    + (f"; {-due['daysLeft']} days late, so pay them as soon as possible" if late
                                       else f"; {due['daysLeft']} days left")})
    if pp['id'] != run_period['id']:
        warnings.append({'code': 'settles_earlier_period', 'count': 1,
                         'message': f'The exit ({exit_}) is in {label}: this settlement pays the days worked in {label}, '
                                    'with tax worked out in the month it is paid'})
    paid = settlement.regular_payslip(company_id, eid, pp['id'])
    if paid:
        warnings.append({'code': 'salary_paid_by_regular_run', 'count': 1,
                         'message': f'The locked regular run of {label} already paid this employee up to the exit; this settlement pays '
                                    'the settlement items only (leave encashment, festival allowance, notice, loans), not the salary again'})
        return
    open_regular = list(Payslip.objects.filter(run__company_id=company_id, run__period_id=pp['id'], run__run_type=RunType.REGULAR,
                                               run__locked_at__isnull=True, employee_id=eid)
                        .exclude(run__status=RunStatus.CANCELLED).values_list('run_id', flat=True))
    if open_regular:
        warnings.append({'code': 'regular_run_includes_leaver', 'count': len(open_regular),
                         'message': f'The regular run of {label} was calculated with this employee; calculate it again before locking it '
                                    '(the leaver is paid by this settlement, not by the regular run)'})


def _hours(minutes) -> str:
    h, m = divmod(int(minutes), 60)
    return f'{h} h {m:02d} min' if m else f'{h} h'


def preflight(company_id: str, run: dict) -> dict:
    run_period = get_period(company_id, run['period_id'])
    # The days paid: the settled period for a final settlement, the run's own period otherwise.
    p = pay_period(company_id, run, run_period)
    blockers: list[dict] = []
    warnings: list[dict] = []
    emps = active_employees(company_id, p, run)
    ids = [e['id'] for e in emps]
    in_period = {'local_date__range': (p['start_ad'], p['end_ad'])}
    days = latest_days().filter(employee_id__in=ids, **in_period)
    if run['run_type'] == RunType.FINAL_SETTLEMENT:
        _settlement_checks(company_id, run, run_period, p, blockers, warnings)
    if run['run_type'] == RunType.REGULAR:
        settled = settlement.settled_employee_ids(company_id, p['start_ad'], p['end_ad'])
        if settled:
            codes = list(Employee.objects.filter(pk__in=[as_uuid(i) for i in settled]).order_by('emp_code').values_list('emp_code', flat=True))
            warnings.append({'code': 'settled_leavers', 'count': len(codes), 'employees': codes,
                             'message': 'Leavers paid by their final settlement are not in this run'})
        held = separation.not_processed(company_id, p['start_ad'], p['end_ad'])
        if held:
            codes = list(Employee.objects.for_company(company_id).filter(pk__in=[as_uuid(i) for i in held]).order_by('emp_code')
                         .values_list('emp_code', flat=True))
            warnings.append({'code': 'separation_pay_not_processed', 'count': len(codes), 'employees': codes,
                             'message': 'Separations set to "Do not process pay": these people are not in this run. Their '
                                        'final settlement pays the month, unless the exit is without settlement'})
    if run['run_type'] == RunType.ARREARS:
        _arrears_checks(company_id, run, blockers, warnings)
    if run['run_type'] in OT_RUNS:
        mixed = [e['emp_code'] for e in emps if e['assignment'] and mixed_wage(e['segments'])]
        if mixed:
            blockers.append({'code': 'wage_basis_changes', 'count': len(mixed), 'employees': mixed,
                             'message': 'The salary changes to, from or within a daily or hourly wage inside the period. Start '
                                        'the new salary on the first day of a period, or pay the difference as a one-time input'})
        from empora.workforce import allowances
        night_rules = [r for r in allowances.rules_in_force(company_id, date.fromisoformat(p['start_ad']),
                                                            date.fromisoformat(p['end_ad'])) if r['kind'] == 'night']
        if night_rules and not allowances.night_window(company_id):
            warnings.append({'code': 'night_window_off', 'count': len(night_rules), 'employees': [r['code'] for r in night_rules],
                             'message': 'Night allowance rules are in force, but the night window is off in Settings > '
                                        'Attendance, so no night allowance is paid'})
    left_out = left_out_of_payroll(company_id, p, run)
    if left_out:
        warnings.append({'code': 'not_paid_through_payroll', 'count': len(left_out),
                         'employees': [f'{code}: {why}' for code, why in sorted(left_out.items())],
                         'message': 'Contract labour, contract workers and worker categories not paid through payroll are not in this run'})
    # Rigo's first step, Pay Change: salary changes and exits still waiting for a decision block the period (PP-1).
    events = pay_events.pay_events(company_id, run, period=p, emps=emps)
    pay_blocker = pay_events.preflight_blocker(events) if run['run_type'] in pay_events.CARRIES_SALARY else None
    if pay_blocker:
        blockers.append(pay_blocker)
    # Two runs of one month count each other's tax only once one of them is locked (PP-2).
    open_other = period_order.open_runs_warning(company_id, run)
    if open_other:
        warnings.append(open_other)

    unlocked = days.filter(locked_at__isnull=True, local_date__lte=salary_attendance.cutoff_of(p)).count()
    if unlocked > 0 and run['run_type'] == RunType.REGULAR:
        blockers.append({'code': 'attendance_not_locked', 'message': 'Attendance for the period is not locked yet', 'count': unlocked})

    missing_rows = (Employee.objects.filter(pk__in=ids).order_by('emp_code')
                    .values_list('emp_code', ExpressionWrapper(Q(bank_account_enc__isnull=True), output_field=BooleanField()),
                                 ExpressionWrapper(Q(pan_enc__isnull=True), output_field=BooleanField()),
                                 ExpressionWrapper(Q(regime=Employee.Regime.SSF, ssf_id__isnull=True), output_field=BooleanField()),
                                 ExpressionWrapper(Q(regime=Employee.Regime.PF, pf_id__isnull=True), output_field=BooleanField())))
    labels = ('bank account', 'PAN', 'SSF id', 'PF id')
    # Paid in cash or by cheque (Accounts & Tax, Pay through): no bank account needed.
    no_bank = {c for c, in Employee.objects.for_company(company_id)
               .filter(pk__in=list(pay_profile.not_by_bank(company_id, ids))).values_list('emp_code')}
    missing = [(code, ', '.join(label for label, gone in zip(labels, flags) if gone and not (label == 'bank account' and code in no_bank)))
               for code, *flags in missing_rows]
    missing = [m for m in missing if m[1]]
    if missing:
        blockers.append({'code': 'missing_master_data', 'message': 'Employees missing bank/PAN/SSF details', 'count': len(missing),
                         'employees': [f'{code}: {what}' for code, what in missing]})

    no_assign = [e for e in emps if not e['assignment']]
    if no_assign:
        blockers.append({'code': 'no_salary_assignment', 'message': 'Employees without a salary assignment for the period',
                         'count': len(no_assign), 'employees': [e['emp_code'] for e in no_assign]})
    # No pay without a schedule or an attendance record (SEC-C-05): unscheduled days by the company's decision, and
    # days that were never calculated.
    paid_days_of = salary_day_employees(company_id, run, p, emps)
    if paid_days_of:
        # People on manual attendance (AT-21): the month's record replaces their days; one without a record is named.
        from empora.attendance_tools import manual_month
        recorded = manual_month.deducted_days_by_employee(company_id, p['bs_year'], p['bs_month'])
        no_record = set(manual_month.manual_without_record(company_id, p['bs_year'], p['bs_month'],
                                                           [e['id'] for e in paid_days_of]))
        if no_record:
            codes = sorted(e['emp_code'] for e in paid_days_of if str(e['id']) in no_record)
            warnings.append({'code': 'manual_attendance_missing', 'count': len(codes),
                             'message': 'Employees on manual attendance have no attendance record for the month '
                                        '(Upload attendance, Monthly days); their punches are used instead',
                             'employees': codes})
        paid_days_of = [e for e in paid_days_of if str(e['id']) not in recorded]
    if paid_days_of:
        completeness.schedule_checks(paid_days_of, p, payroll_policy(company_id)['unscheduledDays'],
                                     bool(p.get('attendance_locked_at')), blockers, warnings, no_shift_link(p))

    incomplete = list(days.filter(status=Day.INCOMPLETE).values('employee__emp_code').annotate(n=Count('id'))
                      .order_by('employee__emp_code').values_list('employee__emp_code', 'n'))
    if incomplete:
        warnings.append({'code': 'incomplete_days', 'message': 'Days with a missing punch are paid as worked; check them and regularise if needed',
                         'count': sum(n for _, n in incomplete),
                         'employees': [f"{code}: {n} {'day' if n == 1 else 'days'}" for code, n in incomplete]})
    pending_reg = RegularisationRequest.objects.filter(employee_id__in=ids, status=RegularisationRequest.Status.PENDING,
                                                       **in_period).count()
    if pending_reg > 0:
        warnings.append({'code': 'pending_regularisations', 'message': 'Regularisation requests still pending', 'count': pending_reg})
    waiting = changes_waiting(company_id, ids, p)
    if waiting:
        warnings.append({'code': 'attendance_changes_pending', 'count': waiting, 'to': '/approvals?kind=attendance_change_request',
                         'message': 'Attendance entered by hand is waiting for a second approval. Pay includes it only once it is '
                                    'approved; until then its days can show as missing or absent'})
    pending_leave = LeaveRequest.objects.filter(employee_id__in=ids, status=LeaveRequest.Status.PENDING, from_date__lte=p['end_ad'],
                                                to_date__gte=p['start_ad']).count()
    if pending_leave > 0:
        warnings.append({'code': 'pending_leave', 'message': 'Leave requests pending that affect this period', 'count': pending_leave})
    pending_tax = TaxDeclarationRequest.objects.filter(employee_id__in=ids, status=TaxDeclarationRequest.Status.PENDING).count()
    if pending_tax > 0:
        warnings.append({'code': 'pending_tax_savings',
                         'message': 'Tax savings declarations awaiting HR verification (they do not reduce tax until approved)',
                         'count': pending_tax})
    # Children education fee requests waiting in Approvals (PP-4): they do not reduce tax until approved.
    pending_fees = education_fee.Entry.objects.for_company(company_id).filter(
        employee_id__in=ids, status=education_fee.Status.PENDING).count()
    if pending_fees > 0:
        warnings.append({'code': 'pending_education_fees',
                         'message': 'Children education fees awaiting approval (they do not reduce tax until approved)',
                         'count': pending_fees})
    ot_detected = OtSlip.objects.filter(employee_id__in=ids, status=OtSlip.Status.DETECTED, **in_period).count()
    if ot_detected > 0:
        warnings.append({'code': 'ot_unapproved', 'message': 'Detected overtime not yet approved (only approved hours are paid)',
                         'count': ot_detected})
    if run['run_type'] in OT_RUNS:
        approved = OtSlip.objects.filter(employee_id__in=[e['id'] for e in emps if e['ot_eligible']], status=OtSlip.Status.APPROVED,
                                         approved_min__gt=0)
        late = list(late_ot_slips(approved, p['start_ad'])
                    .values('employee__emp_code').annotate(n=Count('id'), m=Sum('approved_min')).order_by('employee__emp_code')
                    .values_list('employee__emp_code', 'n', 'm'))
        if late:
            warnings.append({'code': 'ot_late_approved', 'count': sum(n for _, n, _ in late),
                             'message': 'Overtime from earlier periods approved after those runs were calculated is paid in this run',
                             'employees': [f'{code}: {to_fixed(D(m) / D(60), 2)} h' for code, _, m in late]})
        # The night premium was a setting that paid nothing before this version: say so wherever it now pays.
        night = sorted({code for code, ot in approved.filter(local_date__range=(p['start_ad'], p['end_ad']))
                        .values_list('employee__emp_code', 'attendance_day__ot') if _night_ot(ot, 1)[0]}
                       if night_premium_on(company_id) else ())
        if night:
            warnings.append({'code': 'night_premium', 'count': len(night), 'employees': night,
                             'message': 'Overtime worked in the night window is paid with the night premium, at the rate attendance '
                                        'recorded for each day. Empora did not pay this premium before; to leave it unpaid, set the '
                                        'night premium rate to 0 (or switch the night window off) in Settings > Attendance before '
                                        'calculating'})
    if run['run_type'] in OT_RUNS:
        # Overtime paid twice (B20): approved overtime from attendance and an OT one-time input are added together.
        # Tenancy: the run was read with PayrollRun.objects.for_company (get_run), so these are this company's inputs.
        typed = {str(k): v for k, v in PayrollInput.objects.filter(run_id=run['id'], component_code='OT')
                 .values('employee_id').annotate(total=Sum('amount')).values_list('employee_id', 'total')}
        night_on = night_premium_on(company_id) if typed else False
        both = []
        for e in emps:
            if e['id'] in typed and e['assignment']:
                slips = payable_ot_slips(e['id'], p['start_ad'], p['end_ad'], bool(e['ot_eligible']), night=night_on)
                minutes = sum(x['min'] for x in slips)
                if minutes:
                    both.append(f"{e['emp_code']}: {_hours(minutes)} of approved overtime and an OT input of NPR {typed[e['id']]}")
        if both:
            warnings.append({'code': 'ot_two_sources', 'count': len(both), 'employees': both,
                             'message': 'These employees have approved overtime from attendance and an OT one-time input. '
                                        'The run pays both; remove the input if it pays the same hours'})
    from empora.expenses.payroll import payout_preview, preview_message
    assigned = [e['id'] for e in emps if e['assignment']]
    payouts = payout_preview(company_id, run['id'], run['run_type'], assigned)
    if payouts['count'] > 0:
        warnings.append({'code': 'expense_payouts', 'message': preview_message(payouts), 'count': payouts['count'],
                         'employees': payouts['employees']})

    if run['run_type'] == RunType.REGULAR:
        # Late-arrival penalties of this month that HR has not applied yet (Attendance, Late penalties).
        from empora.attendance_tools.services import extras_policy, penalty_preview
        rule = extras_policy(company_id)['latePenalty']
        if rule.get('enabled') and rule.get('style') != 'count':
            # The Progressive and Direct Cut-Off calculations reach payroll only when HR sends them (Rigo "Send to
            # Payroll"): say when the month is not calculated or its penalty days are not sent.
            from empora.attendance_tools.late_penalty import preflight_warnings
            warnings.extend(preflight_warnings(company_id, p['bs_year'], p['bs_month']))
        elif rule.get('enabled'):
            due = [ln for ln in penalty_preview(company_id, p['bs_year'], p['bs_month'], rule)
                   if ln['penaltyDays'] > 0 and not ln['applied']]
            if due:
                warnings.append({'code': 'late_penalties_pending', 'message': 'Late-arrival penalties for this month have not been applied yet',
                                 'count': len(due), 'employees': [f"{ln['empCode']}: {ln['lateDays']} late days" for ln in due]})
    # Year-end leave encashment waiting for these people (LV-3): paid here, or to be included on the Inputs step.
    from empora.leave import encashment_lines
    leave_encash = encashment_lines.preflight_warning(company_id, run, assigned)
    if leave_encash:
        warnings.append(leave_encash)
    warnings.extend(hold_preflight(company_id, run, assigned))
    # A statutory version that would apply to this period but is not approved is ignored by compute (SEC-A-01).
    pending_rules = pending_in_force(p['end_ad'])
    if pending_rules:
        warnings.append({'code': 'statutory_rules_pending',
                         'message': 'Statutory rule versions waiting for platform approval are not used for this period',
                         'count': len(pending_rules),
                         'rules': [f"{r['rule_key']} from {r['valid_from_ad']}" for r in pending_rules]})

    # The month's own provenance (empora/core/bs_months.py, bs_calendar_month): projected while no official source
    # gives its length.
    from empora.core.bs_months import month_status
    cal = month_status(p['bs_year'], p['bs_month'])
    if cal['projected']:
        warnings.append({'code': 'projected_calendar',
                         'message': f"BS {p['bs_year']}-{p['bs_month']:02d} ({cal['label']}) is a projected month, not official: "
                                    f"{cal['note']} This period's dates and number of days ({p['start_ad']} to {p['end_ad']}, "
                                    f"{p['days']} days) may change. Check them against the official patro before locking."})

    joiners = [e['emp_code'] for e in emps if e['join_date'] and p['start_ad'] <= e['join_date'] <= p['end_ad']]
    leavers = [e['emp_code'] for e in emps if e['exit_date'] and p['start_ad'] <= e['exit_date'] <= p['end_ad']]
    # Ashadh: Rigo's Year End Payroll Approval checks (PP-28), kept with the pre-flight for the Approve step.
    from .year_end import year_end_checks
    year_end = year_end_checks(company_id, run, p, emps)
    return {'ok': not blockers, 'blockers': blockers, 'warnings': warnings, **({'yearEnd': year_end} if year_end else {}),
            'info': {'employees': len(emps), 'joiners': joiners, 'leavers': leavers,
                     'stopped': pay_stops.stopped_in(company_id, p['start_ad'], p['end_ad']),
                     'payChanges': {'approved': len(events['approved']), 'pending': len(events['pending'])},
                     'period': {'bsYear': p['bs_year'], 'bsMonth': p['bs_month'], 'startAd': p['start_ad'], 'endAd': p['end_ad'], 'days': p['days']}}}


# ---------------------------------------------------------------- compute (plan §11.1, §13.6 step 3)

def blend_segments(segments: list[dict]) -> dict[str, str]:
    """
    A salary revision inside the period: blend every overlapping assignment's base amounts by the days each one covers,
    so 69,500 for 15 days and 60,000 for 16 days pays the day-weighted figure rather than the newest amount.
    """
    total = sum(sg['days'] for sg in segments)
    if not total:
        return segments[-1]['base_amounts'] if segments else {}
    codes: list[str] = []
    for sg in segments:
        for c in sg['base_amounts']:
            if c not in codes:
                codes.append(c)
    out: dict[str, str] = {}
    with localcontext(ENGINE_CONTEXT):
        for code in codes:
            acc = D(0)
            for sg in segments:
                acc = acc + D(sg['base_amounts'].get(code, 0)) * D(sg['days'])
            out[code] = to_fixed(to_dp(acc / D(total), 2), 2)
    return out


def _days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _dates_after(a: str, b: str) -> list[str]:
    """The ISO days after `a` up to `b`."""
    out, d = [], date.fromisoformat(a) + timedelta(days=1)
    while d <= date.fromisoformat(b):
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _add_days(a: str, n: int) -> str:
    return (date.fromisoformat(a) + timedelta(days=n)).isoformat()


def months_between(from_ad: str, to_ad: str) -> int:
    """Whole months between two dates (30.44 days each, halves up), at least 0."""
    return max(0, round_half_up(_days_between(from_ad, to_ad) / 30.44))


def compute_run(company_id: str, run_id: str, actor_id: str, override: dict | None = None) -> dict:
    run = get_run(company_id, run_id)
    if run['status'] not in COMPUTABLE:
        raise ConflictError(f"run is {run['status']}; cannot compute")
    pf = preflight(company_id, run)
    if not pf['ok']:
        # Blockers stop the run unless HR explicitly overrides with a reason (plan §13.6); the override is audited.
        roles = (override or {}).get('roles') or ()
        can_override = bool(override and len(override['reason'].strip()) >= 5 and ('hr' in roles or 'admin' in roles))
        if not can_override:
            runs(company_id).filter(pk=run['id']).update(status=RunStatus.PREFLIGHT_FAILED, preflight=pf)
            raise ConflictError('pre-flight blockers must be resolved before computing (HR may override with a reason)', pf)
        pf['info'] = {**pf['info'], 'override': {'reason': override['reason'], 'by': actor_id, 'at': iso_ms(datetime.now(timezone.utc))}}
        audit('preflight_override', 'payroll_run', actor_id=actor_id, row_id=run['id'],
              after={'reason': override['reason'], 'blockers': [b['code'] for b in pf['blockers']]})
    try:
        with transaction.atomic():
            out = _compute(company_id, run, actor_id, pf)
            # Calculating again needs the review signed off again (PP-22).
            run_steps.clear(company_id, run['id'], 'review')
            return out
    except calc_errors.CalculationErrors as e:
        # Every employee whose pay cannot be worked out, in one answer; nothing was written (PP-11).
        raise calc_errors.refuse(e.errors) from None
    except (PayrollError, FormulaError) as e:
        raise UnprocessableError(str(e))


_HALF_LEAVE = [{'kind': 'HalfDayLeave'}]
_UNPAID = [{'kind': 'UnpaidLeave'}]
_UNPAID_DAY_OFF = [{'kind': 'UnpaidDayOff'}]
_ONE, _HALF = Value(Decimal('1')), Value(Decimal('0.5'))
# Days of loss of pay in the attendance of the period: absences, half days and unpaid leave, with the weekly offs and
# holidays an unpaid leave charged (B8).
LOSS_OF_PAY = Coalesce(Sum(Case(
    When(status=Day.ABSENT, flags__contains=_HALF_LEAVE, then=Case(When(flags__contains=_UNPAID, then=_ONE), default=_HALF)),
    When(status=Day.ABSENT, then=_ONE),
    When(status=Day.HALF_DAY, then=_HALF),
    When(status=Day.ON_LEAVE, flags__contains=_UNPAID, then=_ONE),
    When(status=Day.HALF_DAY_LEAVE, flags__contains=_UNPAID, then=_HALF),
    When(status__in=(Day.WEEKLY_OFF, Day.HOLIDAY), flags__contains=_UNPAID_DAY_OFF, then=_ONE),
    default=Value(Decimal('0')), output_field=DecimalField())), Value(Decimal('0')), output_field=DecimalField())
# The same for someone whose attendance rules say No Absent Deduction (attendance_tools/rules.py, Rigo's Attendance
# Permission and Rules): Absent and HalfDay days cost nothing; unpaid leave still does.
LOSS_OF_PAY_NO_ABSENT = Coalesce(Sum(Case(
    When(Q(status=Day.ABSENT) & Q(flags__contains=_HALF_LEAVE) & Q(flags__contains=_UNPAID), then=_HALF),
    When(status__in=(Day.ABSENT, Day.HALF_DAY), then=Value(Decimal('0'))),
    When(status=Day.ON_LEAVE, flags__contains=_UNPAID, then=_ONE),
    When(status=Day.HALF_DAY_LEAVE, flags__contains=_UNPAID, then=_HALF),
    When(status__in=(Day.WEEKLY_OFF, Day.HOLIDAY), flags__contains=_UNPAID_DAY_OFF, then=_ONE),
    default=Value(Decimal('0')), output_field=DecimalField())), Value(Decimal('0')), output_field=DecimalField())


def _zero_money():
    return Value(Decimal('0'), output_field=MONEY)


def year_to_date(employee_id: str, fy_start_ad: str, last_start_ad: str, *, exclude_run: str | None = None,
                 inclusive: bool = True) -> dict:
    """Totals of the employee's locked payslips this fiscal year up to a period start: taxable, TDS, employee
    retirement contributions, employer statutory, gross, and whether a festival allowance was paid (strings)."""
    slips = in_fiscal_window(locked_payslips().filter(employee_id=employee_id), fy_start_ad, last_start_ad, inclusive=inclusive)
    if exclude_run:
        slips = slips.exclude(run_id=exclude_run)
    totals = slips.aggregate(taxable=Coalesce(Sum('taxable'), _zero_money()), tds=Coalesce(Sum('tds'), _zero_money()),
                             er=Coalesce(Sum('employer_statutory'), _zero_money()), gross=Coalesce(Sum('gross'), _zero_money()))
    lines = PayslipLine.objects.filter(payslip__in=slips).aggregate(
        ee=Coalesce(Sum('amount', filter=Q(component_code__in=RETIREMENT_EE) | Q(basis__retirementFund=True)), _zero_money()),
        festival=Count('id', filter=Q(component_code='FESTIVAL')))
    # The SST withheld (PR-2): each payslip's own split, or its estimate for one from before the split.
    sst = D(0)
    for tds, tax in slips.values_list('tds', 'inputs_snapshot__result__tax'):
        sst = sst + sst_part(tds, tax)
    return {**{k: str(v) for k, v in totals.items()}, 'ee': str(lines['ee']), 'festival': lines['festival'] > 0,
            'sst': fx(sst)}


def verified_declaration(employee_id: str, fiscal_year_start: int) -> dict | None:
    """The verified tax declaration of the year, amounts as strings."""
    d = (TaxDeclaration.objects.filter(employee_id=employee_id, fiscal_year_start=fiscal_year_start, status=TaxDeclaration.Status.VERIFIED)
         .values(*DECL_AMOUNTS, 'cit_from_month').first())
    if d:
        for k in DECL_AMOUNTS:
            d[k] = str(d[k]) if d[k] is not None else None
    return d


# Runs that pay overtime: the regular run, and a final settlement (a leaver's approved overtime is never lost).
OT_RUNS = (RunType.REGULAR, RunType.FINAL_SETTLEMENT)


def _attendance(employee_id: str, from_: str, to: str, no_absent_deduction: bool = False) -> dict:
    """Loss-of-pay days, Unscheduled days, and days up to today with no attendance record, in [from, to]."""
    now = completeness.today()
    a = latest_days().filter(employee_id=employee_id, local_date__range=(from_, to)).aggregate(
        lop=LOSS_OF_PAY_NO_ABSENT if no_absent_deduction else LOSS_OF_PAY,
        unscheduled=Count('id', filter=Q(status=Day.UNSCHEDULED)), rows=Count('id', filter=Q(local_date__lte=now)))
    past = _days_between(from_, min(to, now)) + 1 if from_ <= now else 0
    # Unpaid leave taken by the hour (LV-5): its fraction of a day (hours / hours in a leave day) is loss of pay too.
    # Tenancy: one employee of active_employees(company_id).
    hourly = (LeaveRequest.objects.filter(employee_id=employee_id, status=LeaveRequest.Status.APPROVED, from_time__isnull=False,
                                          leave_type__paid=False, from_date__range=(from_, to))
              .aggregate(s=Coalesce(Sum('days_requested'), Value(Decimal('0')), output_field=DecimalField())))['s']
    return {'lop': a['lop'] + hourly, 'unscheduled': a['unscheduled'], 'missing': max(0, past - a['rows'])}


def _attendance_in(employee_id: str, windows: list[tuple[str, str]], no_absent_deduction: bool = False) -> dict:
    """_attendance summed over several windows (the days of a month not stopped)."""
    out = {'lop': D(0), 'unscheduled': 0, 'missing': 0}
    for a, b in windows:
        x = _attendance(employee_id, a, b, no_absent_deduction)
        out = {'lop': out['lop'] + D(x['lop'] or 0), 'unscheduled': out['unscheduled'] + x['unscheduled'],
               'missing': out['missing'] + x['missing']}
    return out


def changes_waiting(company_id: str, ids, p: dict) -> int:
    """Hand-entered attendance (manual punches, uploads) past the daily limits that waits for a second HR user
    (SEC-C-03) and touches one of the run's employees on a day it pays. It reaches attendance, and pay, only once
    approved."""
    lo, hi, people = str(p['start_ad']), str(p['end_ad']), {str(i) for i in ids}
    n = 0
    for summary in (AttendanceChangeRequest.objects.for_company(company_id)
                    .filter(status=AttendanceChangeRequest.Status.PENDING).values_list('summary', flat=True)):
        summary = summary if isinstance(summary, dict) else {}
        if people & {str(e) for e in summary.get('employeeIds') or []} and any(lo <= str(d) <= hi for d in summary.get('dates') or []):
            n += 1
    return n


def late_ot_slips(qs, before: str):
    """Approved slips dated before `before` that a locked regular run of their month did not pay (approved too late
    for it). Slips of a month for which Empora ran no regular payroll (payroll outside Empora, or before it started)
    are not picked up, so the rule never pays out old history in one go."""
    ran = PayrollRun.objects.filter(company_id=OuterRef('employee__company_id'), run_type=RunType.REGULAR, locked_at__isnull=False,
                                    period__start_ad__lte=OuterRef('local_date'), period__end_ad__gte=OuterRef('local_date'))
    return qs.annotate(month_was_paid=Exists(ran)).filter(local_date__lt=before, month_was_paid=True)


def payable_ot_slips(employee_id: str, from_: str, to: str, eligible: bool, *, night: bool) -> list[dict]:
    """
    Overtime a run pays: approved slips not paid yet of the days paid, plus slips of earlier months approved after
    those months' runs were calculated (paid by the next run instead of being lost; see late_ot_slips). The run's lock
    marks exactly these slips as posted. For an employee who is not OT-eligible nothing is paid; their approved slips
    of the days paid are recorded as handled, as before. With `night` (night_premium_on), each slip carries the night
    minutes and premium rate attendance recorded for its day.
    """
    approved = OtSlip.objects.filter(employee_id=employee_id, status=OtSlip.Status.APPROVED, approved_min__gt=0)
    ids = set(approved.filter(local_date__range=(from_, to)).values_list('id', flat=True))
    if eligible:
        ids |= set(late_ot_slips(approved, from_).values_list('id', flat=True))
    out = []
    for i, m, t, d, ot in (approved.filter(pk__in=ids).order_by('local_date')
                           .values_list('id', 'approved_min', 'day_type', 'local_date', 'attendance_day__ot')):
        slip = {'id': str(i), 'min': m, 'dayType': t, 'date': iso(d)}
        minutes, rate = _night_ot(ot, m) if night else (0, None)
        if minutes:
            slip.update(nightMin=minutes, nightRate=rate)
        out.append(slip)
    return out


def night_premium_on(company_id: str) -> bool:
    """Whether the company pays the night premium: its attendance policy has the night window on with a rate above 0
    when the run is calculated. Only then does a run pay the night minutes, at the rate attendance recorded for each
    day; a rate of 0 or the window off in Settings > Attendance leaves the premium unpaid in every run calculated
    afterwards, including on overtime approved earlier (an approved slip keeps the day version it was approved from,
    which a recalculation of attendance never changes)."""
    from empora.attendance.repo import attendance_policy
    from empora.attendance.service import policy_from_settings
    ot = policy_from_settings(attendance_policy(company_id)).ot
    return bool(ot.night_window_enabled) and ot.night_premium_rate > 0


def _night_ot(ot, approved_min: int) -> tuple[int, str | None]:
    """The night overtime of one slip: the night-window minutes attendance recorded for the day (only when the
    company's night window is on, with the premium rate then in force), at most the approved overtime minutes, so the
    premium is never paid on more minutes than the overtime paid."""
    if not isinstance(ot, dict):
        return 0, None
    try:
        minutes, rate = int(ot.get('nightMinutes') or 0), D(str(ot.get('nightPremiumRate') or 0))
    except (TypeError, ValueError, ArithmeticError):
        return 0, None
    if minutes <= 0 or not rate > 0:
        return 0, None
    return min(minutes, approved_min), to_fixed(rate, 4)


def ot_split(slips: list[dict]) -> dict:
    """Engine inputs for overtime by day type and the night premium, only where they change something: all-working
    overtime without a night premium is paid as before."""
    out: dict[str, Any] = {}
    by_type: dict[str, int] = {}
    for sl in slips:
        by_type[sl['dayType']] = by_type.get(sl['dayType'], 0) + int(sl['min'])
    if any(t != 'working' and n > 0 for t, n in by_type.items()):
        out['otMinutesByDayType'] = by_type
    night = [{'minutes': int(sl['nightMin']), 'rate': sl['nightRate']} for sl in slips if sl.get('nightMin')]
    if night:
        out['nightOt'] = night
    return out


def _loans(employee_id: str, bs_year: int, bs_month: int) -> list[dict]:
    from .loans import loan_inputs
    return loan_inputs(employee_id, bs_year, bs_month)


def retirement_options(emp: dict) -> dict:
    """Retirement fund options for the engine (PS-17): Pay SSF to employee (an SSF contributor is then paid the
    employer's share as taxable pay, with nothing deducted), and a PF of a fixed amount or percentage."""
    out: dict = {}
    if emp.get('ssf_pay_to_employee') and emp.get('regime') == 'ssf':
        out.update(ssfPayToEmployee=True, regime='none')
    if emp.get('pf_method') in ('fixed', 'percent') and emp.get('pf_value') is not None:
        out.update(pfMethod=emp['pf_method'], pfValue=str(emp['pf_value']), pfBaseCodes=list(emp.get('pf_base_codes') or ['BASIC']))
    return out


def _reviewed_loans(loans: list[dict], decided: dict) -> list[dict]:
    """The loans a settlement recovers after the review: a loan HR split recovers only its payroll part (none when 0)."""
    out = []
    for ln in loans:
        if ln['id'] in decided:
            take = min(D(ln['remaining']), D(decided[ln['id']] or 0))
            if take <= 0:
                continue
            ln = {**ln, 'remaining': fx(take)}
        out.append(ln)
    return out


def _inputs(run_id: str, employee_id: str) -> list[dict]:
    out = []
    for i in (PayrollInput.objects.filter(run_id=run_id, employee_id=employee_id).order_by('created_at', 'id')
              .values('component_code', 'amount', 'units', 'note')):
        item = {'code': i['component_code'], 'amount': str(i['amount'])}
        if i['units'] is not None:
            item['units'] = str(i['units'])
        if i['note']:
            item['note'] = i['note']
        out.append(item)
    return out


def _regular_locked(employee_id: str, period_id: str) -> bool:
    """Whether a locked regular payslip of this period pays the employee (its pay is then in the year-to-date)."""
    return locked_payslips().filter(employee_id=employee_id, run__run_type=RunType.REGULAR, run__period_id=period_id).exists()


def _recurring_reference(employee_id: str, fy_start_ad: str, last_start_ad: str) -> dict | None:
    """The tax figures of the latest locked regular payslip this year (one-off runs project from them)."""
    t = (in_fiscal_window(locked_payslips().filter(employee_id=employee_id, run__run_type=RunType.REGULAR), fy_start_ad, last_start_ad)
         .order_by('-run__period__start_ad', '-run__locked_at').values_list('inputs_snapshot__result__tax', flat=True).first())
    if t and t.get('recurringTaxable'):
        return {'taxable': t['recurringTaxable'], 'retirement': t.get('recurringRetirement') or '0'}
    return None


def _festival_context(emp: dict, run_fy, settled_fy, run_id: str, settled_start: str) -> tuple[bool, int] | None:
    """A settlement paid in a later fiscal year than the exit: the festival allowance entitlement belongs to the year the
    employee left in (paid already that year? months of service in that year)."""
    if settled_fy.start_year == run_fy.start_year:
        return None
    y = year_to_date(emp['id'], settled_fy.start_ad, settled_start, exclude_run=run_id)
    ob = opening_balance(emp['id'], settled_fy.start_year)
    paid = bool(y['festival'] or (ob and ob['festival_paid']))
    service_from = emp['join_date'] if emp['join_date'] and emp['join_date'] > settled_fy.start_ad else settled_fy.start_ad
    service_to = emp['exit_date'] if emp['exit_date'] and emp['exit_date'] < settled_fy.end_ad else settled_fy.end_ad
    months = (12 if service_from == settled_fy.start_ad and service_to == settled_fy.end_ad
              else min(12, max(1, months_between(service_from, service_to))))
    return paid, months


def _compute(company_id: str, run: dict, actor_id: str, pf: dict) -> dict:
    from empora.attendance_tools.late_penalty import payroll_penalty_days
    from empora.attendance_tools.rules import ids_with
    from empora.attendance_tools.services import penalty_unpaid_days
    from empora.expenses.payroll import claim_payouts, release_run_payouts, with_payout_components
    from empora.leave import encashment_lines

    run_id = run['id']
    p = get_period(company_id, run['period_id'])
    # The days paid: the month of the exit for a final settlement (it may be before the run's period), the run's own
    # period otherwise. Tax, year-to-date, loans and statutory rules follow the run's period (when the pay is made).
    pp = pay_period(company_id, run, p)
    pp_label = f"{bs_month_name(pp['bs_year'], pp['bs_month'])} {pp['bs_year']}"
    policy = payroll_policy(company_id)
    night_on = night_premium_on(company_id)
    rules, rule_ids = resolve_rules(p['end_ad'])
    fy = fiscal_year_of(ad_to_bs(p['start_ad']))
    settled_fy = fiscal_year_of(ad_to_bs(pp['start_ad']))
    month_index = ((p['bs_month'] - 4 + 12) % 12) + 1
    emps = active_employees(company_id, pp, run)
    # The remote area deduction pro-rated by the days this fiscal year at a class: on each day the better of the
    # remote-area posting (PR-23) and the work site (AT-19); the others keep their profile class.
    from .remote_area import for_tax as remote_area_days
    remote_days = remote_area_days(company_id, [e['id'] for e in emps], fy)
    # Rigo's "Tax paid as" (Accounts & Tax, PS-13) is the tax band where it is set; blank follows marital status.
    tax_paid_as = pay_profile.tax_status(company_id, [e['id'] for e in emps])
    # Children's education fees of approved entries this fiscal year (PP-4): the engine deducts them under the rule.
    fees_paid = education_fee.totals(company_id, [e['id'] for e in emps], fy.start_year)
    # Shift and night allowances of the days paid, and where each person worked (docs/industrial-baseline.md §6, §1).
    from empora.workforce import allowances
    alw_rules = (allowances.rules_in_force(company_id, date.fromisoformat(pp['start_ad']), date.fromisoformat(pp['end_ad']))
                 if run['run_type'] in OT_RUNS else [])
    placed = run_placements(company_id, emps, pp['end_ad'])
    prev = previous_nets(company_id, run)
    # Festival allowance rules (PS-4): each employee's amount under the rule that covers them, for the salary runs.
    from . import festival
    fest = (festival.for_run(company_id, fy.start_year, [str(e['id']) for e in emps])
            if run['run_type'] == RunType.REGULAR else {})
    # Children education allowance (PS-24): amount × eligible children on the salary runs, when the rule is on.
    from . import child_education
    child_edu = (child_education.run_lines(company_id, [e['id'] for e in emps], fy.start_year, date.fromisoformat(pp['end_ad']))
                 if run['run_type'] == RunType.REGULAR else {})
    child_edu_head = child_education.head_def(company_id, next(iter(child_edu.values()))['code']) if child_edu else None

    # Heads from the defined pay matrix (PS-25): the cell for each person's level and grade in the version in force on
    # the period's last day, put in the salary amounts (and in each salary segment that takes the head).
    from . import pay_matrix
    grades = {str(i): g for i, g in Employee.objects.for_company(company_id).filter(pk__in=[e['id'] for e in emps]).values_list('id', 'grade')}
    pays_salary = run['run_type'] in (RunType.REGULAR, RunType.FINAL_SETTLEMENT)
    matrix, matrix_problems = pay_matrix.amounts_for(company_id, {
        str(e['id']): (sorted({c for sg in (e['segments'] or []) for c in sg.get('matrix_codes', [])}
                              | set(e['assignment'].get('matrix_codes') or [])),
                       (placed.get(e['id']) or {}).get('jobLevel'), grades.get(e['id']), e['emp_code'])
        for e in emps if e['assignment'] and pays_salary}, date.fromisoformat(pp['end_ad']))
    if matrix_problems:
        raise ConflictError('the pay matrix has no amount for: ' + '; '.join(matrix_problems[:5])
                            + (f' (and {len(matrix_problems) - 5} more)' if len(matrix_problems) > 5 else '')
                            + '. Add the cells on Payroll › Defined pay matrix, or correct the level or grade.')
    no_absent = ids_with(company_id, 'no_absent_deduction')
    # Deducted days of the people on manual attendance with a record for the month (AT-21, Rigo's Manual Attendance
    # Record): the month's loss of pay in place of their attendance days.
    from empora.attendance_tools.manual_month import deducted_days_by_employee, record_ot_minutes
    from empora.ot import types as ot_types
    from empora.workforce import allowance_requests

    from . import cit_plans, insurance
    manual_deducted = deducted_days_by_employee(company_id, pp['bs_year'], pp['bs_month'])

    results: list[dict] = []
    errors: list[dict] = []
    paid_back: list[str] = []
    arrears_rows: list[dict] = []
    cache: dict[str, list[dict]] = {}
    is_final = run['run_type'] == RunType.FINAL_SETTLEMENT
    # Heads given to one person alone for the month (PS-8).
    own_heads = pay_heads.lines_for_month(company_id, pp['bs_year'], pp['bs_month'])

    PayslipLine.objects.filter(payslip__run_id=run_id).delete()
    Payslip.objects.filter(run_id=run_id).delete()
    release_run_payouts(run_id)
    release_run_claims(run_id)
    encashment_lines.release_run(company_id, run_id)
    with localcontext(ENGINE_CONTEXT):
        for emp in emps:
            if not emp['assignment']:
                continue
            sv = str(emp['assignment']['structure_version_id'])
            components = cache.get(sv)
            if components is None:
                components = components_for(company_id, sv)
                cache[sv] = components
            # Employment window inside the days paid.
            from_ = emp['join_date'] if emp['join_date'] and emp['join_date'] > pp['start_ad'] else pp['start_ad']
            to = emp['exit_date'] if emp['exit_date'] and emp['exit_date'] < pp['end_ad'] else pp['end_ad']
            employed_days = _days_between(from_, to) + 1
            windows = pay_stops.paid_windows(from_, to, emp.get('stops'))
            if windows != [(from_, to)]:
                # Pay stopped for part of the month (PP-5): only the days not stopped are employed days.
                employed_days = sum(_days_between(a, b) + 1 for a, b in windows)
                if windows:
                    from_, to = windows[0][0], windows[-1][1]
            # Only regular and final-settlement runs carry the salary itself; every other run type pays one-time lines
            # only. A final settlement whose month a locked regular run already paid carries the settlement items only,
            # so the same days are never paid twice (audit 05 §4.1).
            paid_by = settlement.regular_payslip(company_id, emp['id'], pp['id']) if is_final else None
            carries_salary = run['run_type'] == RunType.REGULAR or (is_final and not paid_by)
            # A regular run counts loss of pay up to the attendance cut-off; later days are paid as worked and carried
            # to the next run, which deducts their loss of pay as the previous period's (AT-4).
            lop_to = min(to, salary_attendance.cutoff_of(pp)) if run['run_type'] == RunType.REGULAR else to
            # The days paid (not stopped, PP-5) up to the cut-off; absent days not deducted for some people (AT-5).
            lop_windows = [(a, min(b, lop_to)) for a, b in windows if a <= lop_to]
            no_abs = str(emp['id']) in no_absent
            att = (_attendance(emp['id'], *lop_windows[0], no_abs) if len(lop_windows) == 1 else
                   _attendance_in(emp['id'], lop_windows, no_abs))
            carried_in = salary_attendance.previous_lop(company_id, run, pp, emp['id'], no_abs) if carries_salary else None
            # Unpaid days from an applied late-arrival penalty for this BS month count as loss of pay on the salary run.
            penalty = D(str(penalty_unpaid_days(emp['id'], pp['bs_year'], pp['bs_month']))) if carries_salary else D(0)
            # Penalty days HR sent to payroll from a Progressive or Direct Cut-Off calculation: as in Rigo's pay
            # calculation, every income head is reduced by them pro rata (engines/payroll/compute.py), apart from the
            # loss of pay.
            penalty_days = (D(str(payroll_penalty_days(company_id, emp['id'], pp['bs_year'], pp['bs_month'])))
                            if carries_salary else D(0))
            # Working days nothing scheduled are unpaid only where the company decided so (SEC-C-05); 'paid', and an
            # 'undecided' that HR overrode at pre-flight, pay them as before.
            unscheduled = att['unscheduled'] if carries_salary else 0
            missing = att['missing'] if carries_salary else 0
            manual = manual_deducted.get(str(emp['id'])) if carries_salary else None
            if manual is not None:
                unscheduled = missing = 0
                att = {**att, 'lop': min(D(manual), D(employed_days))}
            unscheduled_lop = D(unscheduled) if policy['unscheduledDays'] == 'unpaid' else D(0)
            lop = D(att['lop'] or 0) + penalty + unscheduled_lop + (D(carried_in['days']) if carried_in else D(0))
            paid_days = D(employed_days) - lop
            ot_slips = (payable_ot_slips(emp['id'], from_, to, bool(emp['ot_eligible']), night=night_on)
                        if run['run_type'] in OT_RUNS else [])
            # Overtime whose day has an approved request with an overtime type is paid by its type (AT-17), the rest as
            # before; the lock posts every slip either way.
            ot_types.tag_slips(company_id, emp['id'], ot_slips)
            plain_slips = [s for s in ot_slips if not s.get('otTypeId')]
            ot_hours = to_dp(D(sum(s['min'] for s in plain_slips)) / D(60), 2)

            # Year-to-date from every LOCKED payslip of this fiscal year, including other runs of the same period.
            y = year_to_date(emp['id'], fy.start_ad, p['start_ad'], exclude_run=run_id)
            # Income and tax from before Empora ran this employee's payroll this fiscal year.
            ob = opening_balance(emp['id'], fy.start_year)
            if ob:
                y['taxable'] = fx(D(y['taxable']) + D(ob['taxable']))
                y['tds'] = fx(D(y['tds']) + D(ob['tds_paid']) + D(ob['sst_paid']))
                y['sst'] = fx(D(y['sst']) + D(ob['sst_paid']))
                y['gross'] = fx(D(y['gross']) + D(ob['gross']))
                y['ee'] = fx(D(y['ee']) + D(ob['retirement_employee']))
                y['er'] = fx(D(y['er']) + D(ob['retirement_employer']))
                y['festival'] = bool(y['festival'] or ob['festival_paid'])
            # One-off runs have no salary lines, so the projection borrows the latest locked regular payslip's recurring figures.
            recurring_override = None if carries_salary else _recurring_reference(emp['id'], fy.start_ad, p['start_ad'])
            dcl = verified_declaration(emp['id'], fy.start_year)
            loan_inputs = _loans(emp['id'], p['bs_year'], p['bs_month'])
            if loan_inputs and (run['run_type'] == RunType.REGULAR or is_final):
                # Each loan or advance scheme is recovered on its own head (PS-10), listed or not in the structure.
                from .loans import with_loan_components
                components = with_loan_components(company_id, components, loan_inputs)
            inputs = _inputs(run_id, emp['id'])
            # Approved expense claims and travel settlements: paid (or recovered) once, as non-taxable one-time lines.
            payouts = claim_payouts(company_id, run_id, run['run_type'], emp['id'])
            if payouts:
                inputs.extend(payouts)
                components = with_payout_components(company_id, components, payouts)
            ce = child_edu.get(str(emp['id'])) if carries_salary and child_edu_head else None
            if ce:
                inputs.append(ce)
                if not any(c['code'] == ce['code'] for c in components):
                    components = [*components, child_edu_head]
            # Pay held in an earlier run and released through this one: paid once, not taxed again.
            releases = claim_releases(company_id, run_id, run['run_type'], emp['id'])
            if releases:
                inputs.extend(releases)
                components = with_release_component(company_id, components)
            options = retirement_options(emp)
            if 'pfMethod' in options and carries_salary:
                components = with_pf_component(company_id, components)
            # Additional SSF (PP-3): the month's voluntary amount on its own line, in runs that pay the month's salary.
            extra_ssf = ssf_additional.pay_inputs(company_id, emp, pp['bs_year'], pp['bs_month']) if carries_salary else []
            if extra_ssf:
                inputs.extend(extra_ssf)
                components = ssf_additional.with_component(components)
            # For tax it is a retirement contribution: the year's total joins the declared other retirement (once a year).
            other_retirement = D((dcl or {}).get('other_retirement_annual') or '0')
            if emp.get('regime') == Employee.Regime.SSF:
                other_retirement = other_retirement + ssf_additional.fy_total(company_id, emp['id'], fy.start_year)

            # Festival allowance proration (Sec 37(3)): months of service inside the fiscal year.
            service_from = emp['join_date'] if emp['join_date'] and emp['join_date'] > fy.start_ad else fy.start_ad
            service_to = emp['exit_date'] if emp['exit_date'] and emp['exit_date'] < fy.end_ad else fy.end_ad
            off_service = pay_stops.deducted_days(company_id, emp['id'], service_from, service_to) if emp.get('stops') is not None else 0
            if off_service:
                service_to = max(service_from, _add_days(service_to, -off_service))
            extras: dict[str, Any] = {
                'monthsOfServiceInFy': 12 if service_from == fy.start_ad and service_to == fy.end_ad
                else min(12, max(1, months_between(service_from, service_to))),
            }
            if recurring_override:
                extras['recurringOverride'] = recurring_override
            if policy['femaleRebateAll']:
                extras['femaleRebateAllFemale'] = True
            if not carries_salary and not is_final:
                # An add-on run withholds the tax its own pay causes, never a share of the salary's tax (PS-1, B19).
                tr = run['params'].get('taxRecovery')
                extras['addOnTaxRecovery'] = tr if tr in ('full', 'distribute', 'defer') else policy['addOnTaxRecovery']
                # Paid before this month's regular payslip is locked: the projection counts this month's salary too.
                if not _regular_locked(emp['id'], p['id']):
                    extras['projectCurrentMonth'] = True
            mx = matrix.get(str(emp['id'])) or {}
            base = {**emp['assignment']['base_amounts'], **{c: mx[c] for c in emp['assignment'].get('matrix_codes') or [] if c in mx}}
            balances: list[dict] = []
            review = None
            # Year-end leave encashment waiting for this person (LV-3): a final settlement always pays it, a regular
            # run when HR included it; the lock marks exactly these lines paid (their days left the ledger at year end).
            ye_lines = encashment_lines.claim(company_id, run, emp['id'])
            ye_days = D(0)
            for x in ye_lines:
                ye_days = ye_days + D(x['days'])
            if is_final:
                # The exit's settlement review (EV-6): the leave days, loan recoveries, other recoveries and head
                # amounts HR decided; without one, all encashable leave is paid and every loan recovered in full.
                from empora.lifecycle import settlement_review
                review = settlement_review.for_run(company_id, emp['id'])
                if review:
                    loan_inputs = _reviewed_loans(loan_inputs, review['loans'])
                    if review['recoveries']:
                        inputs.extend(review['recoveries'])
                        components = settlement_review.with_recovery_component(company_id, components)
                    if review['heads']:
                        extras['headOverrides'] = review['heads']
                # Encashable leave per type at the time of calculation; the lock debits exactly these days (net of any
                # overdrawn type, as the amount paid is).
                balances = settlement.leave_balances(emp['id'], review['leave'] if review else None)
                enc = D(0)
                for b_ in balances:
                    enc = enc + D(b_['days'])
                extras['isFinalSettlement'] = True
                extras['recoverLoansInFull'] = True
                extras['deductFullTaxNow'] = True
                extras['leaveEncashDays'] = fx(enc + ye_days)
                # One rule for the divisor (PR-6, B22): 'fixed_30' divides by 30 in any month.
                extras['leaveEncashDivisor'] = encashment_divisor(policy['encashmentDivisor'], pp['days'])
                festival_paid = bool(y['festival'])
                other_year = _festival_context(emp, fy, settled_fy, run_id, pp['start_ad'])
                if other_year:
                    festival_paid, extras['monthsOfServiceInFy'] = other_year
                extras['forceFestivalAllowance'] = not festival_paid
                if not carries_salary and base.get('BASIC') is not None:
                    extras['settlementBasic'] = fx(base['BASIC'])
                notice = run['params'].get('noticePay')
                if isinstance(notice, str) and not D(notice).is_zero():
                    inputs.append({'code': 'NOTICE_PAY', 'amount': fx(notice)} if D(notice) > 0
                                  else {'code': 'NOTICE_DEDUCTION', 'amount': fx(abs(D(notice)))})
            if ye_lines and not is_final:
                extras['leaveEncashDays'] = fx(ye_days)
                extras['leaveEncashDivisor'] = encashment_divisor(policy['encashmentDivisor'], pp['days'])
            if ye_lines and not any(c['code'] == 'LEAVE_ENCASH' for c in components):
                components = [*components, *component_rows(company_id, ['LEAVE_ENCASH'])]
            # Segments are clipped to the employment window so a joiner's single assignment is not diluted.
            segs = []
            for sg in emp['segments'] or []:
                if sg.get('matrix_codes'):
                    sg = {**sg, 'base_amounts': {**sg['base_amounts'], **{c: mx[c] for c in sg['matrix_codes'] if c in mx}}}
                start = sg['from'] if sg['from'] > from_ else from_
                end_excl = _add_days(sg['from'], sg['days'])
                stop = end_excl if end_excl <= to else _add_days(to, 1)
                days = max(0, _days_between(start, stop))
                if days > 0:
                    segs.append({**sg, 'from': start, 'days': days})
            revised = carries_salary and len(segs) > 1
            base_amounts = {} if not carries_salary else blend_segments(segs) if revised else base
            if carries_salary and own_heads.get(str(emp['id'])):
                components, base_amounts = pay_heads.with_lines(company_id, components, base_amounts, own_heads[str(emp['id'])])
            if revised and base.get('BASIC') is not None:
                extras['lastBasic'] = fx(base['BASIC'])
            # A daily or hourly wage: the days or hours paid (docs/industrial-baseline.md §6). A settlement carrying no
            # salary days still pays late overtime at the wage's hourly rate.
            if carries_salary and mixed_wage(segs):
                errors.append(calc_errors.wage_change(emp, ConflictError(
                    f'the salary changes to, from or within a daily or hourly wage inside {pp_label}')))
                continue
            wage_basis = emp['assignment'].get('wage_basis') or 'monthly'
            wage_in = None
            if wage_basis != 'monthly' and (carries_salary or is_final):
                units = wage_units(emp['id'], wage_basis, from_, to, paid_days, policy) if carries_salary else D(0)
                wage_in = {'basis': wage_basis, 'rate': emp['assignment']['wage_rate'], 'units': to_fixed(units, 2),
                           'hoursPerDay': policy['dailyWageHours']}
            alw = None
            if carries_salary and alw_rules:
                hourly_wage, day_wage = wage_rates(emp['assignment'], base_amounts, policy)
                # Minutes the run pays the overtime night premium on earn no night allowance as well.
                night_ot = ({s['date']: int(s['nightMin']) for s in ot_slips if s.get('nightMin')}
                            if emp['ot_eligible'] else {})
                alw = allowances.for_payslip(company_id, alw_rules, emp['id'], from_, to, hourly=hourly_wage, day=day_wage,
                                             night_ot=night_ot, components=components)
                if alw:
                    inputs.extend(alw['inputs'])
                    components = alw['components']
            fr = fest.get(str(emp['id']))
            if fr and carries_salary and not is_final:
                extras['festivalRule'] = fr
                # Its estimate is projected in the year's tax from the start of the year until it is paid.
                extras['festivalLater'] = fr['amount']
            # Approved allowance requests (PS-23): the next run of a period their dates have begun in, or the month HR
            # posted them to.
            alw_req = None
            if run['run_type'] in OT_RUNS:
                _, day_wage_r = wage_rates(emp['assignment'], base_amounts or base, policy)
                alw_req = allowance_requests.for_payslip(company_id, emp['id'], pp, day=day_wage_r, components=components)
                if alw_req:
                    inputs.extend(alw_req['inputs'])
                    components = alw_req['components']
            # Overtime paid by type (AT-17): the typed slips, and a manual attendance record's overtime hours by type.
            typed_ot = None
            if run['run_type'] in OT_RUNS and emp['ot_eligible']:
                by_type: dict[str, int] = {}
                for s in ot_slips:
                    if s.get('otTypeId'):
                        by_type[s['otTypeId']] = by_type.get(s['otTypeId'], 0) + int(s['min'])
                if manual is not None:
                    for t, m in record_ot_minutes(company_id, emp['id'], pp['bs_year'], pp['bs_month']).items():
                        by_type[t] = by_type.get(t, 0) + m
                if by_type:
                    hourly_wage, _ = wage_rates(emp['assignment'], base_amounts or base, policy)
                    typed_ot = ot_types.typed_pay(company_id, by_type, hourly_wage, components)
                    if typed_ot:
                        inputs.extend(typed_ot['inputs'])
                        components = typed_ot['components']
            cit_plan = cit_plans.for_month(company_id, emp['id'], fy.start_year, month_index)
            no_cit = is_final and not carries_salary
            employee = {'id': emp['id'], 'code': emp['emp_code'], 'nameEn': emp['name_en'], 'nameNe': emp['name_ne'], 'gender': emp['gender'],
                        'maritalStatus': tax_paid_as.get(emp['id']) or emp['marital_status'], 'isResident': emp['is_resident'],
                        'regime': emp['regime'],
                        'remoteAreaClass': emp['remote_area_class'], 'disability': emp['disability'], 'otEligible': emp['ot_eligible'],
                        'festivalMonth': fr['month'] if fr and carries_salary and not is_final else emp['festival_month'],
                        'taxMode': emp.get('tax_mode') or 'slab', **options,
                        'flatTaxRate': None if emp.get('flat_tax_rate') is None else str(emp['flat_tax_rate']),
                        'remoteAreaDays': remote_days.get(str(emp['id'])),
                        # Eligible statuses (PS-16): where the person worked on the period's last employed day.
                        'workerCategory': (placed.get(emp['id']) or {}).get('workerCategory'),
                        'level': (placed.get(emp['id']) or {}).get('jobLevel'),
                        'employmentType': (placed.get(emp['id']) or {}).get('employmentType')}
            ot_text = to_fixed(ot_hours, 2) if run['run_type'] in OT_RUNS else '0'
            if carries_salary:
                # employedDays lets the engine prorate a joiner's or leaver's month correctly on the 26-day basis
                # (docs/payroll-corrections.md §3.1); payslips locked before it was passed keep their recorded input.
                attendance = {'paidDays': to_fixed(paid_days, 2), 'lopDays': to_fixed(lop, 2), 'otHours': ot_text,
                              'employedDays': to_fixed(D(employed_days), 2), **ot_split(plain_slips),
                              **({'penaltyDays': to_fixed(penalty_days, 2)} if penalty_days > 0 else {})}
            elif is_final:
                # Settlement items only: no salary days (the regular run paid them), late overtime still paid.
                attendance = {'paidDays': '0', 'lopDays': '0', 'otHours': ot_text, **ot_split(plain_slips)}
            else:
                attendance = {'paidDays': str(p['days']), 'lopDays': '0', 'otHours': '0'}
            input_: dict[str, Any] = {
                'employee': employee,
                'period': {'bsYear': pp['bs_year'], 'bsMonth': pp['bs_month'], 'daysInMonth': pp['days'], 'fiscalYearStart': fy.start_year,
                           'monthIndexInFy': month_index},
                'components': components, 'baseAmounts': base_amounts, 'inputs': inputs,
                'attendance': attendance,
                'ytd': {'taxable': y['taxable'], 'tdsPaid': y['tds'], 'retirementEmployee': y['ee'], 'retirementEmployer': y['er'],
                        'festivalPaid': bool(y['festival']), 'sstPaid': y['sst']},
                'declaration': {'lifePremium': (dcl or {}).get('life_premium') or '0', 'healthPremium': (dcl or {}).get('health_premium') or '0',
                                # CIT is a monthly contribution: a settlement after the regular run paid the month takes none.
                                # A CIT plan (PP-18) gives the month's amount, or a rate of chosen heads; else the declaration.
                                'citMonthly': '0' if no_cit else cit_plan['citMonthly'] if cit_plan else effective_cit(dcl, month_index),
                                **({'citRate': cit_plan['citRate'], 'citBaseCodes': cit_plan['citBaseCodes']}
                                   if cit_plan and 'citRate' in cit_plan and not no_cit else {}),
                                'medicalCost': (dcl or {}).get('medical_cost') or '0',
                                # Other retirement contributions: the declared ones, the year's Additional SSF (PP-3)
                                # and external CIT (paid outside payroll, never deducted from pay): the CIT plan's when
                                # the employee has one for the year (PP-18), else the declaration's (PS-17).
                                'otherRetirementAnnual': to_fixed(
                                    other_retirement + D((cit_plan['external'] or 0) if cit_plan else (dcl or {}).get('external_cit') or 0), 2),
                                'donation': (dcl or {}).get('donation') or '0',
                                # Housing insurance (declared) and children's education fees (PR-9, PP-4).
                                'housingPremium': (dcl or {}).get('housing_premium') or '0',
                                'educationFee': to_fixed(fees_paid[emp['id']], 2) if emp['id'] in fees_paid else '0',
                                **medical.engine_declaration(company_id, emp['id'], fy.start_year),
                                **donations.engine_declaration(company_id, emp['id'], fy.start_year)},
                'loans': loan_inputs if run['run_type'] == RunType.REGULAR or is_final else [], 'rules': rules, 'policy': dict(policy),
                'extras': extras,
            }
            if wage_in:
                input_['wage'] = wage_in
            # Rate heads (PS-21): days or hours from attendance where no run input gives the units.
            if carries_salary:
                given = {i['code'] for i in inputs if i.get('units') is not None}
                ru = {c['code']: to_fixed(rate_units(emp['id'], c['rateBasis'], from_, to), 2) for c in components
                      if c.get('rateBasis') in ('day', 'hour') and c['code'] not in given and c['code'] in base_amounts}
                if ru:
                    input_['rateUnits'] = ru
            # The year's active insurance policies paid by the employee give that kind's premium (PP-19).
            input_['declaration'] = insurance.with_policies(company_id, emp['id'], fy.start_year, input_['declaration'])
            if not carries_salary and run['run_type'] not in (RunType.ARREARS, RunType.BONUS) and not is_final and not inputs:
                continue  # nothing to pay in a one-off run
            arrears = None
            if run['run_type'] == RunType.ARREARS:
                try:
                    arrears = arrears_for(company_id, run, emp)
                except (PayrollError, FormulaError) as e:
                    errors.append(calc_errors.entry(emp, e))
                    continue
                if not arrears:
                    continue
                input_['inputs'] = arrears['inputs']
                # Statutory shares follow the basic pay inside the arrears; an overpayment recovered does not reverse
                # contributions already deposited (that is settled with the fund).
                if arrears['basic'] > 0:
                    extras['arrearsBasic'] = to_fixed(arrears['basic'], 2)
                arrears_rows.extend(arrears_mod.rows_from_arrears_run(company_id, emp, arrears['detail']))
            back = None
            if run['run_type'] == RunType.REGULAR and carries_salary and policy['stoppedPay'] == 'paid_on_resume':
                back = pay_stops.back_pay(company_id, emp, run, pp)
                if back:
                    input_['components'] = arrears_mod.with_arrears_head(company_id, input_['components'])
                    input_['inputs'] = [*input_['inputs'], *back['inputs']]
                    if back['basic'] > 0:
                        extras['arrearsBasic'] = to_fixed(D(extras.get('arrearsBasic') or 0) + back['basic'], 2)
                    paid_back.extend(back['stopIds'])
            regular = None
            if run['run_type'] == RunType.REGULAR and carries_salary:
                # Arrears of approved backdated changes of pay, paid once (docs/rigo-parity/07-payroll-processing.md PP-21).
                try:
                    regular = arrears_mod.for_regular_run(company_id, run, emp, pp)
                except (PayrollError, FormulaError) as e:
                    errors.append(calc_errors.entry(emp, e))
                    continue
                if regular:
                    input_['components'] = arrears_mod.with_arrears_head(company_id, input_['components'])
                    input_['inputs'] = [*input_['inputs'], *regular['inputs']]
                    if regular['basic'] > 0:
                        extras['arrearsBasic'] = to_fixed(D(extras.get('arrearsBasic') or 0) + regular['basic'], 2)
                    arrears_rows.extend(regular['rows'])
            if run['run_type'] == RunType.BONUS:
                bonus = (run['params'].get('bonusByEmployee') or {}).get(emp['id'])
                if not bonus or not D(bonus) > 0:
                    continue
                input_['inputs'] = [{'code': 'BONUS', 'amount': fx(bonus), 'note': 'Bonus Act 2030'}]
            try:
                result = compute_payslip(input_)
            except (PayrollError, FormulaError) as e:
                errors.append(calc_errors.entry(emp, e))
                continue
            if errors:
                continue  # the run is not written; only the errors are wanted now
            if alw:
                paid_as = {i['code'] for i in alw['inputs']}
                result['explain'] = [e for e in result['explain'] if e['code'] not in paid_as] + alw['explain']
            if typed_ot:
                added = set(typed_ot['codesAdded'])
                result['explain'] = [e for e in result['explain'] if e['code'] not in added] + typed_ot['explain']
            if alw_req:
                added = set(alw_req['codesAdded'])
                result['explain'] = [e for e in result['explain'] if e['code'] not in added] + alw_req['explain']
            if revised:
                parts = '; '.join(f"{', '.join(f'{c} {v}' for c, v in sg['base_amounts'].items())} for {sg['days']} days from {sg['from']}" for sg in segs)
                result['explain'].insert(0, {'code': 'SALARY_REVISION',
                                             'text': f'Salary changed during the period; base amounts are day-weighted: {parts}'})
            if arrears:
                for i, d_ in enumerate(arrears['detail']):
                    result['explain'].insert(i, {'code': 'ARREARS', 'text': d_['text']})
            if back:
                result['explain'][:0] = [{'code': 'ARREARS', 'text': t} for t in back['explain']]
            if regular:
                result['explain'][:0] = [{'code': 'ARREARS', 'text': t} for t in regular['explain']]
            if unscheduled:
                how = {'unpaid': 'are not paid (company setting, Settings > Payroll)',
                       'paid': 'are paid as worked (company setting, Settings > Payroll)'}.get(
                    policy['unscheduledDays'], 'are paid as worked: pre-flight was overridden before the company decided how '
                                               'such days are paid')
                result['explain'].insert(0, {'code': 'UNSCHEDULED',
                                             'text': f'{completeness.plural(unscheduled, "working day")} with no shift, roster '
                                                     f'or shift assignment {how}'})
            if carries_salary and penalty_days > 0:
                result['explain'].insert(0, {'code': 'LATE_PENALTY',
                                             'text': f'{to_fixed(penalty_days, 2)} penalty day(s) for late attendance in '
                                                     f'{pp_label}, sent to payroll by HR: each income head is reduced pro '
                                                     'rata'})
            if missing:
                result['explain'].insert(0, {'code': 'MISSING_ATTENDANCE',
                                             'text': f'{completeness.plural(missing)} without an attendance record are paid as '
                                                     'worked (pre-flight was overridden)'})
            if is_final:
                if paid_by:
                    text = (f'The locked regular run of {pp_label} already paid the salary up to the exit on {emp["exit_date"]}; '
                            'this payslip carries the settlement items only')
                elif pp['id'] != p['id']:
                    text = f'Final settlement for the exit on {emp["exit_date"]}: salary for {employed_days} day(s) of {pp_label}'
                else:
                    text = None
                if text:
                    result['explain'].insert(0, {'code': 'SETTLEMENT', 'text': text})
            flags = list(result['flags'])
            if revised:
                flags.append('SalaryRevised')
            if is_final and paid_by:
                flags.append('SettlementItemsOnly')
            if unscheduled:
                flags.append('UnscheduledDays')
            if missing:
                flags.append('MissingAttendance')
            if any(s['date'] < from_ for s in ot_slips) and emp['ot_eligible']:
                flags.append('LateOvertime')
            prev_net = prev.get(emp['id'])
            if run['run_type'] == RunType.REGULAR:
                if prev_net is None:
                    flags.append('FirstPayslip')
                elif D(prev_net) > 0 and abs(D(result['net']) - D(prev_net)) / D(prev_net) > D('0.10'):
                    flags.append('NetChangedOver10Pct')
                if paid_days <= 0:
                    flags.append('ZeroAttendance')
                if ot_hours > 20:
                    flags.append('HighOvertime')
            if not carries_salary and not recurring_override:
                flags.append('NoRecurringReference')
            if emp['exit_date'] and emp['exit_date'] <= pp['end_ad']:
                flags.append('LastMonth')
            snapshot: dict[str, Any] = {
                'input': input_, 'result': {'tax': result['tax'], 'ssfAllocation': result['ssfAllocation'],
                                            'loanInstallments': result['loanInstallments'], 'payableFraction': result['payableFraction']}}
            if run['run_type'] in OT_RUNS:
                # Exactly the overtime this payslip pays; the lock marks these slips (and only these) as posted.
                snapshot['otSlips'] = ot_slips
            if alw:
                snapshot['allowances'] = alw['detail']
            if typed_ot:
                snapshot['otTypes'] = typed_ot['detail']
            if alw_req:
                # Exactly the requests this payslip pays; the lock marks these (and only these) as Paid.
                snapshot['allowanceRequests'] = alw_req['detail']
            if emp['id'] in placed:
                snapshot['placement'] = placed[emp['id']]
            if is_final:
                snapshot['settlement'] = {'periodId': pp['id'], 'exitDate': emp['exit_date'], 'salaryCarried': carries_salary,
                                          **({'paidByRunId': str(paid_by['run_id'])} if paid_by else {})}
                snapshot['encashment'] = balances
                if review:
                    snapshot['settlementReview'] = {'id': review['id'], 'revision': review['revision']}
            if ye_lines:
                snapshot[encashment_lines.SNAPSHOT] = ye_lines
            if arrears:
                snapshot['arrears'] = [{k: v for k, v in d_.items() if k != 'text'} for d_ in arrears['detail']]
            if carried_in or lop_to < to:
                # RigoHR's ABS/LWP "PM": the previous period's carried days deducted here, and this period's days after
                # the cut-off, paid as worked and carried to the next run.
                snapshot['carry'] = {'cutoff': lop_to, 'carriedOut': _dates_after(lop_to, to),
                                     **({'previousLopDays': to_fixed(D(carried_in['days']), 2), 'previousDates': carried_in['dates']}
                                        if carried_in else {})}
                if carried_in and D(carried_in['days']) > 0:
                    result['explain'] = [*result['explain'], {
                        'code': 'LOP_PREV', 'text': f"loss of pay of {to_fixed(D(carried_in['days']), 2)} days carried from "
                                                    f"the previous period ({', '.join(carried_in['dates'])})"}]
            if regular and regular['detail']:
                snapshot['regularArrears'] = regular['detail']
            if carries_salary and lop > 0:
                # The loss of pay split as Rigo's Attendance Deduction Amount shows it (PR-18): each kind with its dates,
                # over the days paid up to the attendance cut-off and the days carried in from the previous period (AT-4).
                spans = lop_windows + ([(d_, d_) for d_ in carried_in['dates']] if carried_in else [])
                snapshot['lop'] = lop_detail_in(emp['id'], spans, penalty=penalty, unscheduled=unscheduled_lop)
            if unscheduled or missing:
                snapshot['days'] = {'unscheduled': unscheduled, 'unscheduledPolicy': policy['unscheduledDays'],
                                    'unscheduledDeducted': to_fixed(unscheduled_lop, 2), 'missing': missing}
            if penalty:
                # The late-penalty part of the unpaid days, for the review's calculation (PP-7).
                snapshot.setdefault('days', {})['penalty'] = to_fixed(penalty, 2)
            ytd = {'gross': fx(D(y['gross']) + D(result['gross'])), 'taxable': fx(D(y['taxable']) + D(result['taxable'])),
                   'tds': fx(D(y['tds']) + D(result['tds'])), 'statutory': fx(D(y['ee']) + D(result['employeeStatutory']))}
            ps = Payslip.objects.create(
                run_id=run_id, employee_id=emp['id'], inputs_snapshot=snapshot, rule_version_ids=rule_ids,
                bs_days_in_month=pp['days'], paid_days=result['paidDays'], lop_days=result['lopDays'], ot_hours=result['otHours'],
                gross=result['gross'], taxable=result['taxable'], tds=result['tds'], employee_statutory=result['employeeStatutory'],
                employer_statutory=result['employerStatutory'], total_deductions=result['totalDeductions'], net=result['net'],
                ytd=ytd, explain=result['explain'], flags=list(dict.fromkeys(flags)))
            PayslipLine.objects.bulk_create([
                PayslipLine(payslip=ps, component_code=ln['code'], type=ln['type'], name_en=ln['nameEn'], name_ne=ln['nameNe'],
                            amount=ln['amount'], basis=ln['basis'], sort_order=ln['sortOrder']) for ln in result['lines']])
            results.append({'emp': emp, 'result': result, 'payslip_id': str(ps.pk)})
        if errors:
            raise calc_errors.CalculationErrors(errors)
        if run['run_type'] == RunType.REGULAR:
            pay_stops.mark_paid_back(company_id, run['id'], paid_back)
        if run['run_type'] in (RunType.REGULAR, RunType.ARREARS):
            arrears_mod.record(company_id, run['id'], arrears_rows)

        def total(k: str) -> str:
            t = D(0)
            for r in results:
                t = t + D(r['result'][k])
            return to_fixed(t, 2)
        totals = {'headcount': str(len(results)), 'gross': total('gross'), 'net': total('net'), 'tds': total('tds'),
                  'employeeStatutory': total('employeeStatutory'), 'employerStatutory': total('employerStatutory')}
        prev_total = D(0)
        for n in prev.values():
            prev_total = prev_total + D(n)
        variance = {
            'flagged': len([r for r in results if r['result']['flags'] or prev.get(r['emp']['id']) is None]),
            'previousNet': to_fixed(prev_total, 2),
            'byEmployee': [{'employeeId': r['emp']['id'], 'empCode': r['emp']['emp_code'], 'net': r['result']['net'],
                            'previousNet': prev.get(r['emp']['id']), 'flags': r['result']['flags']} for r in results],
        }
    # What each person's pay rested on, so a change before the lock is caught (PP-1, pay_events.assert_unchanged).
    pf = {**pf, 'payBasis': pay_events.fingerprint(company_id, run, [r['emp']['id'] for r in results])}
    # Conditional: a run approved or locked by someone else meanwhile is never put back to computed (SEC-A-22).
    done = runs(company_id).filter(pk=run_id, status__in=COMPUTABLE).update(
        status=RunStatus.COMPUTED, computed_at=Now(), preflight=pf, totals=totals, variance=variance,
        maker_id=Coalesce(F('maker_id'), Value(actor_id, output_field=UUIDField()), output_field=UUIDField()))
    if not done:
        raise ConflictError('the run changed while it was being calculated; reload it')
    deferrals.take_into_run(company_id, run, pp)
    sync_run_holds(run_id)
    audit('compute', 'payroll_run', actor_id=actor_id, row_id=run_id, after=totals)
    return {'payslips': len(results), 'totals': totals, 'variance': variance}


def previous_regular_run(company_id: str, run: dict):
    """The locked regular runs of the latest month before this run's period (other than this run)."""
    cur = periods(company_id).filter(pk=run['period_id']).values('bs_year', 'bs_month').first()
    locked = runs(company_id).filter(run_type=RunType.REGULAR, locked_at__isnull=False).exclude(pk=run['id'])
    if not cur:
        return locked.none()
    prev = (locked.filter(tuple_before('period__', cur['bs_year'], cur['bs_month']))
            .order_by('-period__bs_year', '-period__bs_month').values('period__bs_year', 'period__bs_month').first())
    if not prev:
        return locked.none()
    return locked.filter(period__bs_year=prev['period__bs_year'], period__bs_month=prev['period__bs_month'])


def previous_nets(company_id: str, run: dict) -> dict[str, str]:
    slips = Payslip.objects.filter(run__in=previous_regular_run(company_id, run)).values_list('employee_id', 'net')
    return {str(e): str(n) for e, n in slips}


# ---------------------------------------------------------------- arrears (audit 05 §4.6 item 3)

ARREARS_SOURCES = (RunType.REGULAR, RunType.FINAL_SETTLEMENT)


def referenced_run_ids(run: dict) -> list[str]:
    """The locked runs an arrears run corrects: params.referencesRunIds when given (several months), else the single
    references_run_id."""
    many = run['params'].get('referencesRunIds')
    if isinstance(many, list) and many:
        return [str(i) for i in many]
    return [str(run['references_run_id'])] if run.get('references_run_id') else []


def referenced_payslip(ref_run_id: str, employee_id: str) -> dict | None:
    """What a locked run paid the employee: earnings without rounding, the basic line, the engine input it used and
    the days it paid (the settled period of a final settlement)."""
    earnings = PayslipLine.objects.filter(payslip_id=OuterRef('pk'), type=PayslipLine.Type.EARNING).exclude(component_code='ROUNDING')
    basic = PayslipLine.objects.filter(payslip_id=OuterRef('pk'), component_code='BASIC')
    row = (Payslip.objects.filter(run_id=ref_run_id, employee_id=employee_id, run__locked_at__isnull=False)
           .annotate(earned=sum_of(earnings, 'amount', group='payslip_id'), basic=sum_of(basic, 'amount', group='payslip_id'))
           .values('earned', 'basic', 'inputs_snapshot', 'run__period_id', 'run__company_id').first())
    if not row:
        return None
    snap = row['inputs_snapshot'] or {}
    period_id = ((snap.get('settlement') or {}).get('periodId')) or str(row['run__period_id'])
    p = get_period(str(row['run__company_id']), period_id)
    return {'runId': str(ref_run_id), 'gross': str(row['earned']), 'basic': str(row['basic']), 'input': snap.get('input') or {},
            'period': p, 'salaryCarried': (snap.get('settlement') or {}).get('salaryCarried', True),
            'placement': snap.get('placement') or {}}


def assignment_segments(employee_id: str, start_ad: str, end_ad: str, join: str | None, exit_: str | None):
    """The salary assignments in force (now) for the employee's days in [start, end], by effective date."""
    lo = join if join and join > start_ad else start_ad
    hi = exit_ if exit_ and exit_ < end_ad else end_ad
    if lo > hi:
        return None, []
    a, b = date.fromisoformat(lo), date.fromisoformat(hi)
    rows = list(SalaryAssignment.objects.filter(employee_id=employee_id, valid__overlap=DateRange(a, b, '[]')))
    pick, segs = _window_segments(rows, a, b)
    return pick, [sg for sg in (segs or []) if sg['days'] > 0]


def _earned(result: dict) -> tuple[Decimal, Decimal]:
    gross, basic = D(0), D(0)
    for ln in result['lines']:
        if ln['type'] == 'earning' and ln['code'] != 'ROUNDING':
            gross = gross + D(ln['amount'])
        if ln['code'] == 'BASIC':
            basic = basic + D(ln['amount'])
    return gross, basic


def arrears_for(company_id: str, run: dict, emp: dict) -> dict | None:
    """
    Arrears of one employee: for each referenced locked run, the pay as if the salary assignments in force for that
    period now had applied (day-weighted by their effective dates, with the run's own attendance, inputs, rules and
    policy) less what was paid. The difference may be negative (an overpayment recovered). Heads from the defined pay
    matrix (PS-25) are the month's cells (pay_matrix.month_cells); a missing cell stops this employee's calculation.
    Returns the ARREARS inputs, the basic-pay part of the difference (statutory shares are due on it) and an explanation
    per month.
    """
    from . import pay_matrix
    inputs, detail, basic_diff = [], [], D(0)
    for ref_id in referenced_run_ids(run):
        ref = referenced_payslip(ref_id, emp['id'])
        if not ref or not ref['salaryCarried'] or not ref['input']:
            continue
        rp = ref['period']
        pick, segs = assignment_segments(emp['id'], rp['start_ad'], rp['end_ad'], emp['join_date'], emp['exit_date'])
        if not pick:
            continue
        ri = ref['input']
        # A daily or hourly wage is paid again at the rate in force now on the days or hours paid then; a change of
        # basis (or within the month) is not worked out here: pay it as a one-time input.
        basis = pick.get('wage_basis') or 'monthly'
        recorded = ri.get('wage')
        if mixed_wage(segs) or (basis != 'monthly') != bool(recorded) or (recorded and recorded['basis'] != basis):
            continue
        wage = {'wage': {**recorded, 'rate': pick['wage_rate']}} if recorded else {}
        matrix_codes = {c for sg in segs for c in sg.get('matrix_codes') or []} | set(pick.get('matrix_codes') or [])
        if matrix_codes:
            mx, problems = pay_matrix.month_cells(company_id, emp['id'], matrix_codes, rp['end_ad'], ref['placement'].get('jobLevel'))
            if problems:
                raise PayrollError(f"arrears for {bs_month_name(rp['bs_year'], rp['bs_month'])}: the pay matrix has no amount for "
                                   + '; '.join(problems))
            segs = [{**sg, 'base_amounts': {**sg['base_amounts'], **{c: mx[c] for c in sg.get('matrix_codes') or []}}} for sg in segs]
            pick = {**pick, 'base_amounts': {**pick['base_amounts'], **{c: mx[c] for c in pick.get('matrix_codes') or []}}}
        base = blend_segments(segs) if len(segs) > 1 else pick['base_amounts']
        comps = components_for(company_id, pick['structure_version_id'])
        own = pay_heads.month_lines(company_id, emp['id'], rp['bs_year'], rp['bs_month'])
        if own:
            comps, base = pay_heads.with_lines(company_id, comps, base, own)
        have = {c['code'] for c in comps}
        comps = [*comps, *[c for c in ri.get('components') or [] if c['code'] not in have]]
        extras = {k: v for k, v in (ri.get('extras') or {}).items() if k not in ('recurringOverride', 'arrearsBasic', 'lastBasic')}
        if len(segs) > 1 and pick['base_amounts'].get('BASIC') is not None:
            extras['lastBasic'] = fx(pick['base_amounts']['BASIC'])
        as_if = compute_payslip({**ri, 'components': comps, 'baseAmounts': base, 'loans': [], 'extras': extras, **wage})
        due, due_basic = _earned(as_if)
        diff = due - D(ref['gross'])
        if diff.is_zero():
            continue
        label = bs_month_name(rp['bs_year'], rp['bs_month'])
        was = dict(PayslipLine.objects.for_company(company_id).filter(payslip__run_id=ref_id, payslip__employee_id=emp['id'],
                                                                      type=PayslipLine.Type.EARNING)
                   .exclude(component_code='ROUNDING').values('component_code').annotate(t=Sum('amount'))
                   .values_list('component_code', 't'))
        now_ = {}
        for ln in as_if['lines']:
            if ln['type'] == 'earning' and ln['code'] != 'ROUNDING':
                now_[ln['code']] = now_.get(ln['code'], D(0)) + D(ln['amount'])
        heads = {c: to_fixed(now_.get(c, D(0)) - D(was.get(c) or 0), 2) for c in sorted(set(now_) | set(was))
                 if not (now_.get(c, D(0)) - D(was.get(c) or 0)).is_zero()}
        inputs.append({'code': 'ARREARS', 'amount': to_fixed(diff, 2), 'note': f'difference for {label} (run {ref_id})'})
        basic_diff = basic_diff + (due_basic - D(ref['basic']))
        parts = '; '.join(f"{', '.join(f'{c} {v}' for c, v in sg['base_amounts'].items())} for {sg['days']} days from {sg['from']}"
                          for sg in segs)
        detail.append({'runId': ref_id, 'periodId': rp['id'], 'paid': fx(ref['gross']), 'due': to_fixed(due, 2),
                       'difference': to_fixed(diff, 2), 'basicDifference': to_fixed(due_basic - D(ref['basic']), 2), 'heads': heads,
                       'text': f'{label}: paid {fx(ref["gross"])}, due {to_fixed(due, 2)} with the salary in force for that period '
                               f'({parts}); difference {to_fixed(diff, 2)}'})
    if not inputs:
        return None
    return {'inputs': inputs, 'basic': basic_diff, 'detail': detail}


def _arrears_checks(company_id: str, run: dict, blockers: list[dict], warnings: list[dict]) -> None:
    """Pre-flight of an arrears run: who has no salary assignment for a referenced period (no arrears for them)."""
    missing: list[str] = []
    for ref_id in referenced_run_ids(run):
        slips = Payslip.objects.filter(run_id=ref_id, run__company_id=company_id).values_list(
            'employee_id', 'employee__emp_code', 'employee__join_date', 'employee__exit_date', 'inputs_snapshot', 'run__period_id')
        only = run['params'].get('employeeIds')
        if isinstance(only, list):
            slips = slips.filter(employee_id__in=[as_uuid(i) for i in only])
        for eid, code, join, exit_, snap, period_id in slips:
            pid = ((snap or {}).get('settlement') or {}).get('periodId') or str(period_id)
            rp = get_period(company_id, pid)
            pick, _ = assignment_segments(str(eid), rp['start_ad'], rp['end_ad'], iso(join), iso(exit_))
            if not pick:
                missing.append(f"{code}: {bs_month_name(rp['bs_year'], rp['bs_month'])} {rp['bs_year']}")
    if missing:
        warnings.append({'code': 'arrears_no_assignment', 'count': len(missing), 'employees': missing,
                         'message': 'No salary assignment covers these employees in a referenced period; no arrears are worked out for them'})
    paid = arrears_mod.already_paid(company_id, run, referenced_run_ids(run))
    if paid:
        blockers.append({'code': 'arrears_already_paid', 'count': len(paid), 'employees': paid,
                         'message': 'Another run already paid the arrears of these months: leave these employees out, or '
                                    'correct the amount in the Arrear Review of the next regular run'})


# ---------------------------------------------------------------- lifecycle (plan §9.5, §11.8)

@transaction.atomic
def review_run(company_id: str, run_id: str, actor_id: str, notes: str | None = None) -> None:
    run = get_run(company_id, run_id)
    if run['status'] != RunStatus.COMPUTED:
        raise ConflictError(f"run is {run['status']}; compute it first")
    if payroll_policy(company_id)['stepSignOff']:
        run_steps.assert_signed_off(run)
    runs(company_id).filter(pk=run['id']).update(status=RunStatus.REVIEWED, reviewed_at=Now(), maker_id=actor_id,
                                                 **({'notes': notes} if notes is not None else {}))
    audit('review', 'payroll_run', actor_id=actor_id, row_id=run['id'])


# Audit actions on a run that make someone one of its preparers (with review_run's maker_id). Reopening an approved run
# counts: whoever reopened it cannot also approve it again.
PREPARER_ACTIONS = ('create', 'compute', 'preflight_override', 'inputs', 'review', 'reopen')


def run_preparers(run: dict) -> set[str]:
    """Everyone who created, calculated, overrode the pre-flight check of, added inputs to or reviewed the run."""
    ids = {str(a) for a in AuditLog.objects.filter(table_name='payroll_run', row_id=str(run['id']), action__in=PREPARER_ACTIONS,
                                                   actor_id__isnull=False).values_list('actor_id', flat=True)}
    if run.get('maker_id'):
        ids.add(str(run['maker_id']))
    return ids


@transaction.atomic
def approve_run(company_id: str, run_id: str, approver_id: str, roles) -> dict:
    """
    HR sign-off: payroll is owned by HR, with no finance step. With payroll.policy.separateApprover on (the default,
    SEC-A-04) nobody who prepared the run (run_preparers) approves it; when no other HR user or administrator could,
    the refusal says how to unblock it. An administrator can switch the policy off, with a reason.
    """
    from empora.core.safeguards import no_one_else
    from empora.notifications.service import user_ids_with_role
    run = get_run(company_id, run_id)
    if run['status'] != RunStatus.REVIEWED:
        raise ConflictError(f"run is {run['status']}; review it first")
    if 'hr' not in roles and 'admin' not in roles:
        raise ForbiddenError('approval requires the HR role')
    policy = payroll_policy(company_id)
    preparers = run_preparers(run) if policy['separateApprover'] else set()
    if str(approver_id) in preparers:
        if not [u for u in user_ids_with_role(company_id, 'hr') if u not in preparers]:
            raise ConflictError(no_one_else('separateApprover', 'approve this pay run (everyone with the HR role prepared it)'))
        raise ForbiddenError('a different HR user must approve this run: you created, calculated, reviewed or added inputs to it')
    payload = json.dumps({'runId': run['id'], 'totals': run['totals'], 'approverId': approver_id, 'at': iso_ms(datetime.now(timezone.utc))},
                         separators=(',', ':'), ensure_ascii=False)
    signature = sign_approval('payroll_run', payload)       # SEC-B-16: a key held outside the database
    runs(company_id).filter(pk=run['id']).update(status=RunStatus.APPROVED, approved_at=Now(), checker_id=approver_id,
                                                 approval_signature=signature)
    audit('approve', 'payroll_run', actor_id=approver_id, row_id=run['id'], after={'signature': signature, 'payload': payload})
    return {'signature': signature, 'approved': True}


# ---------------------------------------------------------------- corrections before lock, and after (audit 05 §4.6 item 4)
#
# A locked run never changes (database triggers; locked payslips are the record of what was paid). Before the lock a
# run can be sent back (rejected at approval, reopened after approval) or cancelled, always with a reason and an audit
# entry. After the lock, corrections go through a supplementary or arrears run, whose lines may be negative.

CANCELLABLE = (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED, RunStatus.APPROVED)


def _locked_row(company_id: str, run_id: str) -> dict:
    """The run, with its row locked for the rest of the transaction (two people acting at once queue up)."""
    r = runs(company_id).select_for_update().filter(pk=as_uuid(run_id)).values().first()
    if not r:
        raise NotFoundError('payroll run not found')
    return _run(r)


def _require_hr(roles, what: str) -> None:
    if 'hr' not in roles and 'admin' not in roles:
        raise ForbiddenError(f'{what} requires the HR role')


def _not_a_preparer(company_id: str, run: dict, actor_id: str, what: str) -> None:
    """With separate approval on (the default), the checker's actions are not open to the run's preparers."""
    from empora.core.safeguards import no_one_else
    from empora.notifications.service import user_ids_with_role
    if not payroll_policy(company_id)['separateApprover']:
        return
    preparers = run_preparers(run)
    if str(actor_id) in preparers:
        if not [u for u in user_ids_with_role(company_id, 'hr') if u not in preparers]:
            raise ConflictError(no_one_else('separateApprover', f'{what} (everyone with the HR role prepared this run)'))
        raise ForbiddenError(f'a different HR user must {what}: you created, calculated, reviewed, reopened or added inputs to this run')


@transaction.atomic
def reject_run(company_id: str, run_id: str, actor_id: str, roles, reason: str) -> dict:
    """The approver sends a reviewed run back to the preparers (status computed), with the reason."""
    _require_hr(roles, 'rejecting a pay run')
    run = _locked_row(company_id, run_id)
    if run['status'] != RunStatus.REVIEWED:
        raise ConflictError(f"run is {run['status']}; only a reviewed run waiting for approval can be rejected")
    _not_a_preparer(company_id, run, actor_id, 'reject this pay run')
    rejection = {'reason': reason, 'by': str(actor_id), 'at': iso_ms(datetime.now(timezone.utc))}
    runs(company_id).filter(pk=run['id'], status=RunStatus.REVIEWED).update(
        status=RunStatus.COMPUTED, reviewed_at=None, params={**run['params'], 'rejection': rejection})
    audit('reject', 'payroll_run', actor_id=actor_id, row_id=run['id'], before={'status': run['status']}, after={'reason': reason})
    return {'status': RunStatus.COMPUTED}


@transaction.atomic
def reopen_run(company_id: str, run_id: str, actor_id: str, roles, reason: str) -> dict:
    """An approved run that is not locked goes back to computed so it can be corrected; the approval is withdrawn and
    the run needs approving again (by someone other than the person who reopened it, with separate approval on)."""
    _require_hr(roles, 'reopening a pay run')
    run = _locked_row(company_id, run_id)
    if run['locked_at'] or run['status'] != RunStatus.APPROVED:
        raise ConflictError(f"run is {run['status']}; only an approved run that is not locked can be reopened"
                            + (' (correct a locked run with a supplementary or arrears run)' if run['locked_at'] else ''))
    runs(company_id).filter(pk=run['id'], status=RunStatus.APPROVED, locked_at__isnull=True).update(
        status=RunStatus.COMPUTED, approved_at=None, checker_id=None, approval_signature=None, reviewed_at=None)
    audit('reopen', 'payroll_run', actor_id=actor_id, row_id=run['id'],
          before={'status': run['status'], 'approvedBy': run.get('checker_id'), 'signature': run.get('approval_signature')},
          after={'reason': reason})
    return {'status': RunStatus.COMPUTED}


@transaction.atomic
def cancel_run(company_id: str, run_id: str, actor_id: str, roles, reason: str) -> dict:
    """Withdraw a run before it is locked: its payslips are removed, the expense payouts and held pay it had claimed
    go back to the queue, holds placed in it are cancelled. A locked run cannot be cancelled."""
    from empora.db.models import PayrollHold
    from empora.expenses.payroll import release_run_payouts
    from empora.leave import encashment_lines
    _require_hr(roles, 'cancelling a pay run')
    run = _locked_row(company_id, run_id)
    if run['locked_at'] or run['status'] not in CANCELLABLE:
        raise ConflictError(f"run is {run['status']}; a locked run cannot be cancelled (correct it with a supplementary or "
                            'arrears run)' if run['locked_at'] else f"run is {run['status']}; it cannot be cancelled")
    removed = Payslip.objects.filter(run_id=run['id']).count()
    PayslipLine.objects.filter(payslip__run_id=run['id']).delete()
    Payslip.objects.filter(run_id=run['id']).delete()
    release_run_payouts(run['id'])
    release_run_claims(run['id'])
    encashment_lines.release_run(company_id, run['id'])
    deferrals.back_to_deferral(company_id, run['id'])
    PayrollHold.objects.filter(run_id=run['id'], status=PayrollHold.Status.HELD).update(
        status=PayrollHold.Status.CANCELLED, release_note='pay run cancelled')
    cancellation = {'reason': reason, 'by': str(actor_id), 'at': iso_ms(datetime.now(timezone.utc)), 'from': run['status']}
    runs(company_id).filter(pk=run['id'], status=run['status'], locked_at__isnull=True).update(
        status=RunStatus.CANCELLED, totals={}, variance={}, approved_at=None, checker_id=None, approval_signature=None,
        params={**run['params'], 'cancellation': cancellation})
    audit('cancel', 'payroll_run', actor_id=actor_id, row_id=run['id'], before={'status': run['status'], 'payslips': removed},
          after={'reason': reason})
    return {'status': RunStatus.CANCELLED, 'payslipsRemoved': removed}


@transaction.atomic
def mark_run(company_id: str, run_id: str, actor_id: str, roles, to: str, reference: str | None = None) -> dict:
    """Record that a locked run's net pay was transferred (disbursed) and then that its TDS and contributions were filed.
    HR only; with separate approval on, someone who did not prepare the run. Audited with the bank or filing reference."""
    _require_hr(roles, 'marking a pay run as paid or filed')
    run = _locked_row(company_id, run_id)
    need = RunStatus.LOCKED if to == RunStatus.DISBURSED else RunStatus.DISBURSED
    if not run['locked_at'] or run['status'] != need:
        raise ConflictError(f"run is {run['status']}; " + ('only a locked run can be marked as paid' if to == RunStatus.DISBURSED
                                                           else 'mark the run as paid before marking it as filed'))
    _not_a_preparer(company_id, run, actor_id, 'mark this pay run as paid or filed')
    stamp = {'disbursed_at': Now()} if to == RunStatus.DISBURSED else {'filed_at': Now()}
    runs(company_id).filter(pk=run['id'], status=need).update(status=to, **stamp)
    audit('mark_disbursed' if to == RunStatus.DISBURSED else 'mark_filed', 'payroll_run', actor_id=actor_id, row_id=run['id'],
          before={'status': need}, after={'status': to, **({'reference': reference} if reference else {})})
    return {'status': to}


def _assert_overtime_unchanged(run_id: str) -> None:
    """Lock: the overtime a payslip pays must still be approved with the same minutes (not rejected, re-approved,
    turned into substitute leave or paid by another run since the calculation)."""
    want: dict[str, int] = {}
    for snap in Payslip.objects.filter(run_id=run_id).values_list('inputs_snapshot', flat=True):
        for sl in (snap or {}).get('otSlips') or []:
            want[sl['id']] = sl['min']
    if not want:
        return
    # Row locks (SEC-A-22): a decision on one of these slips while the run locks (a rejection, or substitute leave given
    # instead of pay: the overtime screens lock the slip too) waits for the lock, then finds the slip posted.
    now = {str(i): m for i, st, m in OtSlip.objects.select_for_update().filter(pk__in=list(want))
           .values_list('id', 'status', 'approved_min') if st == OtSlip.Status.APPROVED}
    if now != want:
        raise ConflictError('overtime included in this run changed (rejected, re-approved, turned into substitute leave or paid '
                            'by another run) since it was calculated; calculate the run again')


def _post_overtime(run: dict, pp: dict) -> int:
    """Lock: mark as posted exactly the overtime slips the payslips paid, recorded when the run was calculated. Slips
    approved after that stay approved and are paid by the next run."""
    n = 0
    for pid, eid, snap in Payslip.objects.filter(run_id=run['id']).values_list('id', 'employee_id', 'inputs_snapshot'):
        slips = (snap or {}).get('otSlips')
        if slips is None:
            if run['run_type'] != RunType.REGULAR:
                continue
            # Calculated before this rule existed: the earlier behaviour (approved slips of the period).
            qs = OtSlip.objects.filter(employee_id=eid, local_date__range=(pp['start_ad'], pp['end_ad']), status=OtSlip.Status.APPROVED)
        elif slips:
            qs = OtSlip.objects.filter(pk__in=[sl['id'] for sl in slips], employee_id=eid, status=OtSlip.Status.APPROVED)
        else:
            continue
        n += qs.update(status=OtSlip.Status.POSTED, posted_payslip_id=pid)
    return n


def lock_run(company_id: str, run_id: str, actor_id: str) -> dict:
    from empora.attendance.service import lock_attendance
    from empora.expenses.payroll import settle_run_payouts
    from empora.leave import encashment_lines
    from empora.workforce import allowance_requests

    run = get_run(company_id, run_id)
    run_id = run['id']
    if run['status'] != RunStatus.APPROVED:
        raise ConflictError(f"run is {run['status']}; approve it first")
    require_payroll_approval(company_id, run_id)       # locking settles payouts: the approval must still hold (SEC-B-16)
    p = get_period(company_id, run['period_id'])
    pp = pay_period(company_id, run, p)
    with transaction.atomic():
        # Never two payments for the same days: a settled leaver is not locked into the regular run, and a settlement
        # does not pay salary a regular run locked meanwhile already paid.
        if run['run_type'] == RunType.REGULAR:
            settlement.assert_regular_run_lockable(company_id, run, p)
            separation.assert_regular_run_lockable(company_id, run, p)
        if run['run_type'] == RunType.FINAL_SETTLEMENT:
            settlement.assert_settlement_lockable(company_id, run)
            settlement.assert_balances_unchanged(run_id)
            from empora.lifecycle import settlement_review
            settlement_review.assert_unchanged(company_id, run_id)
        _assert_overtime_unchanged(run_id)
        allowance_requests.assert_unchanged(company_id, run_id)
        encashment_lines.assert_unchanged(company_id, run)
        # New blocking events since the calculation: someone's pay changed (PP-1), or another run of the month was
        # locked and this run's tax did not count it (PP-2).
        pay_events.assert_unchanged(company_id, run)
        period_order.assert_no_later_lock(company_id, run)
        # Months close in order, as in Rigo: an earlier month's regular run still open stops this one (PP-2).
        period_order.assert_earlier_closed(company_id, run)
        # Conditional: two people locking (or one locking while another reopens) cannot both act (SEC-A-22).
        if not runs(company_id).filter(pk=run_id, status=RunStatus.APPROVED).update(status=RunStatus.LOCKED, locked_at=Now()):
            raise ConflictError('the run changed meanwhile; reload it')
        # A run scoped to specific employees locks only their attendance (of the days it pays); a regular run locks the period.
        only = run['params'].get('employeeIds')
        if isinstance(only, list):
            n = (latest_days().for_company(company_id)
                 .filter(employee_id__in=[as_uuid(i) for i in only], local_date__range=(pp['start_ad'], pp['end_ad']), locked_at__isnull=True)
                 .update(locked_at=Now()))
        else:
            n = lock_attendance(company_id, p['start_ad'], salary_attendance.cutoff_of(p))
            periods(company_id).filter(pk=p['id']).update(attendance_locked_at=Coalesce(F('attendance_locked_at'), Now()))
        salary_attendance.relock(company_id, run, p)
        salary_attendance.mark_settled(company_id, run_id)
        posted = _post_overtime(run, pp)
        allowances_paid = allowance_requests.settle_run(company_id, run_id)
        installments = []
        for sl_id, snapshot in Payslip.objects.filter(run_id=run_id).values_list('id', 'inputs_snapshot'):
            for li in ((snapshot or {}).get('result') or {}).get('loanInstallments') or []:
                installments.append(LoanInstallment(loan_id=li['loanId'], payslip_id=sl_id, amount=li['amount']))
        LoanInstallment.objects.bulk_create(installments, ignore_conflicts=True)
        loan_ids = {li.loan_id for li in installments}
        if loan_ids:
            repaid = sum_of(LoanInstallment.objects.filter(loan_id=OuterRef('pk')), 'amount', group='loan_id')
            # Repaid: Empora's instalments plus what was recovered before Empora (the opening balance).
            Loan.objects.filter(pk__in=loan_ids, principal__lte=repaid + F('opening_repaid')).update(status=Loan.Status.CLOSED)
        settle_run_payouts(run_id)
        settle_run_releases(run_id, actor_id)
        # Year-end leave encashment this run paid (LV-3): its lines are paid, once.
        year_end_paid = encashment_lines.settle_run(company_id, run_id)
        # Leave paid out by a final settlement leaves the ledger (once per payslip and leave type).
        encashed = settlement.debit_encashment(run_id, actor_id) if run['run_type'] == RunType.FINAL_SETTLEMENT else 0
        # The exit settlement reviews it paid are frozen; loans recovered outside payroll close (EV-6).
        if run['run_type'] == RunType.FINAL_SETTLEMENT:
            from empora.lifecycle import settlement_review
            settlement_review.on_locked(company_id, run_id, actor_id)
        audit('lock', 'payroll_run', actor_id=actor_id, row_id=run_id,
              after={'attendanceLocked': n, **({'overtimePosted': posted} if posted else {}),
                     **({'allowanceRequestsPaid': allowances_paid} if allowances_paid else {}),
                     **({'leaveEncashmentRows': encashed} if encashed else {}),
                     **({'yearEndEncashmentLines': year_end_paid} if year_end_paid else {})})
    # Company setting: payslips go to employees as soon as the run is locked (otherwise HR publishes them); never an
    # add-on whose payslips are not shown (PP-15).
    shown = run.get('show_on_payslip', True) is not False
    published = publish_run(company_id, run_id, actor_id) if shown and payroll_policy(company_id)['publishOnLock'] else 0
    return {'attendanceLocked': n, 'published': published}


@transaction.atomic
def publish_run(company_id: str, run_id: str, actor_id: str) -> int:
    run = get_run(company_id, run_id)
    if not run['locked_at']:
        raise ConflictError('only locked runs can be published')
    if run.get('show_on_payslip') is False:
        # Rigo's "Show this add-on in payslip" off (PP-15): the pay counts in tax and certificates, employees never see it.
        raise ConflictError('this add-on is not shown on payslips; turn "Show this add-on in payslip" on before it is locked to publish it')
    p = get_period(company_id, run['period_id'])
    unpublished = Payslip.objects.filter(run_id=run['id'], published_at__isnull=True)
    published = list(unpublished.select_for_update().values_list('id', 'employee_id'))
    Payslip.objects.filter(pk__in=[pid for pid, _ in published]).update(published_at=Now())
    for pid, employee_id in published:
        emp = str(employee_id)
        notify(company_id=str(company_id), user_id=user_id_for_employee(emp), employee_id=emp, template='payslip.published',
               title='Your payslip is ready', body=f"Your payslip for {bs_month_name(p['bs_year'], p['bs_month'])} is ready to view.",
               payload={'payslipId': str(pid)}, channels=('push',))
    audit('publish', 'payroll_run', actor_id=actor_id, row_id=run['id'], after={'payslips': len(published)})
    return len(published)


# ---------------------------------------------------------------- bonus pool (plan §11.6)

WORKED = (Day.PRESENT, Day.HALF_DAY, Day.HALF_DAY_LEAVE, Day.WFH, Day.ON_LEAVE, Day.TRAVEL)
NOT_SCHEDULED = (Day.WEEKLY_OFF, Day.HOLIDAY, Day.OFF_SHIFT, Day.UNSCHEDULED)


def bonus_allocation(company_id: str, fiscal_year_start: int, net_profit: str) -> dict:
    fy = fiscal_year(fiscal_year_start)
    rules, _ = resolve_rules(fy.end_ad)
    caps = rules.get('bonus.caps') or {'poolRate': '0.10', 'monthsCapLow': 8, 'monthsCapHigh': 6, 'lowPayThreshold': '39100',
                                       'minWorkedFraction': '0.5'}
    wage_slips = locked_payslips().filter(employee_id=OuterRef('pk'), run__run_type=RunType.REGULAR,
                                          run__period__start_ad__range=(fy.start_ad, fy.end_ad))
    year_days = latest_days().filter(employee_id=OuterRef('pk'), local_date__range=(fy.start_ad, fy.end_ad))
    emps = (Employee.objects.for_company(company_id).order_by('emp_code')
            .annotate(wages=sum_of(wage_slips, 'gross', group='employee_id'), months=count_of(wage_slips, group='employee_id'),
                      worked=count_of(year_days.filter(status__in=WORKED), group='employee_id'),
                      scheduled=count_of(year_days.exclude(status__in=NOT_SCHEDULED), group='employee_id'))
            .values('id', 'emp_code', 'wages', 'months', 'worked', 'scheduled'))
    with localcontext(ENGINE_CONTEXT):
        pool = D(net_profit) * D(caps['poolRate'])
        eligible = [e for e in emps if D(e['wages']) > 0
                    and (e['scheduled'] == 0 or D(e['worked']) / D(e['scheduled']) >= D(caps['minWorkedFraction']))]
        total_wages = D(0)
        for e in eligible:
            total_wages = total_wages + D(e['wages'])
        by_employee: dict[str, str] = {}
        detail: list[dict] = []
        for e in eligible:
            monthly = D(e['wages']) / D(max(1, int(e['months'])))
            cap_months = caps['monthsCapLow'] if monthly <= D(caps['lowPayThreshold']) else caps['monthsCapHigh']
            share = D(0) if total_wages.is_zero() else pool * D(e['wages']) / total_wages
            amount = to_dp(dmin(share, monthly * D(cap_months)), 2)
            by_employee[str(e['id'])] = to_fixed(amount, 2)
            detail.append({'employeeId': str(e['id']), 'empCode': e['emp_code'], 'wages': str(e['wages']), 'share': to_fixed(share, 2),
                           'capMonths': cap_months, 'amount': to_fixed(amount, 2)})
        return {'pool': to_fixed(pool, 2), 'byEmployee': by_employee, 'detail': detail}


__all__ = ['get_period', 'ensure_period', 'get_run', 'payroll_policy', 'preflight', 'active_employees', 'components_for',
           'blend_segments', 'compute_run', 'review_run', 'approve_run', 'lock_run', 'publish_run', 'bonus_allocation',
           'months_between', 'year_to_date', 'verified_declaration', 'BsRangeError']
