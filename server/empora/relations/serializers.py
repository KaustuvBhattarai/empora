"""
The request contract of the employee relations API (the zod schemas of apps/api/src/modules/relations/routes.ts) as DRF
serializers. Field names are the TS body keys; services validate with empora.core.validation.validate, which reports
problems in the zod wording, so a page post and a JSON body are refused with the same messages.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from empora.core.validation import IsoDateField
from empora.db.models import (
    DisciplinaryCase, DisciplinaryStage, EmployeeTempAssignment, Grievance, KyeCampaign, KyeResponse, RegisteredDevice,
)

KYE_SECTIONS = ('personal', 'contact', 'emergency', 'family', 'education', 'experience', 'ids', 'bank', 'photo')
DEFAULT_SERVICE_YEARS = (1, 5, 10, 15, 20, 25, 30)


def Text(max_length: int, **kw) -> serializers.CharField:
    """z.string().trim().min(1).max(n)"""
    return serializers.CharField(max_length=max_length, **kw)


def OptionalText(max_length: int) -> serializers.CharField:
    """z.string().trim().max(n).nullish()"""
    return serializers.CharField(max_length=max_length, required=False, allow_null=True, allow_blank=True)


def Uuids(max_length: int | None = None, **kw) -> serializers.ListField:
    return serializers.ListField(child=serializers.UUIDField(), max_length=max_length, **kw)


def NullableUuid() -> serializers.UUIDField:
    """z.uuid().nullish()"""
    return serializers.UUIDField(required=False, allow_null=True)


class IsoDateTimeField(serializers.RegexField):
    """z.iso.datetime({offset: true}); the value stays the string the client sent."""

    def __init__(self, **kw):
        kw.setdefault('error_messages', {'invalid': 'Invalid ISO datetime'})
        super().__init__(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$', trim_whitespace=False, **kw)


class StrictSerializer(serializers.Serializer):
    """z.object(...).strict(): keys the schema does not name are refused."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = [k for k in data if k not in self.fields]
            if unknown:
                raise serializers.ValidationError({'non_field_errors': [f'Unrecognized key: "{k}"' for k in unknown]})
        return super().to_internal_value(data)


# ---------------------------------------------------------------- policy

def _statutory_retirement_age() -> int:
    """The Labour Act's age (Sec 147) once its rule is approved; 58 before that, as this policy always defaulted."""
    from empora.people.labour import retirement_age
    return retirement_age() or 58


@extend_schema_serializer(component_name='RelationsPolicyIn')
class PolicyIn(serializers.Serializer):
    # Compulsory retirement age; the default is the Labour Act's (Sec 147, rule labour.retirement_age), 58 until another
    # dated version is approved.
    retirementAge = serializers.IntegerField(min_value=40, max_value=80, default=_statutory_retirement_age)
    serviceYears = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=60), max_length=20,
                                         default=lambda: list(DEFAULT_SERVICE_YEARS))
    registeredDevicesOnly = serializers.BooleanField(default=False)
    appealDays = serializers.IntegerField(min_value=1, max_value=90, default=15)


# ---------------------------------------------------------------- grievances

class CommitteeIn(serializers.Serializer):
    userIds = Uuids(max_length=20)


CATEGORY_CODE = r'^[a-z][a-z0-9_]{1,39}$'
#: Rigo's three tabs of Grievance Reports (EV-13) and the statuses each holds.
GRIEVANCE_GROUPS = {
    'new': ('submitted',),
    'pending': ('under_review', 'hearing_scheduled', 'appealed'),
    'resolved': ('decided', 'closed', 'withdrawn'),
}


class GrievanceIn(serializers.Serializer):
    category = serializers.RegexField(CATEGORY_CODE, max_length=40)  # a type of the company's list, checked in services
    subject = Text(160)
    description = Text(8000)
    concerns = OptionalText(500)
    fileIds = Uuids(max_length=5, default=list)
    excludeUserIds = Uuids(max_length=10, default=list)
    # Rigo's report (EV-13): stay anonymous ("Not disclosed" to the people who handle it), when it happened, and
    # whether it happened more than once.
    anonymous = serializers.BooleanField(default=False)
    incidentDate = IsoDateField(required=False, allow_null=True)
    repeated = serializers.BooleanField(default=False)


