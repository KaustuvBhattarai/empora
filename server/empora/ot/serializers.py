"""
The overtime request contract (the zod schemas of apps/api/src/modules/ot/routes.ts) as DRF serializers. Field names
are the TS body and query keys, so JSON clients, the page forms and the services speak the same shape;
`empora.core.validation.validate` reports problems in the TS issue list.

zod parity: body numbers must be JSON numbers and strings JSON strings (zod refused "45", true and 12 where the
schema said number or string); the page forms hand the services Python values, so they are unaffected.
"""
from __future__ import annotations

from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail

from empora.core.validation import HhmmField, IsoDateField
from empora.db.models import OtRequest, OtSlip

# Labour Act 2074 Sec 30(1): 4 h/day, 24 h/week. Never relaxed by settings.
CAP_DAY_MIN = 240
CAP_WEEK_MIN = 1440

SCOPES = ('own', 'team', 'all')
REGISTER_FORMATS = ('json', 'csv')


class StrictIntegerField(serializers.IntegerField):
    """z.number().int(): a JSON number, not a numeric string or a boolean."""

    def to_internal_value(self, data):
        if isinstance(data, (str, bool)):
            self.fail('invalid')
        return super().to_internal_value(data)


class StrictCharField(serializers.CharField):
    """z.string(): a JSON string, not a number or a boolean."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class StrictUUIDField(serializers.UUIDField):
    """z.uuid(): a string, not a JSON number."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


def time_span(start: str, end: str) -> int:
    """Minutes from start to end ('HH:MM'); an end before the start is the next morning. 0 when they are equal."""
    a = int(start[:2]) * 60 + int(start[3:])
    b = int(end[:2]) * 60 + int(end[3:])
    return (b - a) % 1440


def _required(key: str):
    return serializers.ValidationError({key: [ErrorDetail('Required', code='required')]})


class _Timed(serializers.Serializer):
    """AT-17, Rigo's Overtime Request: the overtime type, and the start and end time. With both times the minutes are
    the span between them (requestedMin may be left out, and if given must match)."""
    otTypeId = StrictUUIDField(required=False, allow_null=True)
    startTime = HhmmField(required=False, allow_null=True)
    endTime = HhmmField(required=False, allow_null=True)

    def validate(self, attrs):
        start, end = attrs.get('startTime'), attrs.get('endTime')
        if (start is None) != (end is None):
            raise _required('endTime' if start else 'startTime')
        if start is not None:
            span = time_span(start, end)
            if not span:
                raise serializers.ValidationError({'endTime': ['the end must differ from the start']})
            if attrs.get('requestedMin') is None:
                attrs['requestedMin'] = span
            elif attrs['requestedMin'] != span:
                raise serializers.ValidationError({'requestedMin': [f'{span} minutes from the start to the end']})
        elif attrs.get('requestedMin') is None:
            raise _required('requestedMin')
        return attrs


class OtRequestIn(_Timed):
    """POST /ot/requests."""
    employeeId = StrictUUIDField(required=False)
    localDate = IsoDateField()
    requestedMin = StrictIntegerField(min_value=1, required=False)
    reason = StrictCharField(max_length=500, required=False, allow_blank=True, trim_whitespace=False)


class OtBulkRequestIn(_Timed):
    """POST /ot/requests/bulk: the same pre-approval for several people of a crew."""
    employeeIds = serializers.ListField(child=StrictUUIDField(), min_length=1, max_length=200)
    localDate = IsoDateField()
    requestedMin = StrictIntegerField(min_value=1, required=False)
    reason = StrictCharField(max_length=500, required=False, allow_blank=True, trim_whitespace=False)


class OtAssignIn(OtBulkRequestIn):
    """POST /ot/requests/assign (Rigo's Assign Overtime): HR gives overtime, approved at once without the chain."""


class OtRequestPatchIn(serializers.Serializer):
    """PATCH /ot/requests/:id: correct a pending request; only the keys given change."""
    localDate = IsoDateField(required=False)
    requestedMin = StrictIntegerField(min_value=1, required=False)
    reason = StrictCharField(max_length=500, required=False, allow_blank=True, allow_null=True, trim_whitespace=False)


class _DateRange(serializers.Serializer):
    """Adds the `from` key (a Python keyword, so not a class attribute) before the declared fields."""
    from_required = False

    def get_fields(self):
        return {'from': IsoDateField(required=self.from_required), **super().get_fields()}


class _Placed(serializers.Serializer):
    """AT-17 filters of both lists: the overtime type, and the branch and department the employee is placed in."""
    otTypeId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)


class OtRequestsQueryIn(_DateRange, _Placed):
    """GET /ot/requests."""
    employeeId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(OtRequest.Status.values, required=False)
    to = IsoDateField(required=False)
    scope = serializers.ChoiceField(SCOPES, required=False)


class OtSlipsQueryIn(_DateRange, _Placed):
    """GET /ot/slips."""
    employeeId = serializers.UUIDField(required=False)
    to = IsoDateField(required=False)
    status = serializers.ChoiceField(OtSlip.Status.values, required=False)


class OtUnapprovedQueryIn(_DateRange):
    """GET /ot/unapproved: days whose overtime waits for a pre-approval (default: the last 30 days)."""
    employeeId = serializers.UUIDField(required=False)
    to = IsoDateField(required=False)
    scope = serializers.ChoiceField(SCOPES, required=False)


# The status the decider saw: a slip someone else decided in the meantime is then a 409 instead of a second decision
# on top of the first (SEC-A-22).
def _expected_status():
    return serializers.ChoiceField(OtSlip.Status.values, required=False)


