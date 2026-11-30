"""
The attendance tools' request contract (the zod schemas of apps/api/src/modules/attendance-tools: policy.ts and
routes.ts) as DRF serializers. Field names are the TS body keys; `empora.core.validation.validate` reports problems
in the TS issue shape. `nudge_body` is the TS z.union of the two reminder kinds.
"""
from __future__ import annotations

from datetime import date

from rest_framework import serializers

from empora.core.errors import ValidationError
from empora.core.validation import IsoDateField, plain, validate


class NumberField(serializers.FloatField):
    """A JSON number kept as the client sent it: whole numbers stay integers (1, not 1.0), as in the TS policy."""

    def to_internal_value(self, data):
        v = super().to_internal_value(data)
        return int(v) if float(v).is_integer() else v


def _quarter_days(v):
    if abs(v * 4 - round(v * 4)) >= 1e-9:
        raise serializers.ValidationError('Invalid number: must be a multiple of 0.25')
    return v


def _days_field(default) -> NumberField:
    return NumberField(min_value=0, max_value=31, default=default, validators=[_quarter_days])


class MinuteSlabIn(serializers.Serializer):
    """Progressive: late (or early) above `overMin` minutes in the month, after the monthly grace, costs `days`."""
    overMin = serializers.IntegerField(min_value=0, max_value=10_000)
    days = _days_field(0.5)


class CountSlabIn(serializers.Serializer):
    """Direct Cut-Off: `count` irregular days in the month deduct `days`."""
    count = serializers.IntegerField(min_value=1, max_value=31)
    days = _days_field(0.5)


def _slabs(child, default):
    return serializers.ListField(child=child, max_length=20, default=lambda: [dict(x) for x in default])


class ProgressiveSideIn(serializers.Serializer):
    enabled = serializers.BooleanField(default=True)
    dailyGraceMin = serializers.IntegerField(min_value=0, max_value=240, default=15)
    monthlyGraceMin = serializers.IntegerField(min_value=0, max_value=3000, default=45)
    # Rigo "Exclude Month grace time from penalty": the monthly grace only forgives a month that stays within it.
    excludeMonthlyGrace = serializers.BooleanField(default=False)
    slabs = _slabs(MinuteSlabIn(), [{'overMin': 45, 'days': 0.5}])


def _side(enabled: bool):
    return lambda: plain(validate(ProgressiveSideIn, {'enabled': enabled}))


class ProgressiveIn(serializers.Serializer):
    """Rigo's Progressive Penalty Policy, with the values Rigo shows for it (check-in 15 min a day, 45 a month, late
    above 45 min = 0.5 day; check-out off)."""
    countFrom = serializers.ChoiceField(('afterGrace', 'shiftStart'), default='afterGrace')
    checkIn = ProgressiveSideIn(default=_side(True))
    checkOut = ProgressiveSideIn(default=_side(False))


class CutoffCheckInIn(serializers.Serializer):
    graceMin = serializers.IntegerField(min_value=0, max_value=240, default=15)
    cutoffEnabled = serializers.BooleanField(default=True)
    cutoffMin = serializers.IntegerField(min_value=1, max_value=720, default=120)


class CutoffCheckOutIn(serializers.Serializer):
    enabled = serializers.BooleanField(default=True)
    graceMin = serializers.IntegerField(min_value=0, max_value=240, default=15)
    # Early check-outs count toward the repeated-irregularity slabs, with late check-ins.
    regular = serializers.BooleanField(default=True)
    # Deduct leave when check-out is before the forced penalty start time.
    cutoffEnabled = serializers.BooleanField(default=True)
    cutoffMin = serializers.IntegerField(min_value=1, max_value=720, default=120)


HKU_CUTOFF_SLABS = [{'count': n, 'days': 0.5} for n in range(4, 11)]


