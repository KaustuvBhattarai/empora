"""TDS projection (plan §11.4; port of src/tax.ts): project the year, apply the FY schedule, true up against YTD,
spread over the remaining months.
"""
from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from ._js import js_get, js_truthy, nullish
from .numeric import UNDEFINED, ZERO, D, Decimal, dmax, dmin, engine_context, max0, paisa, rupee, to_fixed
from .types import AppliedBand, Regime, TaxDeductionRules, TaxDetail, TaxSchedule


class TaxInput(TypedDict):
    schedule: TaxSchedule
    deductions: TaxDeductionRules
    regime: Regime
    isResident: bool
    gender: Literal['male', 'female', 'other'] | None
    maritalStatus: Literal['single', 'couple'] | None
    # Remuneration is the only income (female rebate condition, plan §6.6).
    remunerationOnlyIncome: bool
    remoteAreaClass: Literal['A', 'B', 'C', 'D', 'E'] | None
    # Days of the fiscal year at each class, pro-rated: on each day the better of the remote-area posting's class (PR-23)
    # and the class of the work site the person is placed at (AT-19). {'days': {'A': 123}, 'fyDays': 365}. Absent when
    # no day has a class (and in the recorded cases): remoteAreaClass then counts for the whole year.
    remoteAreaDays: NotRequired[dict | None]
    disability: bool
    # Taxable pay in this month (earnings + employer retirement contribution if policy includes it).
    monthTaxable: Decimal
    # Part of monthTaxable that recurs every month (excludes OT, festival, bonus, arrears, encashment).
    recurringTaxable: Decimal
    # One-offs known for later months in the FY (e.g. festival allowance not yet paid).
    futureOneOffs: Decimal
    ytdTaxable: Decimal
    ytdTdsPaid: Decimal
    # Retirement contributions (employee + employer + CIT) this month and already paid this FY.
    monthRetirement: Decimal
    recurringRetirement: Decimal
    ytdRetirement: Decimal
    otherRetirementAnnual: Decimal
    lifePremium: Decimal
    healthPremium: Decimal
    medicalCost: Decimal
    # Donations to approved organisations this fiscal year (Sec 12).
    donation: NotRequired[Decimal]
    # The tax.sst_exemptions rule: {'regimes': [...], 'retirementContributors': bool}. A service input, absent in the
    # recorded cases, which keep the waiver they were recorded with (docs/payroll-corrections.md §4.1).
    sstExemption: NotRequired[dict | None]
    monthIndexInFy: int
    deductFullTaxNow: bool
    isFinalSettlement: bool
    # The employee's income tax (PS-6; a service input, absent in the recorded cases): 'slab' (default), 'flat'
    # (flatTaxRate x this month's taxable pay, whatever the year-to-date) or 'none' (no tax).
    taxMode: NotRequired[Literal['slab', 'flat', 'none']]
    flatTaxRate: NotRequired[Decimal | None]


def _fx(v: Decimal) -> str:
    return to_fixed(v, 2)


def remote_area_deduction(amounts: dict, cls, by_days: dict | None, prorate=True) -> Decimal:
    """The remote area deduction: the class's amount for the year, or each class's amount pro-rated by the days of the
    fiscal year at that class (posting or work site, whichever is better each day), rounded once to the paisa. With
    remoteAreaProrate false in the rule, a year with classed days takes the largest whole class amount among them. A
    class the rule version has no amount for deducts nothing."""
    def amount(c):
        v = js_get(amounts, c)
        return D(v) if js_truthy(v) else ZERO
    if by_days and js_truthy(by_days.get('fyDays')):
        held = [(c, n) for c, n in (by_days.get('days') or {}).items() if n]
        if prorate is False:
            return max((amount(c) for c, _ in held), default=ZERO)
        total = sum((amount(c) * D(n) / D(by_days['fyDays']) for c, n in held), ZERO)
        return paisa(total)
    return amount(cls) if js_truthy(cls) else ZERO


