"""Company settings and their request contracts (port of apps/api/src/modules/settings/schemas.ts): one DRF serializer
per setting key, with the TS defaults, bounds and messages. Validating `{}` gives a setting's defaults."""
from __future__ import annotations

import hashlib
import json

from rest_framework import serializers

from empora.core.validation import HhmmField

from .fields import JsonBool, JsonNumber, JsonString

# Statutory maxima (Labour Act 2074 Sec 30(1)) can be lowered by policy, never raised.
OT_CAP_DAY_MIN = 240
OT_CAP_WEEK_MIN = 1440

_LATE_PENALTY_DEFAULT = {'enabled': False, 'lateCount': 3, 'deductionDays': 0.5}


def _int(**kw) -> JsonNumber:
    return JsonNumber(integer=True, **kw)


class LatePenaltyIn(serializers.Serializer):
    enabled = JsonBool(default=False)
    lateCount = _int(min_value=1, default=3)
    deductionDays = JsonNumber(min_value=0, max_value=1, default=0.5)


class AttendancePolicyIn(serializers.Serializer):
    version = JsonString(required=False)
    otMinThresholdMin = _int(min_value=0, max_value=240, default=30)
    otRoundingMin = _int(min_value=0, max_value=60, default=15)
    requirePreapproval = JsonBool(default=True)
    otCapDayMin = _int(min_value=0, clamp_max=OT_CAP_DAY_MIN, default=OT_CAP_DAY_MIN)
    otCapWeekMin = _int(min_value=0, clamp_max=OT_CAP_WEEK_MIN, default=OT_CAP_WEEK_MIN)
    # How many days back an employee may ask for overtime (ot/services.py past_window_days); attendance admins are not
    # limited. Without this field validate() dropped the key, so the window could never move from 7 days (B12).
    otPastDatedDays = _int(min_value=0, max_value=90, default=7)
    # Rigo's "Allowance and overtime can be requested for the last N days" for allowance requests (PS-23;
    # workforce/allowance_requests.py): how many days back an employee may ask for an allowance. None (the default, as
    # before the setting existed) sets no limit; payroll staff are not limited. HKU's Rigo value is 7.
    allowancePastDatedDays = _int(min_value=0, max_value=90, required=False, allow_null=True, default=None)
    # Rigo's Allowance & Overtime › Automatic Overtime (PS-18; ot/auto_rules.py): off until the company turns it on.
    automaticOvertime = JsonBool(default=False)
    holidayWork = serializers.ChoiceField(('substitute_leave', 'pay', 'employee_choice'), default='substitute_leave')
    nightWindowEnabled = JsonBool(default=False)
    nightPremiumRate = JsonNumber(min_value=0, max_value=1, default=0)
    autoClockOutAfterMin = _int(min_value=0, max_value=720, default=0)
    regularisationBackdateDays = _int(min_value=0, max_value=90, default=30)
    regularisationMonthlyCap = _int(min_value=0, max_value=31, default=5)
    wfhPhotoRequired = JsonBool(default=True)
    wfhPhotoRetentionDays = _int(min_value=7, max_value=365, default=90)
    latePenalty = LatePenaltyIn(default=lambda: dict(_LATE_PENALTY_DEFAULT))
    # Check-in channels for the company (AD-6; Rigo's Company Setup > Time & Attendance > Check-In): a punch from the app
    # on a phone ('mobile') and from a web browser ('web'). A branch or a person can set its own (attendance_tools/rules.py).
    webClockIn = JsonBool(default=True)
    mobileClockIn = JsonBool(default=True)


