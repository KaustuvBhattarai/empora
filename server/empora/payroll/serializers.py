"""
The payroll request contract (the zod schemas of payroll/routes.ts, compliance.ts and tax-savings.ts) as DRF
serializers. Field names are the TS body and query keys, so JSON clients, the page forms and the services speak the
same shape; `empora.core.validation.validate` reports problems in the TS issue list.
"""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlsplit
import re

from rest_framework import serializers
from rest_framework.fields import empty

from empora.core.validation import IsoDateField, MoneyField
from empora.db.models import PayrollHold, PayrollOpeningBalance, PayrollRun, SalaryComponent

CODE_RE = r'^[A-Z][A-Z0-9_]{1,30}$'
RUN_TYPES = tuple(t for t in PayrollRun.RunType.values if t != PayrollRun.RunType.BONUS)   # bonus runs have their own route
COMPONENT_TYPES = tuple(SalaryComponent.Type.values)
RATE_BASES = ('unit', 'day', 'hour')
ROUNDINGS = tuple(SalaryComponent.Rounding.values)
TAX_TREATMENTS = ('regular', 'one_time')
# Rigo's add-on "Additional tax recovery": distribute now and over the remaining months, in full now, or (PP-15) none
# now, the following regular runs recovering it.
TAX_RECOVERIES = ('distribute', 'full', 'defer')
HOLD_FILTERS = (*PayrollHold.Status.values, 'open')
RELEASE_MODES = tuple(PayrollHold.ReleaseMode.values)
OPENING_SOURCES = tuple(PayrollOpeningBalance.Source.values)
DECL_FIELDS = ('lifePremium', 'healthPremium', 'citMonthly', 'medicalCost', 'otherRetirementAnnual', 'donation', 'housingPremium')
OPENING_REFINE = 'taxable income cannot be more than gross plus the employer contribution'


# ---------------------------------------------------------------- field helpers (the zod field shapes)

def text(*, min: int | None = None, max: int | None = None, trim: bool = False, required: bool = True, null: bool = False,
         default=empty, regex: str | None = None, regex_message: str = 'Invalid string') -> serializers.CharField:
    """A string field: `min`/`max` length, `trim` like zod .trim(), `null` for nullish, `regex` with its message."""
    kw: dict = {'trim_whitespace': trim, 'required': required and default is empty, 'allow_null': null}
    if default is not empty:
        kw['default'] = default
    if max is not None:
        kw['max_length'] = max
    messages = {}
    if min:
        kw['min_length'] = min
        messages['blank'] = f'Too small: expected string to have >={min} characters'
    else:
        kw['allow_blank'] = True
    if regex:
        messages['invalid'] = regex_message
        return serializers.RegexField(regex, error_messages=messages, **kw)
    return serializers.CharField(error_messages=messages, **kw)


def _not_negative(v: str) -> None:
    if isinstance(v, str) and v.startswith('-'):
        raise serializers.ValidationError('must not be negative')


def amount(**kw) -> MoneyField:
    """A money amount as a string with up to 2 decimals that must not be negative."""
    return MoneyField(validators=[_not_negative], trim_whitespace=False, **kw)


def money(**kw) -> MoneyField:
    """A money amount that may be negative (notice pay deducted)."""
    return MoneyField(trim_whitespace=False, **kw)


def fiscal_year(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=2070, max_value=2200, **kw)


def bs_month(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, max_value=12, **kw)


def uuid_list(**kw) -> serializers.ListField:
    return serializers.ListField(child=serializers.UUIDField(), **kw)


def is_url(v: str) -> bool:
    """A parseable absolute URL: a scheme and, for http(s), a host."""
    try:
        u = urlsplit(v)
    except ValueError:
        return False
    if not re.match(r'^[A-Za-z][A-Za-z0-9+.-]*$', u.scheme or '') or any(c.isspace() for c in v):
        return False
    return bool(u.netloc) if u.scheme.lower() in ('http', 'https') else True


