"""Engine input and output shapes (port of src/types.ts).

Keys stay camelCase, exactly as in the TS engine and the golden JSON fixtures, so inputs can be passed straight from
JSON and results compared field for field with the TS output. Money is a decimal string ('40000', '4400.00').
"""
from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

Regime = Literal['ssf', 'pf', 'none']
ComponentType = Literal['earning', 'deduction', 'employer_contribution', 'statistical']
ProrationBasis = Literal['bs_calendar_days', 'fixed_30', '26_day']
Gender = Literal['male', 'female', 'other']
MaritalStatus = Literal['single', 'couple']
# Income Tax Rules 2059: remote areas A to E (RigoHR's Ka, Kha, Ga, Gha, Nga).
RemoteArea = Literal['A', 'B', 'C', 'D', 'E']


class ComponentDef(TypedDict):
    code: str
    type: ComponentType
    nameEn: str
    nameNe: NotRequired[str | None]
    # DSL formula; None = amount comes from the assignment base amount, one-time inputs or a built-in rule for that code.
    formula: NotRequired[str | None]
    # DSL condition; when false the component is skipped.
    condition: NotRequired[str | None]
    dependsOnPaymentDays: bool
    taxable: bool
    statutory: NotRequired[bool]
    # An earning whose amount may be negative (a reversal or recovery line that reduces gross and taxable pay).
    allowNegative: NotRequired[bool]
    rounding: Literal['paisa', 'rupee']
    sortOrder: int
    # Tax treatment (PS-1; service inputs, absent in the recorded cases, which use the built-in ONE_OFF codes): a
    # 'one_time' earning is not projected over the remaining months, and with taxOnPayment its tax is recovered in
    # full in the month it is paid.
    taxTreatment: NotRequired[Literal['regular', 'one_time']]
    taxOnPayment: NotRequired[bool]
    # Prorate for days employed (joiners and leavers), apart from deducting unpaid leave (dependsOnPaymentDays; PS-2, a
    # service input). Absent: dependsOnPaymentDays alone decides, by days paid, as recorded.
    prorateService: NotRequired[bool]
    # A rate head (PS-21; service input): the base amount is a rate per unit, day or hour, paid × units.
    rateBasis: NotRequired[Literal['unit', 'day', 'hour']]


class TaxBand(TypedDict):
    """Cumulative band: taxable income up to upTo (None = no ceiling) taxed at rate; sst marks the social security tax band."""
    upTo: str | None
    rate: str
    sst: NotRequired[bool]


class TaxBands(TypedDict, total=False):
    # FY 2083/84 onward: one table for everyone ('all'). Earlier: 'single' and 'couple'.
    all: list[TaxBand]
    single: list[TaxBand]
    couple: list[TaxBand]


class TaxSchedule(TypedDict):
    fiscalYearStart: int
    bands: TaxBands
    nonResidentRate: str


class TaxDeductionRules(TypedDict):
    retirementCap: str
    retirementFraction: str
    retirementDivisor: str
    lifePremiumCap: str
    healthPremiumCap: str
    remoteArea: dict[str, str]
    # False: a year with remote-area days takes the largest whole class amount instead of pro-rating by days (PR-23).
    remoteAreaProrate: NotRequired[bool]
    disabilityExtraFraction: str
    medicalCreditRate: str
    medicalCreditCap: str
    femaleRebate: str
    # Income Tax Act Sec 12: donations to approved organisations, up to the lower of the cap and a fraction of
    # adjusted taxable income.
    donationCap: NotRequired[str]
    donationFraction: NotRequired[str]
    # Sch. 1 s.1(16A): private building (housing) insurance premium, up to the cap. Absent: no such deduction.
    housingInsuranceCap: NotRequired[str]
    # Sch. 1 s.1(16B): children's education fees, rate x fees paid in the year, up to the cap. Absent: no deduction.
    educationFee: NotRequired[dict[str, str]]


# Rules resolved by the caller as of the pay period (plan §6.13). Keys mirror rule_version.rule_key; extra keys are
# allowed (formulas read them with rule()), so this is a plain dict in practice.
RuleSet = TypedDict('RuleSet', {
    'tax.schedule': TaxSchedule,
    'tax.deductions': TaxDeductionRules,
    'ssf.rates': dict[str, Any],
    'pf.rates': dict[str, str],
    'ot.multiplier': dict[str, str],
    'festival.allowance': dict[str, Any],
    'min_wage': dict[str, str],
})


class PayrollPolicy(TypedDict):
    prorationBasis: ProrationBasis
    hourlyDivisor: int
    rounding: Literal['half_up_rupee', 'paisa']
    # Plan §11.4 includes the employer retirement contribution in taxable income (confirm with the CA, Gap G-1).
    includeEmployerContributionInIncome: bool
    fullTime: bool
    # Rigo's "Allow negative net salary": withholding and loan instalments are not cut to the pay left. Default off.
    allowNegativeNet: NotRequired[bool]