class LeavePolicyIn(serializers.Serializer):
    leaveYear = serializers.ChoiceField(('fiscal', 'anniversary'), default='fiscal')
    sandwichRule = JsonBool(default=False)
    probationRestriction = JsonBool(default=True)
    maxContinuousDays = _int(min_value=1, max_value=365, default=30)
    # Hourly leave (RigoHR's Hourly Leave settings, LV-5): an hour is 1/hoursPerDay of a leave day; 0 = no limit.
    hourlyEnabled = JsonBool(default=True)
    hoursPerDay = JsonNumber(min_value=1, max_value=24, default=8)
    hourlyMaxHours = JsonNumber(min_value=0, max_value=24, default=2)
    hourlyMinMinutes = _int(min_value=0, max_value=480, default=30)
    hourlyStepMinutes = _int(min_value=0, max_value=120, default=0)
    hourlyShiftWorkers = JsonBool(default=False)
    # The BS month ('YYYY-MM') Empora runs leave from (AD-3): accrual skips earlier months, which the opening balances
    # imported from Rigo hold (leave/openings.py). Not set: accrual runs every month.
    accrualStartsBsMonth = serializers.RegexField(r'^\d{4}-(0[1-9]|1[0-2])$', required=False, allow_null=True)


class PayrollPolicyIn(serializers.Serializer):
    prorationBasis = serializers.ChoiceField(('bs_calendar_days', 'fixed_30', '26_day'), default='bs_calendar_days')
    # Hours in a month for the overtime rate (basic ÷ divisor). 208 (26 × 8) by default; Rigo's 'Hours in a Month - for
    # OT Calculation' is 504 at HKU, so up to 504 can be saved.
    hourlyDivisor = _int(min_value=150, max_value=504, default=208)
    payDay = _int(min_value=1, max_value=32, default=25)
    # Rigo's 'Round off salary calculation to whole numbers': on ('half_up_rupee', the net and statutory lines to the
    # rupee) or off ('paisa', exact; HKU's setting).
    rounding = serializers.ChoiceField(('half_up_rupee', 'paisa'), default='half_up_rupee')
    # Four-eyes (SEC-A-04): on unless an administrator switches it off with a reason (core/safeguards.py).
    separateApprover = JsonBool(default=True)
    # Leave encashment: days × basic ÷ the month's days ('bs_days') or ÷ 30 ('fixed_30', RigoHR's "Fixed 30 days"; PR-6).
    encashmentDivisor = serializers.ChoiceField(('bs_days', 'fixed_30'), default='bs_days')
    publishOnLock = JsonBool(default=False)
    # Working days with no shift, roster or shift assignment (SEC-C-05): 'undecided' stops payroll pre-flight while
    # there are any; 'paid' pays them as worked (the behaviour before the choice existed); 'unpaid' deducts them.
    unscheduledDays = serializers.ChoiceField(('undecided', 'paid', 'unpaid'), default='undecided')
    # Daily and hourly wages (docs/industrial-baseline.md §6): the days a daily wage pays, and the hours of a wage day.
    # Defaults for the company to confirm.
    dailyWageDays = serializers.ChoiceField(('paid_days', 'worked_days'), default='paid_days')
    dailyWageHours = _int(min_value=1, max_value=24, default=8)
    # The employer's SSF share on payslips and the salary sheet (payroll/ssf_presentation.py, PS-12): inside gross with
    # a 31% SSF deduction, as Rigo shows it, or outside gross as an employer contribution. Only the presentation changes.
    ssfPresentation = serializers.ChoiceField(('in_gross', 'employer_outside'), default='employer_outside')
    # Stopped pay (PP-5): whether the days a stop held back are paid when pay resumes (Rigo: not paid back).
    stoppedPay = serializers.ChoiceField(('not_paid', 'paid_on_resume'), default='not_paid')
    # The salary sheet's footer (Rigo's Config Report): text lines printed under the sheet, side by side ('row') or one
    # under the other ('column'). Blank lines are dropped.
    sheetFooter = serializers.ListField(child=serializers.CharField(max_length=80, allow_blank=True, trim_whitespace=True),
                                        max_length=8, default=lambda: ['Prepared by', 'Checked by', 'Approved by'])
    sheetFooterLayout = serializers.ChoiceField(('row', 'column'), default='row')

    def validate_sheetFooter(self, value):
        return [x for x in value if x]
    # Each pay run step (pre-flight, inputs, calculate and review) is signed off before Mark reviewed (PP-22).
    stepSignOff = JsonBool(default=False)
    # Income tax on an add-on run (bonus, arrears, off-cycle, supplementary; PS-1): the tax its pay causes is recovered
    # now and over the remaining months ('distribute', Rigo's "Distribute now and remaining months") or all now.
    addOnTaxRecovery = serializers.ChoiceField(('distribute', 'full'), default='distribute')
    # Request types HR posts to a payroll month before they are paid (PP-17, Rigo's Post to Pay). Empty (the default):
    # approved requests are paid by the next run.
    postRequests = serializers.ListField(child=serializers.ChoiceField(('allowance_request',)), max_length=5, default=list)
    # Rigo's Pay Calculation Options (HKU: both on). "Female rebate for all female employees": the 10% rebate for every
    # resident woman with remuneration only, couple filers too; off (the default, as before), a couple filer gets none.
    femaleRebateAll = JsonBool(default=False)
    # "Allow negative net salary": deductions, tax and loan instalments are taken in full even when they come to more
    # than the pay; off (the default, as before), each is cut to the pay left so net never goes below zero.
    allowNegativeNet = JsonBool(default=False)