class OtApproveSlipIn(serializers.Serializer):
    """POST /ot/slips/:id/approve: without approvedMin the detected minutes are approved."""
    approvedMin = StrictIntegerField(min_value=0, max_value=CAP_DAY_MIN, required=False)
    expectedStatus = _expected_status()


class OtBulkApproveSlipsIn(serializers.Serializer):
    """POST /ot/slips/bulk-approve: each slip at its detected minutes, within the daily cap."""
    ids = serializers.ListField(child=StrictUUIDField(), min_length=1, max_length=500)
    expectedStatus = _expected_status()


class OtRejectSlipIn(serializers.Serializer):
    """POST /ot/slips/:id/reject: the employee sees the reason."""
    reason = StrictCharField(min_length=3, max_length=500, trim_whitespace=False)
    expectedStatus = _expected_status()


class OtCompOffIn(serializers.Serializer):
    """POST /ot/slips/:id/comp-off."""
    expectedStatus = _expected_status()


class OtRegisterQueryIn(_DateRange):
    """GET /ot/register; `status` keeps one status, as the slips list does."""
    from_required = True
    to = IsoDateField()
    format = serializers.ChoiceField(REGISTER_FORMATS, default='json')
    status = serializers.ChoiceField(OtSlip.Status.values, required=False)



# ---------------------------------------------------------------- response shapes (for the API schema)

class OtRequestOut(serializers.Serializer):
    id = serializers.UUIDField()
    employee_id = serializers.UUIDField()
    emp_code = serializers.CharField()
    name_en = serializers.CharField()
    local_date = serializers.DateField()
    requested_min = serializers.IntegerField()
    approved_min = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField(allow_null=True)
    status = serializers.ChoiceField(OtRequest.Status.values)
    workflow_instance_id = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()
    decided_at = serializers.DateTimeField(allow_null=True)
    slip_id = serializers.UUIDField(allow_null=True)
    slip_status = serializers.ChoiceField(OtSlip.Status.values, allow_null=True)
    detected_min = serializers.IntegerField(allow_null=True)
    day_ot_min = serializers.FloatField(allow_null=True)
    ot_type_id = serializers.UUIDField(allow_null=True)
    ot_type_name = serializers.CharField(allow_null=True)
    start_time = serializers.TimeField(allow_null=True)
    end_time = serializers.TimeField(allow_null=True)
    assigned = serializers.BooleanField(help_text='HR assigned it, approved without the chain (shown as "Admin")')
    can_decide = serializers.BooleanField()
    can_edit = serializers.BooleanField()


class OtSlipOut(serializers.Serializer):
    id = serializers.UUIDField()
    employee_id = serializers.UUIDField()
    emp_code = serializers.CharField()
    name_en = serializers.CharField()
    local_date = serializers.DateField()
    detected_min = serializers.IntegerField()
    approved_min = serializers.IntegerField(allow_null=True)
    multiplier = serializers.DecimalField(max_digits=6, decimal_places=3)
    day_type = serializers.ChoiceField(OtSlip.DayType.values)
    status = serializers.ChoiceField(OtSlip.Status.values)
    posted_payslip_id = serializers.UUIDField(allow_null=True)
    reviewed_by = serializers.UUIDField(allow_null=True)
    reviewed_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    request_id = serializers.UUIDField(allow_null=True)
    request_status = serializers.ChoiceField(OtRequest.Status.values, allow_null=True)
    preapproved_min = serializers.IntegerField(allow_null=True)
    ot_type_id = serializers.UUIDField(allow_null=True)
    ot_type_name = serializers.CharField(allow_null=True)
    pay_run = serializers.ChoiceField(('computed', 'locked'), allow_null=True)


class OtRequestsOut(serializers.Serializer):
    requests = OtRequestOut(many=True)


class OtSlipsOut(serializers.Serializer):
    slips = OtSlipOut(many=True)


class OtCreatedOut(serializers.Serializer):
    id = serializers.UUIDField()


class OtOkOut(serializers.Serializer):
    ok = serializers.BooleanField()


class OtApprovedOut(OtOkOut):
    approvedMin = serializers.IntegerField()


class OtCompOffOut(OtOkOut):
    days = serializers.FloatField()
    expiresOn = serializers.DateField()


class OtSubstituteOut(serializers.Serializer):
    days = serializers.FloatField()
    expiresOn = serializers.DateField()


class OtApprovedLateOut(OtApprovedOut):
    nextRun = serializers.BooleanField(required=False)
    message = serializers.CharField(required=False)
    # Work on a public holiday approved as substitute leave (the "substitute leave" holiday-work setting).
    substituteLeave = OtSubstituteOut(required=False)


class OtPolicyOut(serializers.Serializer):
    class Policy(serializers.Serializer):
        requirePreapproval = serializers.BooleanField()
        capDayMin = serializers.IntegerField()
        capWeekMin = serializers.IntegerField()
        statutoryCapDayMin = serializers.IntegerField()
        statutoryCapWeekMin = serializers.IntegerField()
        minThresholdMin = serializers.IntegerField()
        roundingMin = serializers.IntegerField()
        pastDatedDays = serializers.IntegerField()
        holidayWork = serializers.ChoiceField(('substitute_leave', 'pay', 'employee_choice'))

    policy = Policy()


class OtBulkResultsOut(serializers.Serializer):
    results = serializers.ListField(child=serializers.DictField())


class OtUnapprovedDayOut(serializers.Serializer):
    employee_id = serializers.UUIDField()
    emp_code = serializers.CharField()
    name_en = serializers.CharField()
    local_date = serializers.DateField()
    bs_date = serializers.CharField(allow_null=True)
    status = serializers.CharField()
    raw_min = serializers.FloatField()
    day_type = serializers.ChoiceField(OtSlip.DayType.values)


class OtUnapprovedOut(serializers.Serializer):
    days = OtUnapprovedDayOut(many=True)