class EmployeeInput(TypedDict):
    id: str
    code: str
    nameEn: str
    nameNe: NotRequired[str | None]
    gender: Gender | None
    maritalStatus: MaritalStatus | None
    isResident: bool
    regime: Regime
    remoteAreaClass: RemoteArea | None
    # Days of the fiscal year at each remote-area class, the better of the remote-area posting (PR-23) and the work site
    # (AT-19) on each day; when present it replaces remoteAreaClass: {'days': {'A': 123}, 'fyDays': 365}.
    remoteAreaDays: NotRequired[dict | None]
    disability: bool
    otEligible: bool
    # Month (1-12) chosen for the festival allowance (Sec 37(2)); None = Ashwin.
    festivalMonth: int | None
    # Female rebate applies only when remuneration is the woman's sole income (plan §6.6). Default True.
    remunerationOnlyIncome: NotRequired[bool]
    # Income tax (PS-6; service inputs): 'slab' (default), 'flat' at flatTaxRate of the month's taxable pay, or 'none'.
    taxMode: NotRequired[Literal['slab', 'flat', 'none']]
    flatTaxRate: NotRequired[str | None]
    # Eligible statuses (PS-16; service inputs): the worker category's name, the level's name and the employment type,
    # for conditions such as worker_category == 'Permanent'.
    workerCategory: NotRequired[str | None]
    level: NotRequired[str | None]
    employmentType: NotRequired[str | None]


class PeriodInput(TypedDict):
    bsYear: int
    bsMonth: int
    daysInMonth: int
    fiscalYearStart: int
    # 1 = Shrawan ... 12 = Ashadh.
    monthIndexInFy: int


class NightOt(TypedDict):
    # Overtime minutes worked in the night window on one day, and the premium rate recorded for that day.
    minutes: int
    rate: str


class AttendanceInput(TypedDict):
    # Days paid in this period (calendar days of the BS month minus unpaid days).
    paidDays: str
    lopDays: str
    otHours: str
    otDayType: NotRequired[Literal['working', 'weekly_off', 'holiday']]
    # Days of employment in the period (26-day proration of joiners and leavers).
    employedDays: NotRequired[str]
    # Overtime minutes by day type, paid at each day type's ot.multiplier (adds up to otHours); without it all
    # overtime is paid at the otDayType (default working) rate, as the recorded cases are.
    otMinutesByDayType: NotRequired[dict[str, int]]
    # Night premium on overtime: hourly basic x rate for each hour in the night window.
    nightOt: NotRequired[list[NightOt]]


class YtdInput(TypedDict):
    taxable: str
    tdsPaid: str
    retirementEmployee: str
    retirementEmployer: str
    festivalPaid: bool
    # SST (1% band) withheld so far this year (PR-2; a service input).
    sstPaid: NotRequired[str]


class DeclarationInput(TypedDict):
    lifePremium: str
    healthPremium: str
    citMonthly: str
    medicalCost: str
    otherRetirementAnnual: str
    # Donations to approved organisations in the fiscal year (Sec 12); 0 when absent.
    donation: NotRequired[str]
    # Housing insurance premium for the year (declared, or the year's housing policies, PP-19) and children's education
    # fees approved for it; 0 when absent. Deducted only under tax.deductions.housingInsuranceCap / educationFee.
    housingPremium: NotRequired[str]
    educationFee: NotRequired[str]
    # A CIT plan by percent (PP-18): the month's CIT is citRate x the month's amounts of citBaseCodes, not citMonthly.
    citRate: NotRequired[str]
    citBaseCodes: NotRequired[list[str]]


class LoanInput(TypedDict):
    id: str
    emi: str
    remaining: str
    kind: NotRequired[Literal['loan', 'advance']]
    # The deduction component (the loan or advance scheme's head) the instalment is recovered on; LOAN when absent.
    # A component of that code must be in the input's components for the instalment to be taken.
    code: NotRequired[str]


class RecurringOverride(TypedDict):
    taxable: str
    retirement: str