class PayslipPolicyIn(serializers.Serializer):
    # Only the numerals are used (payslip_html). The 'language' and 'passwordProtect' settings were stored but never
    # read: the payslip is English with the Nepali names, and its PDF is not password protected. A Nepali payslip is a
    # later module, so both were removed rather than shown as working (audit 05 §6.1 #7; docs/payroll-corrections.md §7).
    numerals = serializers.ChoiceField(('latin', 'devanagari'), default='latin')


# Rigo's Reminders › Automation › Late check-ins (AT-14; attendance_tools/late_reminder.py): Send at, Send on weekly
# off days, Send on public holidays, Also send by email. Off until the company turns it on.
_LATE_REMINDER_DEFAULT = {'enabled': False, 'at': '10:30', 'onWeeklyOff': False, 'onHolidays': False, 'email': True}


class LateReminderIn(serializers.Serializer):
    enabled = JsonBool(default=False)
    at = HhmmField(default='10:30')
    onWeeklyOff = JsonBool(default=False)
    onHolidays = JsonBool(default=False)
    email = JsonBool(default=True)


class NotificationsPolicyIn(serializers.Serializer):
    quietHoursStart = HhmmField(default='21:00')
    quietHoursEnd = HhmmField(default='07:00')
    slaHours = _int(min_value=1, max_value=168, default=24)
    escalationHours = _int(min_value=1, max_value=336, default=48)
    digestTime = HhmmField(default='10:45')
    lateReminder = LateReminderIn(default=lambda: dict(_LATE_REMINDER_DEFAULT))


class WorkingTimePolicyIn(serializers.Serializer):
    """Company policy for the roster's working-time warnings (workforce/working_time.py). None of these is a statutory
    figure: the statutory limits come from the rule version labour.working_time."""
    # ILO guidance recommends at least 11 hours between shifts; Nepal's Labour Act sets no minimum (audit 08 Part 2).
    minRestHours = JsonNumber(min_value=0, max_value=24, default=11)
    # The most working days in a row before a warning; 6 keeps a day off in every 7 (Labour Act Sec 40 weekly leave).
    maxConsecutiveDays = _int(min_value=1, max_value=13, default=6)
    # Labour Act Sec 33: transport for women whose work begins after sunset or before sunrise. Each site sets its own
    # times; the defaults are placeholders on the safe side for the winter months and need confirming per site.
    nightTransportCheck = JsonBool(default=True)
    sunsetFrom = HhmmField(default='17:00')
    sunriseUntil = HhmmField(default='07:00')


def _nullish(max_length: int, **kw) -> JsonString:
    return JsonString(max_length=max_length, required=False, allow_null=True, **kw)