class CutoffIn(serializers.Serializer):
    """Rigo's Direct Cut-Off Penalty Policy with HKU's values in effect: grace 15 min for check-in and check-out, forced
    penalty start 120 min after check-in time and before check-out time, 0.5 day after the cut-off, 4 to 10 irregular
    days = 0.5 day, the highest penalty when two fall on one day, and nothing for a missing check-out."""
    checkIn = CutoffCheckInIn(default=lambda: plain(validate(CutoffCheckInIn, {})))
    checkOut = CutoffCheckOutIn(default=lambda: plain(validate(CutoffCheckOutIn, {})))
    cutoffDays = _days_field(0.5)
    incompleteDays = _days_field(0)
    slabs = _slabs(CountSlabIn(), HKU_CUTOFF_SLABS)
    sameDay = serializers.ChoiceField(('highest', 'both'), default='highest')


COUNT_KEYS = ('lateCount', 'minLateMinutes', 'penaltyDays')


class LatePenaltyIn(serializers.Serializer):
    enabled = serializers.BooleanField(default=False)
    # Rigo's two policies, 'progressive' and 'cutoff' (Direct Cut-Off, what Rigo runs for HKU), or Empora's earlier
    # 'count' rule (every N late days cost X days). A rule saved before the choice existed keeps 'count' when it is
    # switched on; one that is off (as every company is seeded) takes Rigo's Direct Cut-Off.
    style = serializers.ChoiceField(('cutoff', 'progressive', 'count'), default='cutoff')
    progressive = ProgressiveIn(default=lambda: plain(validate(ProgressiveIn, {})))
    cutoff = CutoffIn(default=lambda: plain(validate(CutoffIn, {})))
    lateCount = serializers.IntegerField(min_value=1, max_value=31, default=3)
    minLateMinutes = serializers.IntegerField(min_value=1, max_value=240, default=1)
    penaltyDays = NumberField(min_value=0.25, max_value=5, default=0.5)
    leaveTypeIds = serializers.ListField(child=serializers.UUIDField(), max_length=5, default=list)
    # People the penalty never applies to (for example drivers or field staff whose hours are set by their work): their
    # late days are still shown, with no penalty.
    exemptEmployeeIds = serializers.ListField(child=serializers.UUIDField(), max_length=2000, default=list)

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'style' not in data:
            counting = data.get('enabled') is True and any(k in data for k in COUNT_KEYS)
            data = {**data, 'style': 'count' if counting else 'cutoff'}
        return super().to_internal_value(data)

    def validate_exemptEmployeeIds(self, v):
        return list(dict.fromkeys(str(x) for x in v))

    def validate_penaltyDays(self, v):
        return _quarter_days(v)


def default_late_penalty() -> dict:
    return validate(LatePenaltyIn, {})


class SecondApprovalIn(serializers.Serializer):
    """How much attendance one person may enter by hand (manual punches and uploads) in a day before a different HR
    user must approve the rest (SEC-C-03). A change waits when, with what that person applied alone earlier that day, it
    comes to more than `rows` rows, more than `employees` people or more than `days` attendance dates."""
    enabled = serializers.BooleanField(default=True)
    rows = serializers.IntegerField(min_value=1, max_value=2000, default=20)
    employees = serializers.IntegerField(min_value=1, max_value=2000, default=10)
    days = serializers.IntegerField(min_value=1, max_value=366, default=5)


def default_second_approval() -> dict:
    return validate(SecondApprovalIn, {})


class ExtrasPolicyIn(serializers.Serializer):
    blockLateClockIn = serializers.BooleanField(default=False)
    blockAfterMin = serializers.IntegerField(min_value=0, max_value=240, default=0)
    whosOutScope = serializers.ChoiceField(('team', 'department', 'company'), default='team')
    latePenalty = LatePenaltyIn(default=default_late_penalty)
    secondApproval = SecondApprovalIn(default=default_second_approval)


def _year(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=2000, max_value=2100, **kw)


def _month(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, max_value=12, **kw)


class MonthIn(serializers.Serializer):
    bsYear = _year()
    bsMonth = _month()


class MonthPartialIn(serializers.Serializer):
    bsYear = _year(required=False)
    bsMonth = _month(required=False)


class ApplyPenaltiesIn(MonthIn):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), max_length=2000, required=False)