# ---------------------------------------------------------------- rules, components, structures, assignments

class ComponentsQueryIn(serializers.Serializer):
    """Rigo's Incomes and Deductions list (PS-16): by type, Active or Archived, and a search over code and name."""
    type = serializers.ChoiceField(COMPONENT_TYPES, required=False)
    active = serializers.BooleanField(required=False, allow_null=True, default=None)
    q = text(max=60, trim=True, required=False)


class RulesQueryIn(serializers.Serializer):
    key = text(required=False)
    asOf = IsoDateField(required=False)


class RuleIn(serializers.Serializer):
    ruleKey = text(min=1, max=60)
    validFromAd = IsoDateField()
    validToAd = IsoDateField(required=False, allow_null=True)
    validFromBs = text()
    validToBs = text(required=False, null=True)
    value = serializers.JSONField(required=False, allow_null=True)   # null is refused by the service with a clear message
    sourceUrl = text(required=False, regex=r'^https?://', regex_message='source must be an http(s) link')
    note = text(max=500, required=False)
    supersedesId = serializers.UUIDField(required=False)

    def validate_sourceUrl(self, v):
        if not is_url(v):
            raise serializers.ValidationError('Invalid URL')
        return v


class ComponentIn(serializers.Serializer):
    code = text(regex=CODE_RE)
    nameEn = text(min=1)
    nameNe = text(required=False)
    type = serializers.ChoiceField(COMPONENT_TYPES)
    formula = text(max=500, required=False, null=True)
    condition = text(max=500, required=False, null=True)
    dependsOnPaymentDays = serializers.BooleanField(default=False)
    taxable = serializers.BooleanField(default=True)
    rounding = serializers.ChoiceField(ROUNDINGS, default=SalaryComponent.Rounding.PAISA)
    sortOrder = serializers.IntegerField(default=100)
    active = serializers.BooleanField(default=True)
    # An earning that may carry a negative one-time amount (a reversal that reduces gross and taxable pay).
    allowNegative = serializers.BooleanField(required=False)
    # Rigo's Treatment and Tax Payment (PS-1). Left out: a new head is Regular (One time for the built-in one-off
    # heads) with its tax spread over the year; an edit keeps the current values.
    taxTreatment = serializers.ChoiceField(TAX_TREATMENTS, required=False)
    taxOnPayment = serializers.BooleanField(required=False)
    # Prorate for days employed (PS-2), apart from dependsOnPaymentDays ("Deduct unpaid leave"). Left out: a new head
    # follows dependsOnPaymentDays (as before the switch existed); an edit keeps the current value.
    prorateService = serializers.BooleanField(required=False)
    # A deduction that counts toward the retirement deduction (PS-17: an other fund withheld monthly). Left out: off
    # for a new head; an edit keeps the current value.
    retirementFund = serializers.BooleanField(required=False)
    # Rigo's Tax Certificate Income Groups (PS-22): heads with the same group print as one line; null clears it.
    certificateGroup = text(max=80, trim=True, required=False, null=True)
    # A rate head (PS-21): paid at the salary amount per unit, day or hour. null: an amount, as before.
    rateBasis = serializers.ChoiceField(RATE_BASES, required=False, allow_null=True)


class ComponentPatchIn(ComponentIn):
    """Every key may be left out; the defaults still fill missing keys (the TS route's zod .partial())."""
    code = text(regex=CODE_RE, required=False)
    nameEn = text(min=1, required=False)
    type = serializers.ChoiceField(COMPONENT_TYPES, required=False)


class ComponentRefIn(serializers.Serializer):
    code = text()


def component_list():
    return ComponentRefIn(many=True, allow_empty=False)


class StructureIn(serializers.Serializer):
    code = text(min=1, max=20)
    nameEn = text(min=1)
    nameNe = text(max=120, required=False, null=True)
    components = component_list()


class StructureVersionIn(serializers.Serializer):
    components = component_list()