class CompanyProfileIn(serializers.Serializer):
    nameEn = JsonString(min_length=1, max_length=120, allow_blank=False)
    nameNe = _nullish(120)
    address = _nullish(300)
    pan = JsonString(pattern=r'^\d{9}$', required=False, allow_null=True)
    ssfEmployerId = _nullish(20)
    logoDataUrl = _nullish(200_000, pattern=r'^data:image/(png|jpeg|svg\+xml);base64,')
    # The circle the company switcher shows, cropped from the logo when it was added (Group > Companies). Declared here
    # so that saving this setting from the Settings page keeps it.
    logoCircleDataUrl = _nullish(200_000, pattern=r'^data:image/(png|jpeg);base64,')
    # Rigo's Name & Address (AD-26). The registration number, the structured address, phone, e-mail, website and tax
    # office appear on payslips and statutory reports; the short name is for headers and lists.
    shortName = _nullish(40)
    registrationNo = _nullish(40)
    province = _nullish(80)
    district = _nullish(80)
    city = _nullish(120)
    addressLine2 = _nullish(200)
    phone = _nullish(30)
    email = _nullish(120)
    website = _nullish(200)
    taxOffice = _nullish(120)
    # Employee-code numbering: a new employee is offered empCodePrefix + the next number, padded with zeros to
    # empCodePad digits. The next number moves on when someone is added with a code of that form.
    empCodePrefix = _nullish(12)
    empCodeNext = _int(min_value=1, max_value=99_999_999, required=False, allow_null=True)
    empCodePad = _int(min_value=0, max_value=8, required=False, allow_null=True)


_UUID_RE = r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
DIRECTORY_FIELDS = ('photo', 'name', 'department', 'branch', 'title', 'phone', 'email', 'functionalTitle')


class DirectoryPolicyIn(serializers.Serializer):
    """Rigo's Company Setup > Team Directory (AD-12): the fields the directory shows, whose colleagues a person sees, the
    people and job levels who see everyone, and people left out. The default is today's behaviour: everything shown,
    everyone visible."""
    enabled = JsonBool(default=True)
    fields = serializers.ListField(child=serializers.ChoiceField(DIRECTORY_FIELDS), max_length=len(DIRECTORY_FIELDS),
                                   default=lambda: list(DIRECTORY_FIELDS))
    visibility = serializers.ChoiceField(('company', 'branch', 'department'), default='company')
    seeAllLevelIds = serializers.ListField(child=serializers.RegexField(_UUID_RE), max_length=50, default=list)
    seeAllEmployeeIds = serializers.ListField(child=serializers.RegexField(_UUID_RE), max_length=200, default=list)
    hiddenEmployeeIds = serializers.ListField(child=serializers.RegexField(_UUID_RE), max_length=500, default=list)


ORG_CHART_AUDIENCES = ('everyone', 'managers_hr', 'hr')


class OrgChartPolicyIn(serializers.Serializer):
    """Who may open the whole org chart (People > Org chart). Everyone else sees only their own reporting line: their
    manager, themself and the people who report to them. The directory's rules (people.directory) apply on top."""
    audience = serializers.ChoiceField(ORG_CHART_AUDIENCES, default='everyone')


class SecurityPolicyIn(serializers.Serializer):
    # Roles that must use two-step sign-in; they are sent to set it up at their next sign-in.
    require2faRoles = serializers.ListField(child=serializers.ChoiceField(('admin', 'hr', 'manager', 'employee')),
                                            max_length=4, default=list)

    def validate_require2faRoles(self, value):
        return list(dict.fromkeys(value))


SETTING_SCHEMAS: dict[str, type[serializers.Serializer]] = {
    'attendance.policy': AttendancePolicyIn,
    'leave.policy': LeavePolicyIn,
    'payroll.policy': PayrollPolicyIn,
    'payslip.policy': PayslipPolicyIn,
    'notifications.policy': NotificationsPolicyIn,
    'company.profile': CompanyProfileIn,
    'people.directory': DirectoryPolicyIn,
    'people.orgChart': OrgChartPolicyIn,
    'security.policy': SecurityPolicyIn,
    'workforce.working_time': WorkingTimePolicyIn,
}