class GrievanceQueryIn(serializers.Serializer):
    scope = serializers.ChoiceField(('mine', 'handle'), default='mine')
    status = serializers.CharField(max_length=40, required=False, trim_whitespace=False)
    # The handlers' list (EV-13): Rigo's tab, words in the number, subject or name, the reporter's branch, the type,
    # filed between two dates, and the download.
    group = serializers.ChoiceField(tuple(GRIEVANCE_GROUPS), required=False)
    q = serializers.CharField(max_length=100, required=False)
    branchId = serializers.UUIDField(required=False)
    category = serializers.RegexField(CATEGORY_CODE, max_length=40, required=False)
    to = IsoDateField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)

    def to_internal_value(self, data):
        # `from` is a Python keyword: read it here.
        out = super().to_internal_value(data)
        if data.get('from'):
            out['from'] = IsoDateField().to_internal_value(data['from'])
        return out


@extend_schema_serializer(component_name='RelationsNoteIn')
class NoteIn(serializers.Serializer):
    body = Text(4000)
    shared = serializers.BooleanField(default=False)
    actionDate = IsoDateField(required=False, allow_null=True)  # Rigo's action date (EV-13)


class NoteEditIn(StrictSerializer):
    """The author changes their note while the grievance is open (EV-13)."""
    body = Text(4000, required=False)
    shared = serializers.BooleanField(required=False)
    actionDate = IsoDateField(required=False, allow_null=True)


class ReopenIn(serializers.Serializer):
    reason = Text(1000)


class ArchiveIn(serializers.Serializer):
    archived = serializers.BooleanField(default=True)


class CategoryRowIn(serializers.Serializer):
    code = serializers.RegexField(CATEGORY_CODE, max_length=40, required=False, allow_null=True)
    nameEn = Text(80)
    nameNe = OptionalText(80)
    active = serializers.BooleanField(default=True)


class CategoriesIn(serializers.Serializer):
    categories = serializers.ListField(child=CategoryRowIn(), min_length=1, max_length=60)


class GrievanceUpdateIn(StrictSerializer):
    status = serializers.ChoiceField((Grievance.Status.UNDER_REVIEW, Grievance.Status.HEARING_SCHEDULED), required=False)
    hearingAt = IsoDateTimeField(required=False, allow_null=True)
    hearingPlace = OptionalText(200)
    excludeUserIds = Uuids(max_length=20, required=False)
    category = serializers.RegexField(CATEGORY_CODE, max_length=40, required=False)  # Rigo's Edit Grievance Type


class GrievanceDecisionIn(serializers.Serializer):
    outcome = serializers.ChoiceField(Grievance.Outcome.values)
    findings = Text(8000)


class AppealIn(serializers.Serializer):
    reason = Text(4000)


class AppealDecisionIn(serializers.Serializer):
    outcome = serializers.ChoiceField(Grievance.AppealOutcome.values)
    note = Text(4000)
    newOutcome = serializers.ChoiceField(Grievance.Outcome.values, required=False)


# ---------------------------------------------------------------- disciplinary action