class StructurePatchIn(serializers.Serializer):
    nameEn = text(min=1, max=120)
    nameNe = text(max=120, required=False, null=True)


class AttendanceGridIn(serializers.Serializer):
    """Salary attendance (AT-4): branch, department (with the units below it) and employee."""
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


class EmployeeQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)


class AssignmentIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    structureVersionId = serializers.UUIDField()
    # `from` is a Python keyword: declared in __init__ below.
    baseAmounts = serializers.DictField(child=amount())
    # A daily or hourly wage (docs/industrial-baseline.md §6): BASIC is wageRate times the days or hours paid.
    wageBasis = serializers.ChoiceField(['monthly', 'daily', 'hourly'], required=False)
    wageRate = amount(required=False, allow_null=True)
    # The pay change (PS-8): Rigo's event reason, the note, and the structure heads disabled from this start.
    reasonCode = text(max=60, required=False, null=True)
    note = text(max=1000, required=False, null=True)
    disabledCodes = serializers.ListField(child=text(min=1, max=60), required=False, max_length=200)
    # Heads paid from the defined pay matrix (PS-25), with no amount here.
    matrixCodes = serializers.ListField(child=text(regex=CODE_RE), required=False, max_length=20)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


# ---------------------------------------------------------------- declarations and loans

class DeclarationAmountsIn(serializers.Serializer):
    lifePremium = amount(default='0')
    healthPremium = amount(default='0')
    citMonthly = amount(default='0')
    medicalCost = amount(default='0')
    otherRetirementAnnual = amount(default='0')
    donation = amount(default='0')
    # Private building (housing) insurance premium of the year (PR-9).
    housingPremium = amount(default='0')


class DeclarationQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    fiscalYearStart = serializers.IntegerField()


class DeclarationIn(DeclarationAmountsIn):
    employeeId = serializers.UUIDField(required=False)
    # CIT paid outside payroll this year (PS-17); HR only, kept as it is when left out.
    externalCit = amount(required=False)
    fiscalYearStart = serializers.IntegerField()
    submit = serializers.BooleanField(default=True)


class DeclarationVerifyIn(serializers.Serializer):
    fiscalYearStart = serializers.IntegerField()
    decision = serializers.ChoiceField(('verified', 'rejected'))
    reason = text(trim=True, max=500, required=False)

    def validate(self, attrs):
        # A rejection always says why: the employee sees the reason with the rejected declaration.
        if attrs.get('decision') == 'rejected' and not (attrs.get('reason') or '').strip():
            raise serializers.ValidationError({'reason': 'Give a reason for the rejection'})
        return attrs


# Loans and advances: empora/payroll/loans.py (LoanPlanIn, LoanPatchIn).


# ---------------------------------------------------------------- periods and runs

class ProjectedOverrideIn(serializers.Serializer):
    """An explicit reason to pay a projected BS month (no official source for its length yet; audited, see
    empora/core/bs_months.py require_projected_override)."""
    reason = text(min=5, max=500, trim=True)


class PeriodIn(serializers.Serializer):
    bsYear = serializers.IntegerField()
    bsMonth = bs_month()
    projectedOverride = ProjectedOverrideIn(required=False)


class RunIn(serializers.Serializer):
    periodId = serializers.UUIDField()
    runType = serializers.ChoiceField(RUN_TYPES, default=PayrollRun.RunType.REGULAR)
    referencesRunId = serializers.UUIDField(required=False)
    # Arrears covering several locked months at once (each a regular or final settlement run).
    referencesRunIds = uuid_list(required=False, min_length=1, max_length=24)
    employeeIds = uuid_list(required=False)
    noticePay = money(required=False)
    notes = text(max=1000, required=False)
    projectedOverride = ProjectedOverrideIn(required=False)
    # How an add-on run (bonus, arrears, off-cycle, supplementary) recovers the tax its pay causes (PS-1): 'distribute'
    # now and over the remaining months (Rigo's default), or 'full' now. Left out: the payroll policy's choice.
    taxRecovery = serializers.ChoiceField(TAX_RECOVERIES, required=False)
    # Add-on pay (PP-15): the run's name, whether its payslips are shown to employees, and a festival rule whose
    # estimate the (off-cycle) run pays as the festival allowance.
    name = text(min=1, max=120, trim=True, required=False)
    showOnPayslip = serializers.BooleanField(default=True)
    festivalRuleId = serializers.UUIDField(required=False)