@engine_context
def compute_tds(t: TaxInput) -> TaxDetail:
    remaining_months = 1 if t['isFinalSettlement'] else max(1, 12 - t['monthIndexInFy'] + 1)
    future_months = 0 if t['isFinalSettlement'] else remaining_months - 1
    projected = t['ytdTaxable'] + t['monthTaxable'] + t['recurringTaxable'] * D(future_months) + t['futureOneOffs']
    annual_retirement = (t['ytdRetirement'] + t['monthRetirement'] + t['recurringRetirement'] * D(future_months)
                         + t['otherRetirementAnnual'])

    d = t['deductions']
    retirement_deduction = (ZERO if t['regime'] == 'none' and annual_retirement.is_zero()
                            else dmin(annual_retirement, D(d['retirementCap']), projected / D(d['retirementDivisor'])))
    insurance = dmin(t['lifePremium'], D(d['lifePremiumCap'])) + dmin(t['healthPremium'], D(d['healthPremiumCap']))
    remote = remote_area_deduction(d['remoteArea'], t['remoteAreaClass'], t.get('remoteAreaDays'), d.get('remoteAreaProrate', True))

    schedule_bands = t['schedule']['bands']
    if not t['isResident']:
        status, bands = 'non_resident', []
    elif schedule_bands.get('all') is not None:
        status, bands = 'all', schedule_bands['all']
    else:
        status = 'couple' if t['maritalStatus'] == 'couple' else 'single'
        bands = nullish(schedule_bands.get(status), nullish(schedule_bands.get('single'), []))
    first_up_to = bands[0].get('upTo') if bands else None
    first_ceiling = D(first_up_to) if js_truthy(first_up_to) else ZERO
    disability = first_ceiling * D(d['disabilityExtraFraction']) if t['disability'] else ZERO

    adjusted = max0(projected - retirement_deduction - insurance - remote - disability)
    # Sec 12: approved donations up to the lower of the cap (Rs 1,00,000) and 5% of the adjusted taxable income.
    gift = t.get('donation')
    donation = (dmin(gift, D(nullish(d.get('donationCap'), '100000')), adjusted * D(nullish(d.get('donationFraction'), '0.05')))
                if gift is not None and gift > 0 and t['isResident'] else ZERO)
    taxable_after = max0(adjusted - donation)

    ex = t.get('sstExemption')
    if ex is None:
        sst_exempt = t['regime'] in ('ssf', 'pf') or annual_retirement > 0
    else:
        sst_exempt = (t['regime'] in (ex.get('regimes') or ())
                      or (js_truthy(ex.get('retirementContributors')) and annual_retirement > 0))

    applied: list[AppliedBand] = []
    gross = ZERO
    if not t['isResident']:
        gross = projected * D(t['schedule']['nonResidentRate'])
        applied.append({'upTo': None, 'rate': t['schedule']['nonResidentRate'], 'slice': _fx(projected),
                        'tax': _fx(gross), 'waived': False})
    else:
        lower = ZERO
        for b in bands:
            up_to = b.get('upTo', UNDEFINED)
            ceiling = None if up_to is None else D(up_to)
            width = taxable_after - lower if ceiling is None else ceiling - lower
            slc = dmax(0, dmin(taxable_after - lower, width))
            # SST (1% band). With the tax.sst_exemptions rule (ITA Sch. 1 s.1(1)(a) proviso; audit 07 §3.3) it is waived
            # only for the regimes the rule lists (07's reading: the contribution-based SSF) and, if the rule says so,
            # for anyone with retirement contributions. Without the rule (the recorded TS cases) the old reading applies:
            # SSF, the pf regime or any retirement contribution.
            waived = js_truthy(b.get('sst')) and sst_exempt
            tax = ZERO if waived else slc * D(b.get('rate', UNDEFINED))
            applied.append({'upTo': up_to, 'rate': b['rate'], 'slice': _fx(slc), 'tax': _fx(tax), 'waived': waived})
            gross = gross + tax
            if ceiling is not None:
                lower = ceiling
            if taxable_after <= lower:
                break

    # Female rebate: resident woman, filing individually, remuneration as sole income (plan §6.6).
    female_rebate = (gross * D(d['femaleRebate'])
                     if t['isResident'] and t['gender'] == 'female' and t['maritalStatus'] != 'couple'
                     and t['remunerationOnlyIncome'] else ZERO)
    # Non-residents pay the flat rate on gross remuneration without deductions or credits.
    medical_credit = dmin(t['medicalCost'] * D(d['medicalCreditRate']), D(d['medicalCreditCap'])) if t['isResident'] else ZERO
    annual_tax = max0(gross - female_rebate - medical_credit)
    due = max0(annual_tax - t['ytdTdsPaid'])
    tds_this_month = rupee(due if t['deductFullTaxNow'] or t['isFinalSettlement'] else due / D(remaining_months))

    mode = t.get('taxMode')
    if mode in ('flat', 'none'):
        # Rigo's "Fixed Flat Tax Rate" and "Do not calculate tax": no slabs, no projection, no SST band. The year's tax
        # shown is the rate on the projected taxable pay.
        rate = D(t.get('flatTaxRate') or 0) if mode == 'flat' else ZERO
        status, applied, gross, female_rebate, medical_credit = mode, [], projected * rate, ZERO, ZERO
        annual_tax = gross
        tds_this_month = rupee(max0(t['monthTaxable'] * rate))

    out = {
        'fiscalYearStart': t['schedule']['fiscalYearStart'], 'status': status,  # type: ignore[typeddict-item]
        'monthTaxable': _fx(paisa(t['monthTaxable'])), 'recurringTaxable': _fx(paisa(t['recurringTaxable'])),
        'recurringRetirement': _fx(paisa(t['recurringRetirement'])),
        'projectedAnnualTaxable': _fx(paisa(projected)), 'retirementDeduction': _fx(paisa(retirement_deduction)),
        'insuranceDeduction': _fx(paisa(insurance)), 'remoteAreaDeduction': _fx(remote),
        'disabilityDeduction': _fx(paisa(disability)), 'donationDeduction': _fx(paisa(donation)),
        'taxableAfterDeductions': _fx(paisa(taxable_after)), 'bands': applied, 'grossTax': _fx(paisa(gross)),
        'femaleRebate': _fx(paisa(female_rebate)), 'medicalCredit': _fx(paisa(medical_credit)),
        'annualTax': _fx(paisa(annual_tax)), 'ytdTdsPaid': _fx(paisa(t['ytdTdsPaid'])),
        'remainingMonths': remaining_months, 'tdsThisMonth': _fx(tds_this_month),
    }
    if mode in ('slab', 'flat', 'none'):
        out['taxMode'] = mode
        if mode == 'flat':
            out['flatTaxRate'] = to_fixed(rate, 4)
    return out  # type: ignore[return-value]
