"""
Request contracts of the leave API (the TS zod schemas of modules/leave/routes.ts) as DRF serializers, validated with
empora.core.validation.validate so problems come back in the zod wording.
"""
from __future__ import annotations

import math

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from empora.core.validation import HhmmField, IsoDateField
from empora.db.models import LeaveLedger, LeaveRequest, LeaveType


def _kind(v) -> str:
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'boolean'
    if isinstance(v, (int, float)):
        return 'number'
    if isinstance(v, str):
        return 'string'
    if isinstance(v, (list, tuple)):
        return 'array'
    if isinstance(v, dict):
        return 'object'
    return type(v).__name__


def _n(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


@extend_schema_field(OpenApiTypes.NUMBER)
class NumberField(serializers.Field):
    """A JSON number (zod z.number()): strings and booleans are refused; `integer=True` is z.number().int()."""

    def __init__(self, *, min_value=None, max_value=None, integer: bool = False, **kw):
        self.min_value, self.max_value, self.integer = min_value, max_value, integer
        super().__init__(**kw)

    def to_internal_value(self, v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and not math.isfinite(v)):
            raise serializers.ValidationError(f'Expected number, received {_kind(v)}')
        if self.integer and not float(v).is_integer():
            raise serializers.ValidationError('Expected integer, received float')
        if self.integer:
            v = int(v)
        if self.min_value is not None and v < self.min_value:
            raise serializers.ValidationError(f'Too small: expected number to be >={_n(self.min_value)}')
        if self.max_value is not None and v > self.max_value:
            raise serializers.ValidationError(f'Too big: expected number to be <={_n(self.max_value)}')
        return v

    def to_representation(self, value):
        return value


@extend_schema_field(OpenApiTypes.BOOL)
class BoolField(serializers.Field):
    """z.boolean(): only true and false."""

    def to_internal_value(self, v):
        if not isinstance(v, bool):
            raise serializers.ValidationError(f'Expected boolean, received {_kind(v)}')
        return v

    def to_representation(self, value):
        return value


def _text(max_length: int, min_length: int | None = None, **kw) -> serializers.CharField:
    """z.string() with limits; zod did not trim these."""
    return serializers.CharField(max_length=max_length, min_length=min_length, allow_blank=min_length is None,
                                 trim_whitespace=False, **kw)


def _nullish(field_cls, **kw):
    return field_cls(required=False, allow_null=True, **kw)


HALF_DAYS = LeaveRequest.HalfDay.values
STATUSES = LeaveRequest.Status.values
SCOPES = ('own', 'team', 'all')
ADJUST_KINDS = tuple(r.value for r in (LeaveLedger.Reason.ADJUSTMENT, LeaveLedger.Reason.ALLOCATION,
                                      LeaveLedger.Reason.CARRY_FORWARD))


# ---------------------------------------------------------------- leave types

class TypeIn(serializers.Serializer):
    """typeBody. Validate with partial=True for PATCH: only the keys that were sent are kept, no defaults."""
    code = serializers.CharField(min_length=1, max_length=20, trim_whitespace=False)
    nameEn = serializers.CharField(min_length=1, max_length=80, trim_whitespace=False)
    nameNe = _text(80, required=False)
    paid = BoolField(default=True)
    accrualBasis = serializers.ChoiceField(LeaveType.AccrualBasis.values, default=LeaveType.AccrualBasis.NONE.value)
    accrualDays = NumberField(min_value=0, default=0)
    accrualPerWorkedDays = _nullish(NumberField, integer=True, min_value=1)
    maxBalance = _nullish(NumberField, min_value=0)
    carryForward = BoolField(default=True)
    encashable = BoolField(default=False)
    certificateAfterDays = _nullish(NumberField, integer=True, min_value=0)
    allowHalfDay = BoolField(default=True)
    maxConsecutiveDays = _nullish(NumberField, integer=True, min_value=1)
    minServiceDays = NumberField(integer=True, min_value=0, default=0)
    negativeBalanceLimit = NumberField(min_value=0, default=0)
    genderScope = serializers.ChoiceField(LeaveType.GenderScope.values, default=LeaveType.GenderScope.ALL.value)
    sandwichRule = BoolField(default=False)
    expiryDays = _nullish(NumberField, integer=True, min_value=1)
    eventDays = _nullish(NumberField, min_value=0.5, max_value=365)
    allowHourly = BoolField(default=False)
    # The per-type sandwich policy (leave/sandwich.py checks its shape); null goes back to the on/off sandwichRule.
    sandwichPolicy = serializers.JSONField(required=False, allow_null=True)
    clubWithId = _nullish(serializers.UUIDField)
    sortOrder = NumberField(integer=True, min_value=0, max_value=9999, required=False)
    # Encashment caps (PR-6, leave/encashment.py), as RigoHR's leave rules hold them; null = no cap.
    carryForwardCap = _nullish(NumberField, min_value=0, max_value=9999)
    yearEndEncashCap = _nullish(NumberField, min_value=0, max_value=9999)
    separationEncashCap = _nullish(NumberField, min_value=0, max_value=9999)
    yearEndOrder = serializers.ChoiceField(('carry_first', 'encash_first'), required=False)
    # Compensatory leave (LV-11): credit for a full and a half day worked, the most in a month and in one claim.
    compFullCredit = NumberField(min_value=0, max_value=10, required=False)
    compHalfCredit = NumberField(min_value=0, max_value=10, required=False)
    compMonthlyCap = _nullish(NumberField, min_value=0, max_value=9999)
    compMaxPerRequest = _nullish(NumberField, min_value=0, max_value=9999)
    compWithoutAttendance = BoolField(required=False)
    # Setup and request rules as Rigo's Leave Types and Rules form has them (LV-4, LV-8).
    shortName = _nullish(serializers.CharField, max_length=4, trim_whitespace=True, allow_blank=True)
    active = BoolField(required=False)
    maxDaysAhead = _nullish(NumberField, integer=True, min_value=0, max_value=3650)
    maxDaysBack = _nullish(NumberField, integer=True, min_value=0, max_value=3650)
    minDays = NumberField(min_value=0, max_value=365, required=False)
    reasonRequired = BoolField(required=False)
    employeesCanRequest = BoolField(required=False)
    allowOnHolidays = BoolField(required=False)
    appliesToCategories = serializers.ListField(child=serializers.UUIDField(), max_length=50, required=False)


class OrderIn(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=100)


# ---------------------------------------------------------------- balances, preview, requests

class BalancesQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    asOf = IsoDateField(required=False)


class PreviewQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    leaveTypeId = serializers.UUIDField()
    to = IsoDateField()
    halfDay = serializers.ChoiceField(HALF_DAYS, required=False)
    fromTime = HhmmField(required=False)
    toTime = HhmmField(required=False)
    # 'add' claims compensatory leave for the days worked (LV-11); 'take' (the default) is leave taken.
    kind = serializers.ChoiceField(LeaveRequest.Kind.values, required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()            # a Python keyword, so declared here
        return fields


class RequestIn(PreviewQueryIn):
    reason = _text(1000, required=False)
    substituteId = serializers.UUIDField(required=False, allow_null=True)
    attachmentKey = _text(200, required=False)
    override = BoolField(required=False)


class AssignIn(RequestIn):
    """POST /leave/requests/assign (HR): leave filed for an employee and, with approveNow (the default), approved at
    once with HR's name on the decision. RigoHR asks for a reason."""
    reason = _text(1000, min_length=1)
    approveNow = BoolField(default=True)


class EditIn(PreviewQueryIn):
    """POST /leave/requests/<id>/edit (HR): the approved request as it should now read."""
    reason = _text(1000, min_length=1)
    attachmentKey = _text(200, required=False)
    substituteId = serializers.UUIDField(required=False, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['leaveTypeId'].required = False
        return fields


# The tabs of HR's Leave Requests list, as RigoHR names them: Request (nobody has acted yet), Pending (a first approver
# has approved, a later level has not), Approved, Rejected, Cancelled and All.
STAGES = ('request', 'pending', 'approved', 'rejected', 'cancelled', 'all')
# Columns the list can be sorted by (the table's header buttons).
SORTS = ('employee', 'requested', 'branch', 'leave', 'start', 'end', 'duration', 'hours', 'status')


class ListQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(STATUSES, required=False)
    to = IsoDateField(required=False)
    scope = serializers.ChoiceField(SCOPES, required=False)
    stage = serializers.ChoiceField(STAGES, required=False)
    typeId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    sort = serializers.ChoiceField(SORTS, required=False)
    dir = serializers.ChoiceField(('asc', 'desc'), required=False)
    page = serializers.IntegerField(required=False, min_value=1)
    pageSize = serializers.IntegerField(required=False, min_value=1, max_value=200)
    format = serializers.ChoiceField(('json', 'csv'), required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)
        return fields


class CancelIn(serializers.Serializer):
    reason = _text(500, required=False)


class YearEndQueryIn(serializers.Serializer):
    """GET /leave/year-end: the dry run for each employee's latest leave-year end on or before asOf (default today)."""
    asOf = IsoDateField(required=False)


class YearEndApplyIn(serializers.Serializer):
    """POST /leave/year-end: post what the dry run shows (idempotent)."""
    asOf = IsoDateField(required=False)


class AdjustIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    leaveTypeId = serializers.UUIDField()
    deltaDays = NumberField(min_value=-365, max_value=365)
    reason = _text(500, min_length=3)
    effectiveDate = IsoDateField(required=False)
    kind = serializers.ChoiceField(ADJUST_KINDS, default=LeaveLedger.Reason.ADJUSTMENT.value)

    def validate_deltaDays(self, v):
        if v == 0:
            raise serializers.ValidationError('deltaDays cannot be 0')
        return v


class LedgerQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    leaveTypeId = serializers.UUIDField(required=False)
    # A leave year (the BS year it starts in), paging and the running balance (LV-12).
    leaveYear = serializers.IntegerField(required=False, min_value=2000, max_value=2200)
    page = serializers.IntegerField(required=False, min_value=1)
    pageSize = serializers.IntegerField(required=False, min_value=1, max_value=500)


class BalanceGridQueryIn(serializers.Serializer):
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    asOf = IsoDateField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


class BalanceYearQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    leaveYear = serializers.IntegerField(required=False, min_value=2000, max_value=2200)


class TeamCalendarQueryIn(serializers.Serializer):
    to = IsoDateField()

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


# ---------------------------------------------------------------- sandwich exceptions (LV-1)

class SandwichExceptionQueryIn(serializers.Serializer):
    """GET /leave/sandwich-exceptions: exceptions overlapping [from, to]; with employeeId, theirs and everyone's."""
    to = IsoDateField(required=False)
    employeeId = serializers.UUIDField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)
        return fields


class SandwichExceptionIn(serializers.Serializer):
    """POST /leave/sandwich-exceptions: for one employee, or for everyone when employeeId is left out or null."""
    employeeId = serializers.UUIDField(required=False, allow_null=True)
    to = IsoDateField()
    note = _text(500, min_length=1)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


# ---------------------------------------------------------------- year-end encashment lines (LV-3)

ENCASHMENT_STATUSES = ('pending', 'paid', 'cancelled', 'all')


class EncashmentQueryIn(serializers.Serializer):
    """GET /leave/encashments: the year-end encashment lines (default: pending)."""
    status = serializers.ChoiceField(ENCASHMENT_STATUSES, required=False)
    leaveTypeId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)


class EncashmentCancelIn(serializers.Serializer):
    """POST /leave/encashments/<id>/cancel: the days go back to the balance."""
    reason = _text(500, min_length=3)


# ---------------------------------------------------------------- month-end balances (LV-6)

class MonthEndQueryIn(serializers.Serializer):
    """GET /leave/adjustments: Rigo's Leave Adjustment grid for one type and one ended BS month."""
    typeId = serializers.UUIDField()
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


class MonthEndRowIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    newEom = NumberField(min_value=-9999, max_value=9999)


class MonthEndSetIn(serializers.Serializer):
    """POST /leave/adjustments: the new closing balance (New EoM) of each listed employee, dated the month end."""
    typeId = serializers.UUIDField()
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    reason = _text(500, min_length=3)
    rows = serializers.ListField(child=MonthEndRowIn(), min_length=1, max_length=5000)