class ReverseIn(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=300)


EMPLOYMENT_TYPES = ('regular', 'work_based', 'time_based', 'casual', 'part_time')


def issue_filter_fields() -> dict:
    """The issue filters (RigoHR's): one employee, branch, department, level, employment status, worker category."""
    return {'employeeId': serializers.UUIDField(required=False), 'branchId': serializers.UUIDField(required=False),
            'orgUnitId': serializers.UUIDField(required=False), 'level': serializers.CharField(required=False, max_length=60),
            'employmentType': serializers.ChoiceField(EMPLOYMENT_TYPES, required=False),
            'workerCategoryId': serializers.UUIDField(required=False)}


def _period(attrs):
    if attrs['from'] > attrs['to']:
        raise serializers.ValidationError('from must be on or before to')
    if (date.fromisoformat(attrs['to']) - date.fromisoformat(attrs['from'])).days > 92:
        raise serializers.ValidationError('pick at most 92 days')
    return attrs


class IssueRangeIn(serializers.Serializer):
    """?from=&to= of at most 92 days, and the filters."""

    def get_fields(self):
        return {'from': IsoDateField(), 'to': IsoDateField(), **issue_filter_fields()}

    def validate(self, attrs):
        return _period(attrs)


class IssueMonthIn(MonthIn):
    """?bsYear=&bsMonth= and the filters of IssueRangeIn (the pay run's attendance check)."""

    def get_fields(self):
        return {**super().get_fields(), **issue_filter_fields()}


class NudgeAllIn(IssueRangeIn):
    """Remind all (PS-14): everyone with days to fix (absent) or the approvers of waiting leave or time requests."""

    def get_fields(self):
        return {**super().get_fields(), 'kind': serializers.ChoiceField(('absent', 'leave', 'time'))}


class EmployeeNudgeIn(serializers.Serializer):
    target = serializers.ChoiceField(('employee',))
    employeeId = serializers.UUIDField()

    def get_fields(self):
        return {**super().get_fields(), 'from': IsoDateField(), 'to': IsoDateField()}


class ApproverNudgeIn(serializers.Serializer):
    target = serializers.ChoiceField(('approver',))
    instanceId = serializers.UUIDField()


class _BulkNudgeIn(serializers.Serializer):
    """Notify All: the chosen ones (ids) or everyone the period and the filters list (all)."""
    all = serializers.BooleanField(required=False, default=False)

    def get_fields(self):
        return {**super().get_fields(), 'from': IsoDateField(), 'to': IsoDateField(), **issue_filter_fields()}

    def validate(self, attrs):
        if bool(attrs.get(self.ids)) == bool(attrs.get('all')):
            raise serializers.ValidationError(f'send either {self.ids} or all')
        return _period(attrs)


class EmployeesNudgeIn(_BulkNudgeIn):
    ids = 'employeeIds'
    target = serializers.ChoiceField(('employees',))
    employeeIds = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=5000)


class ApproversNudgeIn(_BulkNudgeIn):
    ids = 'instanceIds'
    target = serializers.ChoiceField(('approvers',))
    instanceIds = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=5000)
    type = serializers.ChoiceField(('leave', 'time'), required=False)


def nudge_body(body) -> dict:
    """A reminder to an employee (fix the days) or to the approvers of a waiting request, or Notify All of either."""
    for variant in (EmployeeNudgeIn, ApproverNudgeIn, EmployeesNudgeIn, ApproversNudgeIn):
        try:
            return validate(variant, body)
        except ValidationError:
            continue
    raise ValidationError([{'path': '', 'message': 'Invalid input'}])


class AttendanceUploadIn(serializers.Serializer):
    csv = serializers.CharField(min_length=1, max_length=1_000_000, trim_whitespace=False)
    filename = serializers.CharField(max_length=200, required=False, allow_blank=True, trim_whitespace=False)


class ImportIn(AttendanceUploadIn):
    reason = serializers.CharField(min_length=5, max_length=300)


class WhosOutIn(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=14, default=7)
