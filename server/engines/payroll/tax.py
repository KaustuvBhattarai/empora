"""TDS projection (plan §11.4; port of src/tax.ts): project the year, apply the FY schedule, true up against YTD,
spread over the remaining months.
"""
from __future__ import annotations

from decimal import localcontext
from typing import Literal, NotRequired, TypedDict

from ._js import js_get, js_truthy, nullish
from .numeric import ENGINE_CONTEXT, UNDEFINED, ZERO, D, Decimal, dmax, dmin, engine_context, max0, paisa, rupee, to_dp, to_fixed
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
    housingPremium: NotRequired[Decimal]
    medicalCost: Decimal
    # Unused medical tax credit brought in from the year before (PR-21; a service input, absent in the recorded cases).
    # With it the credit is the smallest of this year's credit plus that balance, the cap and the tax.
    medicalCreditOpening: NotRequired[Decimal]
    # Donations to approved organisations this fiscal year (Sec 12).
    donation: NotRequired[Decimal]
    # Donations to the Prime Minister's Disaster Relief Fund, deducted in full (PP-20, Rigo's rule; residents only). A
    # service input, absent in the recorded cases.
    donationUncapped: NotRequired[Decimal]
    # Housing insurance premium and children's education fees paid this fiscal year (Sch. 1 s.1(16A), s.1(16B)).
    housingPremium: NotRequired[Decimal]
    educationFee: NotRequired[Decimal]
    # The tax.sst_exemptions rule: {'regimes': [...], 'retirementContributors': bool}. A service input, absent in the
    # recorded cases, which keep the waiver they were recorded with (docs/payroll-corrections.md §4.1).
    sstExemption: NotRequired[dict | None]
    monthIndexInFy: int
    deductFullTaxNow: bool
    isFinalSettlement: bool
    # The keys below are service inputs, absent in the recorded cases (which keep their output exactly).
    # Taxable pay and retirement contributions of this month whose tax is recovered when they are paid (PS-1): heads
    # set to "recover the tax in the month it is paid", or the whole of an add-on payment.
    onPaymentTaxable: NotRequired[Decimal]
    onPaymentRetirement: NotRequired[Decimal]
    # How the tax those amounts cause is recovered: 'full' in this payment (a head's "recover tax on payment"), or
    # 'distribute' over this and the remaining months of the year (Rigo's add-on "Distribute now and remaining months").
    onPaymentRecovery: NotRequired[Literal['full', 'distribute']]
    # False for an add-on payment (bonus, arrears, off-cycle): it withholds only the tax it causes, never a share of the
    # regular salary's tax (B19).
    regularShare: NotRequired[bool]
    # Months of recurring pay projected on top of the remaining ones: 1 for an add-on paid before the month's regular
    # payslip is locked, so the projection still counts this month's salary.
    extraRecurringMonths: NotRequired[int]
    # SST (the 1% band) already withheld this year (PR-2). With it, the SST and the income tax are spread each on its own.
    ytdSstPaid: NotRequired[Decimal]
    # The employee's income tax (PS-6): 'slab' (default), 'flat' (flatTaxRate x this month's taxable pay) or 'none'.
    taxMode: NotRequired[Literal['slab', 'flat', 'none']]
    flatTaxRate: NotRequired[Decimal | None]
    # The female rebate for every resident woman with remuneration only, a couple filer too (Rigo's "Female rebate
    # for all female employees"). Without it a couple filer gets none, as recorded.
    femaleRebateAllFemale: NotRequired[bool]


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
def _months(t: TaxInput) -> tuple[int, int]:
    """(remaining months including this one, months of recurring pay still to project)."""
    remaining = 1 if t['isFinalSettlement'] else max(1, 12 - t['monthIndexInFy'] + 1)
    future = 0 if t['isFinalSettlement'] else remaining - 1 + int(t.get('extraRecurringMonths') or 0)
    return remaining, future