class ExtrasInput(TypedDict, total=False):
    # Months of service inside this fiscal year, for festival allowance proration (default 12).
    monthsOfServiceInFy: int
    forceFestivalAllowance: bool
    # Final settlement: encash this many leave days at last basic / divisor.
    leaveEncashDays: str
    leaveEncashDivisor: int
    # Basic at the latest rate when a salary revision was day-weighted this period; encashment uses the last basic.
    lastBasic: str
    # Final settlement: positive = notice pay to employee, negative = deduction in lieu of notice.
    noticePay: str
    isFinalSettlement: bool
    deductFullTaxNow: bool
    # Loan recovery in full at final settlement.
    recoverLoansInFull: bool
    # For one-off runs (supplementary, arrears, bonus) in a period whose regular run is already locked: the regular
    # run's recurring monthly figures, so the annual projection stays correct without salary lines.
    recurringOverride: RecurringOverride
    # Arrears: the basic-pay part of the ARREARS line, on which SSF, PF and gratuity are also due (may be negative).
    arrearsBasic: str
    # A final settlement whose month a locked regular run already paid: no salary lines, but overtime, festival
    # allowance and leave encashment are worked out on this monthly basic.
    settlementBasic: str
    # An add-on payment (bonus, arrears, off-cycle, supplementary; PS-1): it withholds only the tax it causes,
    # recovered 'distribute' (now and over the remaining months, Rigo's default), 'full' (now) or 'defer' (none now, PP-15).
    addOnTaxRecovery: Literal['full', 'distribute', 'defer']
    # The add-on is paid before the month's regular payslip is locked: project this month's recurring pay too.
    projectCurrentMonth: bool
    # Rigo's "Female rebate for all female employees" (couple filers too).
    femaleRebateAllFemale: bool


class OneTimeInput(TypedDict):
    code: str
    amount: str
    # The units of a rate head (PS-21) in place of an amount (then '0').
    units: NotRequired[str]
    note: NotRequired[str]


class WageInput(TypedDict):
    """A daily or hourly wage (docs/industrial-baseline.md §6): units are the days or hours paid in the period."""
    basis: Literal['daily', 'hourly']
    rate: str
    units: str
    hoursPerDay: int | str


class PayrollInput(TypedDict):
    employee: EmployeeInput
    period: PeriodInput
    components: list[ComponentDef]
    baseAmounts: dict[str, str]
    inputs: list[OneTimeInput]
    attendance: AttendanceInput
    ytd: YtdInput
    declaration: DeclarationInput
    loans: list[LoanInput]
    rules: RuleSet
    policy: PayrollPolicy
    extras: NotRequired[ExtrasInput]
    wage: NotRequired[WageInput]
    # Rate heads' days or hours from attendance (PS-21), where no input gives their units: {code: units}.
    rateUnits: NotRequired[dict[str, str]]


class Line(TypedDict):
    code: str
    type: ComponentType
    nameEn: str
    nameNe: str | None
    amount: str
    taxable: bool
    basis: dict[str, Any]
    sortOrder: int


class AppliedBand(TypedDict):
    upTo: str | None
    rate: str
    slice: str
    tax: str
    waived: bool


class TaxDetail(TypedDict):
    fiscalYearStart: int
    status: Literal['single', 'couple', 'all', 'non_resident', 'flat', 'none']
    monthTaxable: str
    recurringTaxable: str
    recurringRetirement: str
    projectedAnnualTaxable: str
    retirementDeduction: str
    insuranceDeduction: str
    remoteAreaDeduction: str
    disabilityDeduction: str
    donationDeduction: NotRequired[str]
    # Only under a tax.deductions rule that has housingInsuranceCap or educationFee.
    housingInsuranceDeduction: NotRequired[str]
    educationFeeDeduction: NotRequired[str]
    taxableAfterDeductions: str
    bands: list[AppliedBand]
    grossTax: str
    femaleRebate: str
    medicalCredit: str
    annualTax: str
    ytdTdsPaid: str
    remainingMonths: int
    tdsThisMonth: str
    # Service output (absent in the recorded cases): tax mode, the tax on-payment amounts cause (PS-1) and the SST and
    # income tax split (PR-2).
    taxMode: NotRequired[str]
    flatTaxRate: NotRequired[str]
    onPaymentTaxable: NotRequired[str]
    annualTaxWithout: NotRequired[str]
    onPaymentTax: NotRequired[str]
    onPaymentTaxThisMonth: NotRequired[str]
    onPaymentRecovery: NotRequired[str]
    regularShare: NotRequired[bool]
    annualSst: NotRequired[str]
    annualIncomeTax: NotRequired[str]
    sstThisMonth: NotRequired[str]
    incomeTaxThisMonth: NotRequired[str]
    ytdSstPaid: NotRequired[str]
    # SST actually withheld on this payslip, after any cap (what reports and the next year-to-date read).
    sstWithheld: NotRequired[str]


class LoanInstallment(TypedDict):
    loanId: str
    amount: str


class Explain(TypedDict):
    code: str
    text: str


class PayrollResult(TypedDict):
    lines: list[Line]
    gross: str
    taxable: str
    tds: str
    employeeStatutory: str
    employerStatutory: str
    totalDeductions: str
    net: str
    paidDays: str
    lopDays: str
    otHours: str
    payableFraction: str
    tax: TaxDetail
    ssfAllocation: dict[str, str] | None
    loanInstallments: list[LoanInstallment]
    explain: list[Explain]
    flags: list[str]
