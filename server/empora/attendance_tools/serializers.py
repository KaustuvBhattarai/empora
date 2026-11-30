"""
The attendance tools' request contract (the zod schemas of apps/api/src/modules/attendance-tools: policy.ts and
routes.ts) as DRF serializers. Field names are the TS body keys; `empora.core.validation.validate` reports problems
in the TS issue shape. `nudge_body` is the TS z.union of the two reminder kinds.
"""
from __future__ import annotations

from datetime import date

from rest_framework import serializers

from empora.core.errors import ValidationError
from empora.core.validation import IsoDateField, validate


class NumberField(serializers.FloatField):
    """A JSON number kept as the client sent it: whole numbers stay integers (1, not 1.0), as in the TS policy."""

    def to_internal_value(self, data):
        v = super().to_internal_value(data)
        return int(v) if float(v).is_integer() else v


class LatePenaltyIn(serializers.Serializer):
    enabled = serializers.BooleanField(default=False)
    lateCount = serializers.IntegerField(min_value=1, max_value=31, default=3)
    minLateMinutes = serializers.IntegerField(min_value=1, max_value=240, default=1)
    penaltyDays = NumberField(min_value=0.25, max_value=5, default=0.5)
    leaveTypeIds = serializers.ListField(child=serializers.UUIDField(), max_length=5, default=list)
    # People the penalty never applies to (for example drivers or field staff whose hours are set by their work): their
    # late days are still shown, with no penalty.
    exemptEmployeeIds = serializers.ListField(child=serializers.UUIDField(), max_length=2000, default=list)

    def validate_exemptEmployeeIds(self, v):
        return list(dict.fromkeys(str(x) for x in v))

    def validate_penaltyDays(self, v):
        if abs(v * 4 - round(v * 4)) >= 1e-9:
            raise serializers.ValidationError('Invalid number: must be a multiple of 0.25')
        return v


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