class BonusRunIn(serializers.Serializer):
    periodId = serializers.UUIDField()
    fiscalYearStart = serializers.IntegerField()
    netProfit = amount()
    projectedOverride = ProjectedOverrideIn(required=False)
    # How an add-on run (bonus, arrears, off-cycle, supplementary) recovers the tax its pay causes (PS-1): 'distribute'
    # now and over the remaining months (Rigo's default), or 'full' now. Left out: the payroll policy's choice.
    taxRecovery = serializers.ChoiceField(TAX_RECOVERIES, required=False)


class InputLineIn(serializers.Serializer):
    """A one-time amount, or the units (days, hours or units) of a rate head (PS-21)."""
    employeeId = serializers.UUIDField()
    componentCode = text(regex=CODE_RE)
    amount = money(required=False)
    units = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'), required=False,
                                     coerce_to_string=True)
    note = text(max=200, required=False)

    def validate(self, attrs):
        if ('amount' in attrs) == ('units' in attrs):
            raise serializers.ValidationError('give an amount or units, not both')
        return attrs


class InputsIn(serializers.Serializer):
    inputs = InputLineIn(many=True, allow_empty=False, max_length=5000)


class InputPatchIn(serializers.Serializer):
    amount = money(required=False)
    note = text(max=200, required=False, null=True)


class ReasonIn(serializers.Serializer):
    """Why a run is rejected, reopened or cancelled (kept in the audit log)."""
    reason = text(trim=True, min=5, max=500)


class MarkIn(serializers.Serializer):
    """The bank batch or filing reference, optional."""
    reference = text(trim=True, max=200, required=False)


class ComputeIn(serializers.Serializer):
    overrideReason = text(min=5, max=500, required=False)


class ReviewIn(serializers.Serializer):
    notes = text(max=2000, required=False)


class SheetQueryIn(serializers.Serializer):
    format = serializers.ChoiceField(('json', 'csv', 'html'), default='json')


class PayslipsQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    fiscalYearStart = serializers.IntegerField(required=False)


# ---------------------------------------------------------------- compliance

class OpeningsQueryIn(serializers.Serializer):
    fiscalYearStart = fiscal_year(required=False)
    # Rigo's filters (PS-5): employee code or name, branch, unit (department); and the CSV download.
    search = text(max=100, required=False)
    branchId = serializers.UUIDField(required=False)
    unitId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), default='json')


class OpeningIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    fiscalYearStart = fiscal_year()
    gross = amount(default='0')
    # Left out (or null): worked out from the gross (PS-5): the gross, plus the employer's contributions when the gross
    # leaves them out and the payroll policy counts them as income.
    taxable = amount(required=False, allow_null=True)
    tdsPaid = amount(default='0')
    retirementEmployee = amount(default='0')
    retirementEmployer = amount(default='0')
    # Rigo's columns (PS-5): the deductions by fund (their sum is retirementEmployee when any is given), the remote area
    # deduction, the SST paid (tax paid with the TDS) and whether the gross includes the employer's contributions.
    ssfDeduction = amount(default='0')
    pfDeduction = amount(default='0')
    citDeduction = amount(default='0')
    otherRfDeduction = amount(default='0')
    remoteAreaDeduction = amount(default='0')
    sstPaid = amount(default='0')
    grossIncludesEmployer = serializers.BooleanField(default=False)
    festivalPaid = serializers.BooleanField(default=False)
    months = serializers.IntegerField(min_value=0, max_value=12, default=0)
    source = serializers.ChoiceField(OPENING_SOURCES, default=PayrollOpeningBalance.Source.PREVIOUS_EMPLOYER)
    note = text(trim=True, max=500, required=False, null=True)

    def validate(self, attrs):
        from decimal import localcontext

        from engines.payroll.numeric import ENGINE_CONTEXT, D
        with localcontext(ENGINE_CONTEXT):
            split = sum(D(attrs[k]) for k in ('ssfDeduction', 'pfDeduction', 'citDeduction', 'otherRfDeduction'))
            if split > 0:
                attrs['retirementEmployee'] = f'{split:.2f}'
            employer = D(0) if attrs['grossIncludesEmployer'] else D(attrs['retirementEmployer'])
            if attrs.get('taxable') is not None and not D(attrs['taxable']) <= D(attrs['gross']) + employer:
                raise serializers.ValidationError({'taxable': OPENING_REFINE})
        return attrs


class ApplyCitIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    monthlyCit = amount()
    fromBsMonth = bs_month(required=False)


class HoldsQueryIn(serializers.Serializer):
    status = serializers.ChoiceField(HOLD_FILTERS, default='open')


class HoldIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    reason = text(trim=True, min=3, max=500)


class ReleaseIn(serializers.Serializer):
    mode = serializers.ChoiceField(RELEASE_MODES)
    note = text(trim=True, max=500, required=False)


CERTIFICATE_FORMATS = ('detail', 'gross', 'gross_net')


class CertificateQueryIn(serializers.Serializer):
    fiscalYearStart = fiscal_year(required=False)
    kind = serializers.ChoiceField(('tax', 'salary'), default='tax')
    purpose = text(trim=True, max=120, required=False)
    # Rigo's salary certificate formats; without one the company's default (letter settings).
    format = serializers.ChoiceField(CERTIFICATE_FORMATS, required=False)


class LetterSettingsIn(serializers.Serializer):
    """Rigo's Letter Configuration: top margin (mm, room for letterhead) and footer text, plus the default format."""
    topMarginMm = serializers.IntegerField(min_value=0, max_value=100, default=0)
    footerText = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
    defaultFormat = serializers.ChoiceField(CERTIFICATE_FORMATS, default='detail')


def _format():
    return serializers.ChoiceField(('json', 'csv'), default='json')


BS_PERIOD = r'^\d{4}-(0[1-9]|1[0-2])$'
POPULATIONS = ('all', 'active', 'retired')