SETTING_KEYS: tuple[str, ...] = tuple(SETTING_SCHEMAS)

SETTING_DESCRIPTIONS = {
    'attendance.policy': 'Overtime threshold/rounding/approval, how far back overtime and allowances can be requested, holiday work, night premium, auto clock-out, regularisation limits. Statutory OT caps (4 h/day, 24 h/week) cannot be raised.',
    'leave.policy': 'Leave year, sandwich rule, probation restriction, maximum continuous days, hourly leave (hours in a leave day, longest and shortest hourly leave, minute steps, rostered shifts).',
    'payroll.policy': 'Proration basis, hourly divisor, pay day, rounding, whether a different HR user must approve, encashment divisor, whether payslips are published on lock, how days with no shift are paid, whether the employer SSF share is shown inside gross, whether stopped days are paid back on resume, the salary sheet footer lines, how add-on runs recover their income tax, the female rebate for all female employees, whether net salary may be negative.',
    'payslip.policy': 'Payslip numerals (Latin or Devanagari).',
    'notifications.policy': 'Quiet hours, SLA and escalation timing, digest time, late check-in reminder.',
    'people.directory': 'Team directory: which fields show, whose colleagues a person sees (branch, department or everyone), the job levels and people who see everyone, and people left out of it.',
    'people.orgChart': 'Org chart: who may open the whole chart (everyone, managers and HR, or HR and administrators only). Everyone else sees their own reporting line.',
    'company.profile': 'Company name, address, PAN, SSF employer ID and logo shown on payslips and the app header.',
    'security.policy': 'Roles that must use two-step sign-in (an authenticator app code after the password).',
    'workforce.working_time': 'Roster working-time warnings: minimum rest between shifts, most days in a row, and the evening and morning times for the Sec 33 night-transport check. Warnings only.',
}


def _js_number(v):
    """A number as JSON.stringify writes it (1.0 -> 1)."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _js_stringify_top_sorted(value: dict) -> str:
    """JSON.stringify(rest, Object.keys(rest).sort()), byte for byte: the policy version must match what the TS stack
    computes for the same settings (attendance_day.inputs_hash includes it, and both stacks share the database). The
    replacer array is an allow-list applied at every depth, so nested objects keep only keys that are also top-level
    keys, written in the sorted order."""
    allow = sorted(value)

    def enc(v):
        if isinstance(v, dict):
            return '{' + ','.join(f'{json.dumps(k, ensure_ascii=False)}:{enc(v[k])}' for k in allow if k in v) + '}'
        if isinstance(v, list):
            return '[' + ','.join(enc(x) for x in v) + ']'
        if isinstance(v, bool) or v is None:
            return json.dumps(v)
        if isinstance(v, (int, float)):
            return json.dumps(_js_number(v))
        return json.dumps(v, ensure_ascii=False)
    return enc(value)


def policy_version(value: dict) -> str:
    """Deterministic version tag so a recompute notices a policy edit (inputs_hash includes the policy version)."""
    # otPastDatedDays only limits how far back a request may be filed and never changes a day's result, so it stays out:
    # adding it (B12) must not change the version of a stored policy and recompute every unlocked day.
    # webClockIn and mobileClockIn (AD-6) only decide whether a punch is accepted, never what a day comes to.
    # automaticOvertime reaches a day only through the rule it applies (DayContext.ot_after_min, in the hash when set).
    # allowancePastDatedDays, like otPastDatedDays, only limits how far back a request may be filed; the check-in
    # channels only decide which punches are accepted. None of them changes a computed day.
    rest = {k: v for k, v in value.items() if k not in ('version', 'otPastDatedDays', 'allowancePastDatedDays', 'automaticOvertime',
                                                        'webClockIn', 'mobileClockIn')}
    return 'v-' + hashlib.sha256(_js_stringify_top_sorted(rest).encode('utf-8')).hexdigest()[:12]