@engine_context
def _annual(t: TaxInput, month_taxable: Decimal, month_retirement: Decimal) -> dict:
    """The year's tax on the projection, with this month's taxable pay and retirement contributions as given."""
    remaining_months, future_months = _months(t)
    projected = t['ytdTaxable'] + month_taxable + t['recurringTaxable'] * D(future_months) + t['futureOneOffs']
    annual_retirement = (t['ytdRetirement'] + month_retirement + t['recurringRetirement'] * D(future_months)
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

    # Housing insurance and children's education fees: only under a rule that has them (FY 2083/84 on), residents only.
    housing_cap, fee_rule = d.get('housingInsuranceCap'), d.get('educationFee')
    housing = (dmin(t.get('housingPremium') or ZERO, D(housing_cap))
               if housing_cap is not None and t['isResident'] else ZERO)
    education = (dmin((t.get('educationFee') or ZERO) * D(fee_rule['rate']), D(fee_rule['cap']))
                 if fee_rule and t['isResident'] else ZERO)
    adjusted = max0(projected - retirement_deduction - insurance - remote - disability - housing - education)
    # Sec 12: approved donations up to the lower of the cap (Rs 1,00,000) and 5% of the adjusted taxable income.
    gift = t.get('donation')
    donation = (dmin(gift, D(nullish(d.get('donationCap'), '100000')), adjusted * D(nullish(d.get('donationFraction'), '0.05')))
                if gift is not None and gift > 0 and t['isResident'] else ZERO)
    relief = D(t['donationUncapped']) if 'donationUncapped' in t and t['isResident'] else ZERO
    relief = dmin(relief, max0(adjusted - donation))
    taxable_after = max0(adjusted - donation - relief)

    ex = t.get('sstExemption')
    if ex is None:
        sst_exempt = t['regime'] in ('ssf', 'pf') or annual_retirement > 0
    else:
        sst_exempt = (t['regime'] in (ex.get('regimes') or ())
                      or (js_truthy(ex.get('retirementContributors')) and annual_retirement > 0))

    applied: list[AppliedBand] = []
    gross = ZERO
    sst_tax = ZERO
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
            if js_truthy(b.get('sst')):
                sst_tax = sst_tax + tax
            if ceiling is not None:
                lower = ceiling
            if taxable_after <= lower:
                break

    # Female rebate: resident woman, filing individually, remuneration as sole income (plan §6.6). With
    # femaleRebateAllFemale (a service input) a couple filer gets it too.
    individually = t['maritalStatus'] != 'couple' or js_truthy(t.get('femaleRebateAllFemale'))
    female_rebate = (gross * D(d['femaleRebate'])
                     if t['isResident'] and t['gender'] == 'female' and individually
                     and t['remunerationOnlyIncome'] else ZERO)
    # Non-residents pay the flat rate on gross remuneration without deductions or credits.
    medical_credit = dmin(t['medicalCost'] * D(d['medicalCreditRate']), D(d['medicalCreditCap'])) if t['isResident'] else ZERO
    if t['isResident'] and 'medicalCreditOpening' in t:
        medical_credit = dmin(t['medicalCost'] * D(d['medicalCreditRate']) + D(t['medicalCreditOpening']),
                              D(d['medicalCreditCap']), max0(gross - female_rebate))
    annual_tax = max0(gross - female_rebate - medical_credit)
    return {'status': status, 'remaining': remaining_months, 'projected': projected, 'retirement': retirement_deduction,
            'retirementActual': annual_retirement, 'retirementLimit': D(d['retirementCap']),
            'retirementOneThird': projected / D(d['retirementDivisor']),
            'insurance': insurance, 'remote': remote, 'disability': disability, 'donation': donation, 'relief': relief,
            'taxableAfter': taxable_after, 'bands': applied, 'gross': gross, 'femaleRebate': female_rebate,
            'medicalCredit': medical_credit, 'annualTax': annual_tax,
            'housing': housing, 'housingCap': housing_cap, 'education': education, 'feeRule': fee_rule,
            # The SST part of the year's tax (PR-2): the 1% band's share of the tax before the female rebate and the
            # medical credit, applied to the tax after them (both taxes get the same rebate), never more than the tax.
            # Without a rebate or credit it is the 1% band's tax exactly; 0 when waived.
            'sst': dmin(sst_tax * annual_tax / gross, annual_tax) if gross > 0 else ZERO}


def sst_part(tds, tax: dict | None) -> Decimal:
    """The social security tax (SST, the 1% band) in a payslip's TDS: the one split every report, the deposit and
    the voucher use (PR-2). A payslip that carries its split gives the SST it withheld; an older one is estimated from
    its own tax computation: the 1% band's share of the tax before the female rebate and the medical credit, never
    more than the TDS (dividing by the tax after the rebate overstated a woman's SST)."""
    with localcontext(ENGINE_CONTEXT):
        withheld = D(tds or 0)
        if not tax or withheld <= 0:
            return ZERO
        if tax.get('sstWithheld') is not None:
            return dmin(D(tax['sstWithheld']), withheld)
        bands = tax.get('bands') or []
        first = bands[0] if bands else None
        before = D(tax.get('grossTax') or 0)
        if not first or first.get('waived') or first.get('rate') != '0.01' or before <= 0:
            return ZERO
        return dmin(to_dp(withheld * D(first['tax']) / before, 2), withheld)


# Inputs only the service passes; any of them switches on the PS-1, PR-2 and PS-6 output.
_SERVICE_KEYS = ('onPaymentTaxable', 'onPaymentRetirement', 'onPaymentRecovery', 'regularShare', 'extraRecurringMonths',
                 'ytdSstPaid', 'taxMode', 'femaleRebateAllFemale')


@engine_context
def compute_tds(t: TaxInput) -> TaxDetail:
    a = _annual(t, t['monthTaxable'], t['monthRetirement'])
    remaining_months = a['remaining']
    full_now = t['deductFullTaxNow'] or t['isFinalSettlement']
    out: dict = {
        'fiscalYearStart': t['schedule']['fiscalYearStart'], 'status': a['status'],
        'monthTaxable': _fx(paisa(t['monthTaxable'])), 'recurringTaxable': _fx(paisa(t['recurringTaxable'])),
        'recurringRetirement': _fx(paisa(t['recurringRetirement'])),
        'projectedAnnualTaxable': _fx(paisa(a['projected'])), 'retirementDeduction': _fx(paisa(a['retirement'])),
        'insuranceDeduction': _fx(paisa(a['insurance'])), 'remoteAreaDeduction': _fx(a['remote']),
        'disabilityDeduction': _fx(paisa(a['disability'])), 'donationDeduction': _fx(paisa(a['donation'])),
        **({'pmReliefFundDeduction': _fx(paisa(a['relief']))} if 'donationUncapped' in t else {}),
        **({'housingInsuranceDeduction': _fx(paisa(a['housing']))} if a['housingCap'] is not None else {}),
        **({'educationFeeDeduction': _fx(paisa(a['education']))} if a['feeRule'] else {}),
        'taxableAfterDeductions': _fx(paisa(a['taxableAfter'])), 'bands': a['bands'], 'grossTax': _fx(paisa(a['gross'])),
        'femaleRebate': _fx(paisa(a['femaleRebate'])), 'medicalCredit': _fx(paisa(a['medicalCredit'])),
        'annualTax': _fx(paisa(a['annualTax'])), 'ytdTdsPaid': _fx(paisa(t['ytdTdsPaid'])),
        'remainingMonths': remaining_months,
    }
    if not any(k in t for k in _SERVICE_KEYS):
        # The recorded cases: one figure, spread over the remaining months.
        due = max0(a['annualTax'] - t['ytdTdsPaid'])
        out['tdsThisMonth'] = _fx(rupee(due if full_now else due / D(remaining_months)))
        return out  # type: ignore[return-value]

    split = 'ytdSstPaid' in t
    ytd_sst = t.get('ytdSstPaid') or ZERO
    mode = t.get('taxMode') or 'slab'
    out['taxMode'] = mode
    if mode in ('flat', 'none'):
        # A flat rate on this month's taxable pay, whatever the year-to-date; or no tax at all. No projection, no SST.
        rate = D(t.get('flatTaxRate') or 0) if mode == 'flat' else ZERO
        _, future = _months(t)
        projected = t['ytdTaxable'] + t['monthTaxable'] + t['recurringTaxable'] * D(future) + t['futureOneOffs']
        now = rupee(max0(t['monthTaxable'] * rate))
        out.update({'status': mode, 'bands': [], 'grossTax': _fx(paisa(projected * rate)), 'femaleRebate': '0.00',
                    'medicalCredit': '0.00', 'annualTax': _fx(paisa(projected * rate)),
                    'tdsThisMonth': _fx(now), **({'flatTaxRate': to_fixed(rate, 4)} if mode == 'flat' else {})})
        if split:
            out.update({'annualSst': '0.00', 'annualIncomeTax': out['annualTax'], 'sstThisMonth': '0.00',
                        'incomeTaxThisMonth': _fx(now), 'ytdSstPaid': _fx(paisa(ytd_sst))})
        return out  # type: ignore[return-value]

    regular_share = t.get('regularShare', True) is not False
    on_taxable = t.get('onPaymentTaxable') or ZERO
    on_retirement = t.get('onPaymentRetirement') or ZERO
    recovery = 'distribute' if t.get('onPaymentRecovery') == 'distribute' else 'full'
    on_payment = not on_taxable.is_zero() or not on_retirement.is_zero()
    without = _annual(t, t['monthTaxable'] - on_taxable, t['monthRetirement'] - on_retirement) if on_payment else a
    # The year's tax in two parts (SST and income tax), with and without this month's on-payment amounts. Without the
    # SST split (no ytdSstPaid) the whole tax is one part.
    sst_with, sst_without = (a['sst'], without['sst']) if split else (ZERO, ZERO)
    it_with, it_without = a['annualTax'] - sst_with, without['annualTax'] - sst_without

    def part(with_: Decimal, without_: Decimal, paid: Decimal) -> tuple[Decimal, Decimal]:
        """(withheld now, of which the tax the on-payment amounts cause) for one part of the year's tax."""
        if full_now:
            return rupee(max0(with_ - paid)), ZERO
        spread = max0(without_ - paid) / D(remaining_months) if regular_share else ZERO
        caused = max0(with_ - without_)
        caused_now = rupee(caused if recovery == 'full' else caused / D(remaining_months))
        # Never more than is still due for the year: an earlier over-withholding is credited first.
        return dmin(rupee(spread) + caused_now, rupee(max0(with_ - paid))), caused_now

    sst_now, sst_caused = part(sst_with, sst_without, ytd_sst)
    it_now, it_caused = part(it_with, it_without, t['ytdTdsPaid'] - ytd_sst)
    out['tdsThisMonth'] = _fx(sst_now + it_now)
    if on_payment or not regular_share:
        out.update({'onPaymentTaxable': _fx(paisa(on_taxable)), 'annualTaxWithout': _fx(paisa(without['annualTax'])),
                    'onPaymentTax': _fx(paisa(max0(a['annualTax'] - without['annualTax']))),
                    'onPaymentTaxThisMonth': _fx(sst_caused + it_caused), 'onPaymentRecovery': recovery,
                    'regularShare': regular_share})
    if split:
        out.update({'annualSst': _fx(paisa(sst_with)), 'annualIncomeTax': _fx(paisa(it_with)), 'sstThisMonth': _fx(sst_now),
                    'incomeTaxThisMonth': _fx(it_now), 'ytdSstPaid': _fx(paisa(ytd_sst)),
                    # The retirement deduction's parts (PR-14): the smallest of them is the deduction.
                    'retirementActual': _fx(paisa(a['retirementActual'])), 'retirementLimit': _fx(a['retirementLimit']),
                    'retirementOneThird': _fx(paisa(a['retirementOneThird'])),
                    'ytdTaxable': _fx(paisa(t['ytdTaxable'])), 'futureOneOffs': _fx(paisa(t['futureOneOffs'])),
                    'futureMonths': _months(t)[1]})
    return out  # type: ignore[return-value]