class PayrollReportQuery(serializers.Serializer):
    """The filters every payroll report takes (PR-11): a period (bsYear and bsMonth), a range of BS months (from, to as
    YYYY-MM) or a fiscal year; the placement saved with each payslip (branch, department with the units below it,
    worker category), the employee's level, bank and unit; the employee group (all, active, or retired: exit date on
    or before the end of the period); one employee. Every report takes the ones that make sense for it."""
    bsYear = fiscal_year(required=False)
    bsMonth = bs_month(required=False)
    # `from` is a Python keyword: declared in get_fields below.
    to = text(required=False, regex=BS_PERIOD, regex_message='to must be a BS month, YYYY-MM')
    fiscalYearStart = fiscal_year(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    workerCategoryId = serializers.UUIDField(required=False)
    jobLevel = text(trim=True, max=80, required=False)
    bank = text(trim=True, max=80, required=False)
    businessUnit = text(trim=True, max=80, required=False)
    population = serializers.ChoiceField(POPULATIONS, default='all')
    employeeId = serializers.UUIDField(required=False)
    format = _format()

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = text(required=False, regex=BS_PERIOD, regex_message='from must be a BS month, YYYY-MM')
        return fields

    def validate(self, attrs):
        if (attrs.get('bsYear') is None) != (attrs.get('bsMonth') is None):
            raise serializers.ValidationError({'bsMonth': 'give both bsYear and bsMonth'}, code='custom')
        if attrs.get('from') and attrs.get('to') and attrs['from'] > attrs['to']:
            raise serializers.ValidationError({'to': 'the range ends before it starts'}, code='custom')
        return attrs


def _codes(attrs: dict, key: str) -> list[str]:
    """A comma-separated list of pay head codes, upper-cased and without repeats (a 400 naming `key` otherwise)."""
    codes = [c.strip().upper() for c in (attrs.get(key) or '').split(',') if c.strip()]
    if len(codes) > 80 or any(not re.fullmatch(r'[A-Z0-9_]{1,40}', c) for c in codes):
        raise serializers.ValidationError({key: f'{key} must be pay head codes, separated by commas'}, code='custom')
    return list(dict.fromkeys(codes))


class _RangeQuery(PayrollReportQuery):
    """A range of pay months, Rigo's Starting period and Ending period (from and to, YYYY-MM)."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not attrs.get('from') or not attrs.get('to'):
            raise serializers.ValidationError({'from': 'give the starting and ending periods (from, to as YYYY-MM)'}, code='custom')
        fy, fm = (int(x) for x in attrs['from'].split('-'))
        ty, tm = (int(x) for x in attrs['to'].split('-'))
        if (ty - fy) * 12 + (tm - fm) >= 36:
            raise serializers.ValidationError({'to': 'a range covers at most 36 months'}, code='custom')
        return attrs


SUMMARIZE = ('branch', 'department', 'level', 'unit', 'title')


class PaySummaryQueryIn(PayrollReportQuery):
    """Rigo's Pay Summary: Pay period, Summarize by, Group by, Employee details, Compare with, Columns to show."""
    bsYear = fiscal_year()
    bsMonth = bs_month()
    summarize = serializers.ChoiceField(SUMMARIZE, default='branch')
    groupBy = serializers.ChoiceField(('none', 'department', 'level', 'unit', 'title'), default='none')
    employees = serializers.ChoiceField(('hide', 'show'), default='hide')
    compareYear = fiscal_year(required=False)
    compareMonth = bs_month(required=False)
    columns = serializers.ChoiceField(('everything', 'incomes', 'deductions', 'net', 'select'), default='everything')
    components = text(max=2000, required=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        attrs['components'] = _codes(attrs, 'components')
        if (attrs.get('compareYear') is None) != (attrs.get('compareMonth') is None):
            raise serializers.ValidationError({'compareMonth': 'give both compareYear and compareMonth'}, code='custom')
        if attrs['groupBy'] != 'none' and attrs['groupBy'] == attrs['summarize']:
            raise serializers.ValidationError({'groupBy': 'group by something other than what the rows summarize'}, code='custom')
        if attrs.get('compareYear') is not None and (attrs['groupBy'] != 'none' or attrs['employees'] == 'show'):
            raise serializers.ValidationError({'compareYear': 'compare with another month only when Group by is None and '
                                                              'employee details are hidden'}, code='custom')
        if attrs['columns'] == 'select' and not attrs.get('components'):
            raise serializers.ValidationError({'components': 'choose the pay heads to show'}, code='custom')
        return attrs


class ConsolidatedQueryIn(_RangeQuery):
    """Rigo's Consolidated Salary Sheet: a range, the Scope of heads, and a page of rows."""
    scope = serializers.ChoiceField(('everything', 'incomes', 'gross', 'deductions', 'retirement', 'taxes', 'net'), default='everything')
    page = serializers.IntegerField(min_value=1, max_value=10_000, default=1)
    pageSize = serializers.ChoiceField((10, 20, 30, 40, 50), default=20)


class TaxSummaryQueryIn(_RangeQuery):
    """Rigo's Annual Tax Summary: the TDS or SST tab, and Add on tax shown separately (default) or combined in months."""
    tax = serializers.ChoiceField(('tds', 'sst'), default='tds')
    addOn = serializers.ChoiceField(('separate', 'combined'), default='separate')


class RetirementStatementQueryIn(_RangeQuery):
    """Rigo's Retirement Fund Statement: one employee (required) and the funds to show (all when not given)."""
    employeeId = serializers.UUIDField()
    funds = text(max=200, required=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        attrs['funds'] = _codes(attrs, 'funds')
        if any(c not in ('SSF_EE', 'PF_EE', 'CIT') for c in attrs['funds']):
            raise serializers.ValidationError({'funds': 'funds are SSF_EE, PF_EE and CIT'}, code='custom')
        return attrs


SCOPE_NEEDS = {'employee': ('employeeId', 'choose the employee'), 'branch': ('branchId', 'choose the branch'),
               'department': ('orgUnitId', 'choose the department'), 'level': ('jobLevel', 'choose the level')}


def _scope_picked(attrs):
    need = SCOPE_NEEDS.get(attrs['scope'])
    if need and not attrs.get(need[0]):
        raise serializers.ValidationError({need[0]: need[1]}, code='custom')


class VarianceRangeQueryIn(_RangeQuery):
    """Rigo's Pay Variance: a range and a Scope (Employee, the default, Organization, Branch, Department or Level), the
    scope's own pick being the matching report filter."""
    scope = serializers.ChoiceField(('employee', 'organization', 'branch', 'department', 'level'), default='employee')

    def validate(self, attrs):
        attrs = super().validate(attrs)
        _scope_picked(attrs)
        return attrs


class PayTrendQueryIn(_RangeQuery):
    """Rigo's Pay Trend Analysis: a range, a Scope (Organization, Branch, Department or Level) and up to 3 components (a
    pay head code, GROSS, TOTAL_DEDUCTION or NET)."""
    scope = serializers.ChoiceField(('organization', 'branch', 'department', 'level'), default='organization')
    components = text(max=200)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        attrs['components'] = _codes(attrs, 'components')
        if not attrs['components']:
            raise serializers.ValidationError({'components': 'choose a component to analyse'}, code='custom')
        if len(attrs['components']) > 3:
            raise serializers.ValidationError({'components': 'choose up to 3 components'}, code='custom')
        _scope_picked(attrs)
        return attrs


class AdjustmentsQueryIn(PayrollReportQuery):
    """Rigo's Adjustment in Payroll: one run (runId) or a pay month (bsYear, bsMonth), an Adjustment head, and a page of
    rows (paged as at Rigo; the file has every row)."""
    runId = serializers.UUIDField(required=False)
    component = text(required=False, regex=CODE_RE, regex_message='component must be a pay head code')
    page = serializers.IntegerField(min_value=1, max_value=10_000, default=1)
    pageSize = serializers.ChoiceField((10, 20, 30, 40, 50), default=20)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not attrs.get('runId') and attrs.get('bsYear') is None:
            raise serializers.ValidationError({'bsYear': 'give a pay month (bsYear and bsMonth) or a run'}, code='custom')
        return attrs


class CustomFundQueryIn(_RangeQuery):
    """Rigo's Custom Retirement Fund: the fund (a head marked as a retirement fund) and a range of pay months. Without
    a code the report gives the funds to choose from."""
    code = text(required=False, regex=CODE_RE, regex_message='code must be a pay head code')

    def validate(self, attrs):
        if not attrs.get('code'):
            return PayrollReportQuery.validate(self, attrs)
        return super().validate(attrs)


class ExtraHoursQueryIn(PayrollReportQuery):
    """Rigo's Extra Work Hours: a date range (from, to as YYYY-MM-DD), in AD or, with calendar=bs, in BS, and the
    shared filters."""
    calendar = serializers.ChoiceField(('ad', 'bs'), default='ad')

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = text(regex=r'^\d{4}-\d{2}-\d{2}$', regex_message='from must be a date, YYYY-MM-DD')
        fields['to'] = text(regex=r'^\d{4}-\d{2}-\d{2}$', regex_message='to must be a date, YYYY-MM-DD')
        return fields


class AbstractQueryIn(PayrollReportQuery):
    """Rigo's Salary Abstract for a pay month."""
    bsYear = fiscal_year()
    bsMonth = bs_month()


class AnnualQueryIn(PayrollReportQuery):
    """Annual Tax Calculation: Rigo's View (standard or additional) and State (Active or Retired; default Active)."""
    view = serializers.ChoiceField(('standard', 'additional'), default='standard')
    state = serializers.ChoiceField(('active', 'retired', 'all'), default='active')


class MonthQueryIn(PayrollReportQuery):
    bsYear = fiscal_year()
    bsMonth = bs_month()
    # One run of the month only (the run wizard's links); every locked run of the month without it.
    runId = serializers.UUIDField(required=False)


class SalarySheetQueryIn(MonthQueryIn):
    """Rigo's Monthly Salary Sheet for a month: on screen, the file (csv) or the print view (html)."""
    format = serializers.ChoiceField(('json', 'csv', 'html'), default='json')


class TaxDepositQueryIn(MonthQueryIn):
    """Tax Deposit Report: Rigo's two sheets, TDS (type 20) and SST (type 33)."""
    sheet = serializers.ChoiceField(('tds', 'sst'), default='tds')


class FundDepositQueryIn(MonthQueryIn):
    """Retirement Fund Deposit: Rigo's tabs Social Security Fund, Provident Fund, Citizen Investment Trust, Other Fund."""
    fund = serializers.ChoiceField(('ssf', 'pf', 'cit', 'other'), default='ssf')


class TransferQueryIn(PayrollReportQuery):
    """Salary Transfer Sheet: Rigo's Bank Pay (one bank at a time) and Cash Pay; Empora lists held pay apart."""
    mode = serializers.ChoiceField(('bank', 'cash', 'held'), default='bank')


class BankHistoryQueryIn(serializers.Serializer):
    """Bank transfer history: Rigo's Category (Monthly salary, Expense claim), the status, and the dates made (from, to)."""
    category = serializers.ChoiceField(('salary', 'expense'), required=False)
    status = serializers.ChoiceField(('processing', 'success', 'failed', 'partial'), required=False)
    to = IsoDateField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)
        return fields


class BankStatusIn(serializers.Serializer):
    """The bank's answer to a transfer batch; a failed or partial transfer says what happened."""
    status = serializers.ChoiceField(('processing', 'success', 'failed', 'partial'))
    note = text(trim=True, max=500, required=False, null=True)

    def validate(self, attrs):
        if attrs['status'] in ('failed', 'partial') and not (attrs.get('note') or '').strip():
            raise serializers.ValidationError({'note': 'say what the bank reported'}, code='custom')
        return attrs


class BankFileIn(serializers.Serializer):
    bank = text(trim=True, min=1, max=80)


class VarianceQueryIn(PayrollReportQuery):
    runId = serializers.UUIDField()


class LiabilityQueryIn(PayrollReportQuery):
    asOf = IsoDateField(required=False)


class NoShiftQueryIn(serializers.Serializer):
    bsYear = fiscal_year(required=False)
    bsMonth = bs_month(required=False)
    format = _format()


# ---------------------------------------------------------------- tax savings

class SavingsQueryIn(serializers.Serializer):
    fiscalYearStart = fiscal_year(required=False)
    employeeId = serializers.UUIDField(required=False)


class SavingsIn(DeclarationAmountsIn):
    fiscalYearStart = fiscal_year()
    note = text(trim=True, max=1000, required=False)
    proofFileIds = uuid_list(max_length=10, default=list)


class EstimateIn(serializers.Serializer):
    fiscalYearStart = fiscal_year(required=False)
    employeeId = serializers.UUIDField(required=False)
    proposed = DeclarationAmountsIn(required=False)