class StageIn(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    code = serializers.RegexField(r'^[a-z0-9_]{2,40}$', trim_whitespace=False, error_messages={'invalid': 'Invalid string'})
    name = Text(80)
    severity = serializers.IntegerField(min_value=1, max_value=9)
    effect = serializers.ChoiceField(DisciplinaryStage.Effect.values)
    letterTemplateCode = OptionalText(40)
    active = serializers.BooleanField(default=True)


class LadderNamesIn(serializers.Serializer):
    counselling = Text(40)
    verbal = Text(40)
    written = Text(40)
    action = Text(40)


class LadderIn(serializers.Serializer):
    """RigoHR's Disciplinary Stages (CH-18): the four stages' names and the written warning levels."""
    names = LadderNamesIn()
    writtenLevels = serializers.ListField(child=Text(40), min_length=1, max_length=9)


class StagesIn(serializers.Serializer):
    stages = StageIn(many=True, min_length=1, max_length=20)
    ladder = LadderIn(required=False)


LADDER_TABS = ('open', 'counselling', 'verbal', 'written', 'action', 'closed')


class CasesQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    status = serializers.CharField(max_length=20, required=False, trim_whitespace=False)
    # RigoHR's tabs and filters (CH-18): the ladder step, registered between two days, level, job title and case title.
    ladder = serializers.ChoiceField(LADDER_TABS, required=False)
    to = IsoDateField(required=False)
    level = serializers.CharField(max_length=80, required=False)
    designation = serializers.CharField(max_length=120, required=False)
    title = serializers.CharField(max_length=160, required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)    # a Python keyword
        return fields


class CaseIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    category = serializers.ChoiceField(DisciplinaryCase.Category.values)
    incidentDate = IsoDateField()
    incident = Text(8000)
    # RigoHR's New Case (CH-18): title, reported by, notify to and a file.
    title = OptionalText(160)
    reportedById = NullableUuid()
    notifyTo = Uuids(20, required=False)
    fileId = NullableUuid()


class StepIn(serializers.Serializer):
    """A step of the ladder (CH-18). `by`: counselled by, in presence of, or authorised by."""
    kind = serializers.ChoiceField(('counselling', 'verbal', 'written', 'action', 'close'))
    date = IsoDateField()
    by = OptionalText(120)
    note = Text(4000)
    level = serializers.IntegerField(min_value=1, max_value=9, required=False)
    delivery = serializers.ChoiceField(('email', 'in_person'), required=False)
    stageId = NullableUuid()
    effectiveFrom = IsoDateField(required=False)
    effectiveTo = IsoDateField(required=False)
    fileId = NullableUuid()
    force = serializers.BooleanField(default=False)


class ShowCauseIn(serializers.Serializer):
    text = Text(8000)
    responseDue = IsoDateField()


class CaseResponseIn(serializers.Serializer):
    response = Text(8000)


class CaseDecisionIn(serializers.Serializer):
    stageId = serializers.UUIDField(allow_null=True)
    note = Text(8000)
    suspensionFrom = IsoDateField(required=False)
    suspensionTo = IsoDateField(required=False)
    lastWorkingDay = IsoDateField(required=False)
    # The date a Close step (CH-18) gives the decision.
    closeDate = IsoDateField(required=False)
    # HR confirms the employee had the Labour Act's chance to explain (Sec 135) where the case does not show it: deciding
    # before the reply deadline because they already explained (e.g. admitted the incident in a hearing), or deciding an
    # action with no show-cause notice in Empora because one was served outside it and its time to explain has passed.
    force = serializers.BooleanField(default=False)


class LetterLinkIn(serializers.Serializer):
    letterId = serializers.UUIDField()


@extend_schema_serializer(component_name='RelationsReasonIn')
class ReasonIn(serializers.Serializer):
    reason = Text(1000)


# ---------------------------------------------------------------- completeness, milestones, contract

class EmployeeQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)


class MilestonesQueryIn(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=3660, default=60)
    # Rigo's Employee Milestone tabs (CH-17): expired contracts, contracts ending, retirement and service milestones.
    # Without a kind, every upcoming date as before.
    kind = serializers.ChoiceField(('expired_contract', 'contract_end', 'retirement', 'service'), required=False)
    # Service: people completing this many months in the window, or with monthsTo, people whose service today is
    # between the two (in whole months).
    months = serializers.IntegerField(min_value=1, max_value=600, required=False)
    monthsTo = serializers.IntegerField(min_value=1, max_value=600, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('csv',), required=False)

    def validate(self, attrs):
        # The upcoming overview keeps its year at most; Rigo's lists take any number of days.
        if not attrs.get('kind') and attrs['days'] > 366:
            raise serializers.ValidationError({'days': 'Ensure this value is less than or equal to 366.'})
        if attrs.get('kind') == 'service' and not attrs.get('months'):
            raise serializers.ValidationError({'months': 'choose the months of service'})
        if attrs.get('monthsTo') and attrs['monthsTo'] < (attrs.get('months') or 1):
            raise serializers.ValidationError({'monthsTo': 'must not be less than the months'})
        return attrs


class ContractIn(serializers.Serializer):
    contractEnd = IsoDateField(allow_null=True)


# ---------------------------------------------------------------- acting and deputation

ASSIGNMENT_STATUSES = (*EmployeeTempAssignment.Status.values, 'all')


class AssignmentsQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(ASSIGNMENT_STATUSES, default=EmployeeTempAssignment.Status.ACTIVE)
    # RigoHR's filters (CH-9): the kind, the employee's branch and department, and the acting level.
    kind = serializers.ChoiceField(EmployeeTempAssignment.Kind.values, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    level = serializers.CharField(max_length=80, required=False)


@extend_schema_serializer(component_name='RelationsAssignmentIn')
class AssignmentIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    kind = serializers.ChoiceField(EmployeeTempAssignment.Kind.values)
    designationId = NullableUuid()
    designation = OptionalText(120)
    branchId = NullableUuid()
    orgUnitId = NullableUuid()
    startDate = IsoDateField()
    endDate = IsoDateField()
    note = OptionalText(500)
    # RigoHR's form (CH-9): reason, acting level, letter number and its file; commute days for a deputation.
    reason = OptionalText(500)
    jobLevel = OptionalText(80)
    letterNo = OptionalText(60)
    fileId = NullableUuid()
    commuteDays = serializers.IntegerField(min_value=0, max_value=366, required=False, allow_null=True)


class AssignmentPatchIn(serializers.Serializer):
    """Changes to an assignment waiting for approval (CH-9): any field but the employee and the kind."""
    designationId = NullableUuid()
    designation = OptionalText(120)
    branchId = NullableUuid()
    orgUnitId = NullableUuid()
    startDate = IsoDateField(required=False)
    endDate = IsoDateField(required=False)
    note = OptionalText(500)
    reason = OptionalText(500)
    jobLevel = OptionalText(80)
    letterNo = OptionalText(60)
    fileId = NullableUuid()
    commuteDays = serializers.IntegerField(min_value=0, max_value=366, required=False, allow_null=True)


class AssignmentEndIn(serializers.Serializer):
    endDate = IsoDateField(required=False)
    cancel = serializers.BooleanField(default=False)


# ---------------------------------------------------------------- Know Your Employee

class CampaignIn(serializers.Serializer):
    title = Text(160)
    message = OptionalText(2000)
    sections = serializers.ListField(child=serializers.ChoiceField(KYE_SECTIONS), min_length=1)
    audienceKind = serializers.ChoiceField(KyeCampaign.AudienceKind.values, default=KyeCampaign.AudienceKind.ALL)
    audienceId = NullableUuid()
    dueDate = IsoDateField()


class KyeResponseIn(serializers.Serializer):
    status = serializers.ChoiceField((KyeResponse.Status.CONFIRMED, KyeResponse.Status.CHANGES_REQUESTED))
    note = OptionalText(1000)


# ---------------------------------------------------------------- pop-ups and devices

class DismissIn(serializers.Serializer):
    acknowledge = serializers.BooleanField(default=False)


@extend_schema_serializer(component_name='PushDeviceIn')
class DeviceIn(serializers.Serializer):
    token = serializers.RegexField(r'^[A-Za-z0-9_-]+$', min_length=16, max_length=200, trim_whitespace=False,
                                   error_messages={'invalid': 'Invalid string'})
    label = Text(80)


DEVICE_STATUSES = (*RegisteredDevice.Status.values, 'all')
# reset (Rigo's Reset): an approved device is removed and its token freed, so the person can register again.
DEVICE_ACTIONS = ('approve', 'reject', 'revoke', 'reset')
DEVICE_VIEWS = ('all', 'changes', 'registered', 'unregistered', 'terminated')


class DevicesQueryIn(serializers.Serializer):
    status = serializers.ChoiceField(DEVICE_STATUSES, default='all')
    # Rigo's tabs (CH-22, relations/device_register.py); without it the list is by status as before.
    view = serializers.ChoiceField(DEVICE_VIEWS, required=False)


class DeviceHistoryQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
