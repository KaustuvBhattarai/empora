"""
Request contracts of the people app (the zod schemas of apps/api/src/modules/people), as DRF serializers. Services
validate TS-shaped bodies with empora.core.validation.validate(...), which reports problems in the zod wording.

Shared helpers for the slice (employees and lifecycle use them too):
- StrictSerializer: zod .strict(), unknown keys are refused with 'Unrecognized key: "x"'.
- text(n) / opt_text(n) / nullish_text(n): the trimmed string shapes the TS schemas use everywhere.
- phone(), regex(...), uuid(...), choice(...), iso_date(...).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal

from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from empora.core.errors import ValidationError
from empora.core.validation import IsoDateField, choice_message
from empora.db.models import CareerEvent, Employee, OrgUnit

# ---------------------------------------------------------------- shared building blocks


class StrictSerializer(serializers.Serializer):
    """zod `.strict()`: keys the schema does not know are refused (reported next to any field problems)."""

    def to_internal_value(self, data):
        extra = [k for k in data if k not in self.fields] if isinstance(data, Mapping) else []
        problems = [f'Unrecognized key: "{k}"' for k in extra]
        try:
            out = super().to_internal_value(data)
        except serializers.ValidationError as e:
            if problems:
                detail = e.detail if isinstance(e.detail, dict) else {'non_field_errors': e.detail}
                raise serializers.ValidationError({'non_field_errors': problems, **detail}) from None
            raise
        if problems:
            raise serializers.ValidationError({'non_field_errors': problems})
        return out


def text(n: int, *, min_length: int = 1, **kw) -> serializers.CharField:
    """z.string().trim().min(1).max(n)"""
    return serializers.CharField(max_length=n, min_length=min_length if min_length > 1 else None, **kw)


def opt_text(n: int, **kw) -> serializers.CharField:
    """z.string().trim().max(n).optional(): may be left out or empty."""
    return serializers.CharField(max_length=n, required=False, allow_blank=True, **kw)


def nullish_text(n: int, *, trim: bool = True, **kw) -> serializers.CharField:
    """z.string().max(n).nullish() (trimmed unless trim=False)."""
    return serializers.CharField(max_length=n, required=False, allow_null=True, allow_blank=True, trim_whitespace=trim, **kw)


def raw_text(n: int, *, min_length: int | None = None, **kw) -> serializers.CharField:
    """z.string().max(n) without .trim()."""
    kw.setdefault('allow_blank', not min_length)
    return serializers.CharField(max_length=n, min_length=min_length, trim_whitespace=False, **kw)


class PatternField(serializers.RegexField):
    """z.string().regex(re, message): an empty string fails the pattern too (with the pattern's message)."""

    def run_validation(self, data=serializers.empty):
        if isinstance(data, str) and (data == '' or (self.trim_whitespace and data.strip() == '')):
            self.fail('invalid')
        return super().run_validation(data)


def regex(pattern: str, message: str, **kw) -> PatternField:
    """z.string().regex(re, message); trimmed unless trim_whitespace=False is passed."""
    return PatternField(pattern, error_messages={'invalid': message}, **kw)


def nullish(field_cls, *args, **kw):
    return field_cls(*args, required=False, allow_null=True, **kw)


def one_of(values, value):
    """z.enum(values).parse(value) for a single query value: the value, or ValidationError in the zod wording."""
    if value not in values:
        raise ValidationError([{'path': '', 'message': choice_message(values)}])
    return value


def choice(values, **kw) -> serializers.ChoiceField:
    return serializers.ChoiceField(list(values), **kw)


def uuid(**kw) -> serializers.UUIDField:
    return serializers.UUIDField(**kw)


def iso_date(**kw) -> IsoDateField:
    return IsoDateField(**kw)


class NumberField(serializers.FloatField):
    """z.number(): whole numbers stay integers (as JSON.parse gives them), so stored JSON matches the TS output."""

    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail('invalid')
        v = super().to_internal_value(data)
        return int(v) if float(v).is_integer() and not isinstance(data, float) else v


PHONE_RE = r'^\+?[0-9 ()-]{6,20}$'


def phone_number(**kw) -> serializers.RegexField:
    return regex(PHONE_RE, 'phone number', **kw)


PAN_RE = r'^\d{9}$'

# ---------------------------------------------------------------- org structure


@extend_schema_serializer(component_name='PeopleBranchIn')
class BranchIn(StrictSerializer):
    code = text(20)
    nameEn = text(120)
    address = nullish_text(300)
    phone = nullish_text(30)
    headEmployeeId = nullish(serializers.UUIDField)
    # Where the branch is: holidays given to a province, district or municipality follow it.
    province = nullish_text(80)
    district = nullish_text(80)
    municipality = nullish_text(120)
    # Check-in channels for the branch (AD-6): null follows the company's attendance policy.
    webClockIn = nullish(serializers.BooleanField)
    mobileClockIn = nullish(serializers.BooleanField)


class UnitIn(StrictSerializer):
    kind = choice(OrgUnit.Kind.values)
    code = text(20)
    nameEn = text(120)
    parentId = nullish(serializers.UUIDField)
    branchId = nullish(serializers.UUIDField)
    headEmployeeId = nullish(serializers.UUIDField)
    description = nullish_text(500)
    costCentreId = nullish(serializers.UUIDField)


class DesignationIn(StrictSerializer):
    code = text(20)
    nameEn = text(120)
    grade = nullish_text(40)
    jobLevel = nullish(serializers.IntegerField, min_value=1, max_value=20)
    orgUnitId = nullish(serializers.UUIDField)
    description = nullish_text(500)
    active = serializers.BooleanField(required=False)
    # Job architecture (AD-11): the levels the title is open to, its job family, category and order.
    levelIds = serializers.ListField(child=serializers.UUIDField(), max_length=200, required=False)
    familyId = nullish(serializers.UUIDField)
    category = nullish(serializers.ChoiceField, choices=('administration', 'technical'))
    sortOrder = nullish(serializers.IntegerField, min_value=0, max_value=9999)


@extend_schema_serializer(component_name='PeoplePolicyIn')
class PolicyIn(StrictSerializer):
    # Four-eyes (SEC-A-03/A-04): on unless an administrator switches it off with a reason (core/safeguards.py).
    makerChecker = serializers.BooleanField(default=True)


# ---------------------------------------------------------------- directory, change requests, photos


class DirectoryQuery(serializers.Serializer):
    search = opt_text(100)
    orgUnitId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    # The people behind the summary's "Joined in the last 30 days" (join date within the last N days).
    joinedWithin = serializers.IntegerField(required=False, min_value=1, max_value=366)
    # One page of the list (audit 04 §13 E21): the response says how many match in all and whether more follow.
    limit = serializers.IntegerField(required=False, min_value=1, max_value=1000, default=1000)
    offset = serializers.IntegerField(required=False, min_value=0, default=0)


class MyTeamQuery(serializers.Serializer):
    """GET /people/my-team (CH-16): Rigo's Direct subordinates, My branch and My department; the people a named proxy
    files for (CH-15). Without a view, the first with anyone in it."""
    view = serializers.ChoiceField(choices=('direct', 'branch', 'department', 'proxied'), required=False)
    q = opt_text(100)


class AnyValueField(serializers.Field):
    """z.any(): anything, including null."""

    def __init__(self, **kw):
        kw.setdefault('required', False)
        kw.setdefault('allow_null', True)
        super().__init__(**kw)

    def to_internal_value(self, data):
        return data

    def to_representation(self, value):
        return value


class ChangeIn(StrictSerializer):
    section = serializers.CharField(max_length=40, trim_whitespace=False, allow_blank=True)
    value = AnyValueField()
    reason = opt_text(500)
    proofFileId = serializers.UUIDField(required=False)


class AvatarIn(StrictSerializer):
    fileId = serializers.UUIDField()


REQUEST_STATUSES = ('pending', 'approved', 'rejected', 'cancelled', 'all')




# ---------------------------------------------------------------- career events

SEPARATION_TYPES = ('resignation', 'termination', 'retirement', 'contract_end', 'death', 'other')
EMPLOYMENT_TYPES = ('regular', 'work_based', 'time_based', 'casual', 'part_time')


class CareerDetailsIn(StrictSerializer):
    designationId = serializers.UUIDField(required=False)
    designation = text(120, required=False)
    grade = text(40, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = nullish(serializers.UUIDField)
    managerId = nullish(serializers.UUIDField)
    employmentType = choice(EMPLOYMENT_TYPES, required=False)
    separationType = choice(SEPARATION_TYPES, required=False)
    revisionPercent = NumberField(min_value=-100, max_value=1000, required=False)
    reason = opt_text(500)
    # A reason chosen from the catalogue (AD-13): replaced by its text when the event is recorded.
    reasonId = serializers.UUIDField(required=False)
    endDate = iso_date(required=False)
    # RigoHR's Job Placement fields (Re-Hire, EV-11): level, job status (the worker category) and location; the
    # appointment letter's number and date.
    jobLevel = text(80, required=False)
    workerCategoryId = serializers.UUIDField(required=False)
    workLocation = text(120, required=False)
    # Rigo's Functional Title Change and Unit Transfer (AD-13).
    functionalTitle = text(120, required=False)
    businessUnit = text(120, required=False)
    letterNumber = text(60, required=False)
    letterDate = iso_date(required=False)


class CareerIn(serializers.Serializer):
    kind = choice(CareerEvent.Kind.values)
    effectiveDate = iso_date()
    details = CareerDetailsIn(default=dict)
    note = opt_text(1000)
    # RigoHR's event document (EV-9): an upload with purpose career_event.
    fileId = nullish(serializers.UUIDField)


class EventTypeIn(StrictSerializer):
    label = text(80, required=False)
    showInHistory = serializers.BooleanField(required=False)
    active = serializers.BooleanField(required=False)


class EventReasonIn(StrictSerializer):
    kind = choice(CareerEvent.Kind.values)
    text = text(200)
    sortOrder = serializers.IntegerField(required=False, min_value=0, max_value=32000)
    active = serializers.BooleanField(required=False)


EVENT_STATES = ('waiting', 'scheduled', 'applied', 'declined', 'cancelled')


class EventsQueryIn(serializers.Serializer):
    """The employee events register's filters (EV-9), as RigoHR's Employee Events: the state tab, the employee, the
    effective dates, the event category, branch and department (with the units below it)."""
    state = choice(EVENT_STATES, required=False)
    employeeId = serializers.UUIDField(required=False)
    category = serializers.CharField(max_length=40, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=200, default=50)


EventsQueryIn._declared_fields['from'] = iso_date(required=False)
EventsQueryIn._declared_fields['to'] = iso_date(required=False)

CHANGE_VIEWS = ('general', 'critical')
CHANGE_ACTIONS = ('add', 'edit', 'delete')
INITIATED_BY = ('self', 'admin')


class ChangeHistoryQueryIn(serializers.Serializer):
    """The change history's filters (EV-8), as RigoHR's Data Change Request: General or Critical (bank, ID and HR
    sections), dates, employee, section, action (add, edit or delete) and initiated by (the employee or an admin)."""
    view = choice(CHANGE_VIEWS, required=False)
    employeeId = serializers.UUIDField(required=False)
    section = serializers.CharField(max_length=40, required=False)
    action = choice(CHANGE_ACTIONS, required=False)
    initiatedBy = choice(INITIATED_BY, required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=200, default=50)


ChangeHistoryQueryIn._declared_fields['from'] = iso_date(required=False)
ChangeHistoryQueryIn._declared_fields['to'] = iso_date(required=False)


class ChangeRequestsQueryIn(ChangeHistoryQueryIn):
    """The change requests register: the history's filters and the request status (default pending)."""
    status = choice(REQUEST_STATUSES, required=False)


# ---------------------------------------------------------------- profile sections (profile.ts)


class AddressIn(StrictSerializer):
    """A Nepal address as Rigo keeps it: country, province, district, local body (municipality), ward and two locality
    lines. The text is kept as given; engines.nepal_divisions offers the choices."""
    country = nullish_text(60)
    province = nullish_text(60)
    district = nullish_text(60)
    municipality = nullish_text(80)
    ward = nullish(serializers.IntegerField, min_value=1, max_value=40)
    street = nullish_text(160)
    street2 = nullish_text(160)


class PersonalIn(StrictSerializer):
    gender = nullish(serializers.ChoiceField, Employee.Gender.values)
    dob = nullish(IsoDateField)
    # The tax status (single or couple); civilStatus is the marital status in Rigo's five words (CH-10).
    maritalStatus = nullish(serializers.ChoiceField, Employee.MaritalStatus.values)
    civilStatus = nullish(serializers.ChoiceField, Employee.CivilStatus.values)
    bloodGroup = nullish(serializers.ChoiceField, Employee.BloodGroup.values)
    nationality = nullish_text(60)


class ContactIn(StrictSerializer):
    personalEmail = nullish(serializers.EmailField, max_length=160)
    personalPhone = phone_number(required=False, allow_null=True)
    workPhone = phone_number(required=False, allow_null=True)
    permanentAddress = AddressIn(required=False, allow_null=True)
    temporaryAddress = AddressIn(required=False, allow_null=True)
    sameAddress = serializers.BooleanField(required=False)
    addressType = nullish(serializers.ChoiceField, Employee.AddressType.values)
    geoLocation = regex(r'^-?\d{1,2}(\.\d+)?\s*,\s*-?\d{1,3}(\.\d+)?$', 'location as latitude,longitude (e.g. 27.7172,85.3240)',
                        required=False, allow_null=True, max_length=60)
    correspondence = nullish(serializers.ChoiceField, Employee.Correspondence.values)


class HealthIn(StrictSerializer):
    """Health, for HR only (Rigo's Health card)."""
    height = regex(r'^\d{1,2}(-\d{1,2})?$', 'height in feet-inch, e.g. 5-10', required=False, allow_null=True)
    weightKg = nullish(serializers.DecimalField, max_digits=5, decimal_places=1, min_value=1, max_value=399, coerce_to_string=False)
    birthmark = nullish_text(120)
    healthStatus = nullish(serializers.ChoiceField, Employee.HealthStatus.values)
    healthCondition = nullish_text(240)
    ongoingTreatment = nullish_text(240)
    disability = serializers.BooleanField(required=False)
    disabilityNote = nullish_text(240)


class EthnicityIn(StrictSerializer):
    """Optional and for HR only; religion is not kept."""
    ethnicity = nullish_text(60)


class UuidText(serializers.UUIDField):
    """A file or document id as text: section values are stored as JSON (change requests) and compared as text."""

    def to_internal_value(self, data):
        return str(super().to_internal_value(data))


# Rigo's driving licence vehicle categories (CH-12), in its order.
VEHICLE_CATEGORIES = ('scooter', 'motorbike', 'car', 'minibus', 'passenger_bus', 'medium_truck', 'heavy_truck',
                      'construction')


class BankIn(StrictSerializer):
    bankCode = nullish_text(80)
    bankBranch = nullish_text(80)
    bankAccount = regex(r'^[0-9A-Za-z-]{4,40}$', 'account number', required=False)


class IdsIn(StrictSerializer):
    pan = regex(PAN_RE, 'PAN must be 9 digits', required=False, allow_null=True)
    citizenshipNo = regex(r'^[0-9A-Za-z/ -]{3,30}$', 'citizenship number', required=False, allow_null=True)
    citizenshipDistrict = nullish_text(60)
    citizenshipIssuedOn = nullish(IsoDateField)
    passportNo = regex(r'^[0-9A-Za-z]{5,20}$', 'passport number', required=False, allow_null=True)
    passportExpiry = nullish(IsoDateField)
    licenceNo = regex(r'^[0-9A-Za-z/ -]{4,30}$', 'licence number', required=False, allow_null=True)
    licenceExpiry = nullish(IsoDateField)
    licenceCategory = nullish_text(40)
    nationalId = regex(r'^[0-9A-Za-z/ -]{6,30}$', 'national ID number', required=False, allow_null=True)
    ssfId = nullish_text(20)
    citId = nullish_text(40)
    pfId = nullish_text(40)
    # Rigo's ID forms (CH-12): the licence's issue date and vehicle categories, the passport's issue date and district,
    # and each ID's scan as one of the person's documents.
    licenceIssuedOn = nullish(IsoDateField)
    licenceCategories = serializers.ListField(child=choice(VEHICLE_CATEGORIES), max_length=8, required=False,
                                              allow_null=True)
    passportIssuedOn = nullish(IsoDateField)
    passportIssueDistrict = nullish_text(80)
    citizenshipDocId = nullish(UuidText)
    nationalIdDocId = nullish(UuidText)
    licenceDocId = nullish(UuidText)
    passportDocId = nullish(UuidText)

    def validate_licenceCategories(self, value):
        """Once each, in Rigo's order, so the same ticks compare equal."""
        return None if value is None else [c for c in VEHICLE_CATEGORIES if c in value]


class ContactPersonIn(StrictSerializer):
    name = text(120)
    relation = text(40)
    phone = phone_number()
    altPhone = phone_number(required=False, allow_null=True)
    address = nullish_text(200)


class EmergencyIn(StrictSerializer):
    contacts = ContactPersonIn(many=True, max_length=5)


class PositiveShare(serializers.FloatField):
    default_error_messages = {'positive': 'Too small: expected number to be >0'}

    def to_internal_value(self, data):
        v = super().to_internal_value(data)
        if v <= 0:
            self.fail('positive')
        return int(v) if float(v).is_integer() else v


FAMILY_RELATIONS = ('spouse', 'father', 'mother', 'son', 'daughter', 'sibling', 'brother', 'sister', 'father_in_law',
                    'mother_in_law', 'grandfather', 'grandmother', 'other')
MASKED = '••••'
FAMILY_ID_RE = re.compile(r'^[0-9A-Za-z/ -]{3,30}$')


class FamilyMemberIn(StrictSerializer):
    name = text(120)
    relation = choice(FAMILY_RELATIONS)
    dob = nullish(IsoDateField)
    occupation = nullish_text(80)
    phone = phone_number(required=False, allow_null=True)
    isDependent = serializers.BooleanField(default=False)
    isNominee = serializers.BooleanField(default=False)
    nomineeShare = PositiveShare(max_value=100, required=False, allow_null=True)
    # CH-10. The ID numbers come back masked ("•••• 1234") when unchanged; the stored number is then kept.
    nationality = nullish_text(60)
    citizenshipNo = nullish_text(40)
    nationalId = nullish_text(40)
    insuranceEligible = serializers.BooleanField(default=False)
    note = nullish_text(240)
    nomineeAddress = AddressIn(required=False, allow_null=True)

    def validate(self, attrs):
        for k, what in (('citizenshipNo', 'citizenship number'), ('nationalId', 'national ID number')):
            v = attrs.get(k)
            if v and not v.startswith(MASKED) and not FAMILY_ID_RE.match(v):
                raise serializers.ValidationError({k: [f'Invalid {what}']})
        return attrs


class FamilyIn(StrictSerializer):
    members = FamilyMemberIn(many=True, max_length=20)

    def validate(self, attrs):
        members = attrs.get('members') or []
        nominees = [m for m in members if m.get('isNominee')]
        problems = []
        if any(not m.get('nomineeShare') for m in nominees):
            problems.append('every nominee needs a share')
        elif nominees and abs(sum(m.get('nomineeShare') or 0 for m in nominees) - 100) > 0.001:
            problems.append('nominee shares must add up to 100%')
        if any(not m.get('isNominee') and m.get('nomineeShare') for m in members):
            problems.append('only nominees have a share')
        if problems:
            raise serializers.ValidationError({'members': problems})
        return attrs


def _year(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1950, max_value=2200, **kw)


# Rigo's qualification levels as well (CH-11): school level, vocational, professional, literate and illiterate.
EDUCATION_LEVELS = ('see', 'plus_two', 'diploma', 'bachelor', 'master', 'mphil', 'phd', 'school', 'vocational', 'professional',
                    'literate', 'illiterate', 'other')
GRADE_TYPES = ('percent', 'gpa')
SKILL_LEVELS = ('beginner', 'intermediate', 'advanced', 'expert')
# Rigo's fluency words: speaking Fluent, Excellent, Good, Understand; writing Excellent, Very good, Good, Average, None.
SPEAKING_FLUENCY = ('fluent', 'excellent', 'good', 'understand')
WRITING_FLUENCY = ('excellent', 'very_good', 'good', 'average', 'none')
PUBLICATION_TYPES = ('book', 'magazine_article', 'online_article', 'research_paper')
DURATION_UNITS = ('year', 'month', 'week', 'day')


def _month(**kw) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, max_value=12, required=False, allow_null=True, **kw)


def _maybe(values) -> serializers.ChoiceField:
    return serializers.ChoiceField(list(values), required=False, allow_null=True)


class EducationItemIn(StrictSerializer):
    level = choice(EDUCATION_LEVELS)
    degree = nullish_text(120)
    field = nullish_text(120)
    institution = text(160)
    board = nullish_text(160)
    startYear = _year(required=False, allow_null=True)
    endYear = _year(required=False, allow_null=True)     # the passed year (AD)
    result = nullish_text(40)                             # the percentage or the GPA, as gradeType says
    # Rigo's Education form (CH-11): faculty, country, passed month, % or GPA, major subjects and a file.
    faculty = nullish_text(120)
    country = nullish_text(80)
    passedMonth = _month()
    gradeType = _maybe(GRADE_TYPES)
    majorSubjects = nullish_text(500)
    fileId = nullish(UuidText)

    def validate(self, attrs):
        if attrs.get('startYear') and attrs.get('endYear') and attrs['endYear'] < attrs['startYear']:
            raise serializers.ValidationError('end year is before start year')
        return attrs


class EducationIn(StrictSerializer):
    items = EducationItemIn(many=True, max_length=15)


class ExperienceItemIn(StrictSerializer):
    organisation = text(160)
    designation = nullish_text(120)
    fromDate = nullish(IsoDateField)
    toDate = nullish(IsoDateField)
    responsibilities = nullish_text(1000)
    reasonForLeaving = nullish_text(300)
    place = nullish_text(120)
    country = nullish_text(80)

    def validate(self, attrs):
        if attrs.get('fromDate') and attrs.get('toDate') and attrs['toDate'] < attrs['fromDate']:
            raise serializers.ValidationError('end date is before start date')
        return attrs


class ExperienceIn(StrictSerializer):
    items = ExperienceItemIn(many=True, max_length=20)


class SkillItemIn(StrictSerializer):
    name = text(60)
    level = _maybe(SKILL_LEVELS)
    note = nullish_text(300)
    fileId = nullish(UuidText)


class LanguageItemIn(StrictSerializer):
    language = text(40)
    speaking = _maybe(SPEAKING_FLUENCY)
    writing = _maybe(WRITING_FLUENCY)
    motherTongue = serializers.BooleanField(required=False)


class SkillsIn(StrictSerializer):
    """Skills with a level and languages with their fluency (CH-11). A plain name, as earlier requests and imports send
    it, is taken as a skill or language without a level."""
    skills = SkillItemIn(many=True, max_length=30, required=False)
    languages = LanguageItemIn(many=True, max_length=15, required=False)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            data = dict(data)
            for k, key in (('skills', 'name'), ('languages', 'language')):
                if isinstance(data.get(k), list):
                    data[k] = [{key: x} if isinstance(x, str) else x for x in data[k]]
        return super().to_internal_value(data)


# ---------------------------------------------------------------- Rigo's other background records (CH-11)

class ReferenceItemIn(StrictSerializer):
    name = text(120)
    organisation = nullish_text(160)
    jobTitle = nullish_text(120)
    email = nullish(serializers.EmailField, max_length=200)
    phone = nullish_text(30)


class SeminarItemIn(StrictSerializer):
    organiser = text(160)
    country = nullish_text(80)
    place = nullish_text(120)
    duration = nullish(serializers.IntegerField, min_value=1, max_value=1000)
    durationUnit = _maybe(DURATION_UNITS)
    fromDate = nullish(IsoDateField)
    toDate = nullish(IsoDateField)
    note = nullish_text(500)

    def validate(self, attrs):
        if attrs.get('fromDate') and attrs.get('toDate') and attrs['toDate'] < attrs['fromDate']:
            raise serializers.ValidationError('end date is before start date')
        return attrs


class PublicationItemIn(StrictSerializer):
    type = _maybe(PUBLICATION_TYPES)
    name = text(200)
    publisher = nullish_text(160)
    country = nullish_text(80)
    year = _year(required=False, allow_null=True)


class ActivityItemIn(StrictSerializer):
    name = text(120)
    level = _maybe(SKILL_LEVELS)
    note = nullish_text(300)


class AwardItemIn(StrictSerializer):
    name = text(160)
    givenBy = nullish_text(160)
    month = _month()
    year = _year(required=False, allow_null=True)
    cashPrize = nullish(NumberField, min_value=0, max_value=1e9)
    note = nullish_text(500)
    fileId = nullish(UuidText)


class ReferencesIn(StrictSerializer):
    items = ReferenceItemIn(many=True, max_length=20)


class SeminarsIn(StrictSerializer):
    items = SeminarItemIn(many=True, max_length=30)


class PublicationsIn(StrictSerializer):
    items = PublicationItemIn(many=True, max_length=30)


class ActivitiesIn(StrictSerializer):
    items = ActivityItemIn(many=True, max_length=30)


class AwardsIn(StrictSerializer):
    items = AwardItemIn(many=True, max_length=30)


# ---------------------------------------------------------------- head appointments (CH-8)

class HeadIn(StrictSerializer):
    """A branch manager or department head appointment, Regular or Acting (Rigo's Assignment)."""
    scope = choice(('branch', 'unit'))
    branchId = nullish(serializers.UUIDField)
    orgUnitId = nullish(serializers.UUIDField)
    employeeId = serializers.UUIDField()
    kind = choice(('regular', 'acting'))
    reason = nullish_text(500)
    startDate = IsoDateField()
    endDate = IsoDateField(required=False, allow_null=True)
    letterNo = nullish_text(60)
    fileId = nullish(serializers.UUIDField)
    note = nullish_text(2000)


class HeadCompleteIn(StrictSerializer):
    endDate = IsoDateField()
    note = nullish_text(2000)


class HeadsQuery(serializers.Serializer):
    scope = choice(('branch', 'unit'), required=False)
    view = choice(('current', 'history'), required=False, default='current')
    kind = choice(('regular', 'acting'), required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    q = serializers.CharField(max_length=100, required=False)


TAX_MODES = ('slab', 'flat', 'none')


class TaxIn(StrictSerializer):
    """Income tax (PS-6, HR only): on the slabs, at a fixed flat rate of the month's taxable pay, or not calculated.
    The rate is a fraction (0.15 = 15%) and is required for the flat mode only."""
    taxMode = serializers.ChoiceField(TAX_MODES, error_messages={'invalid_choice': choice_message(TAX_MODES)})
    flatTaxRate = serializers.DecimalField(max_digits=6, decimal_places=4, min_value=Decimal('0.0001'), max_value=Decimal('1'),
                                           required=False, allow_null=True, coerce_to_string=True)

    def validate(self, attrs):
        if attrs['taxMode'] == 'flat' and attrs.get('flatTaxRate') is None:
            raise serializers.ValidationError({'flatTaxRate': 'a flat tax rate is required (for example 0.15 for 15%)'})
        if attrs['taxMode'] != 'flat':
            attrs['flatTaxRate'] = None
        elif attrs.get('flatTaxRate') is not None:
            attrs['flatTaxRate'] = str(attrs['flatTaxRate'])
        return attrs


PF_METHODS = ('default', 'fixed', 'percent')


class RetirementIn(StrictSerializer):
    """Retirement fund options (PS-17, HR only): Rigo's Pay SSF to Employee, and its PF Deduction Options (Default PF at
    the law's rates of basic; a fixed amount; or a percentage of chosen heads, e.g. 10 for 10%). A PF of its own runs
    beside the SSF."""
    ssfPayToEmployee = serializers.BooleanField(default=False)
    pfMethod = serializers.ChoiceField(PF_METHODS, default='default', error_messages={'invalid_choice': choice_message(PF_METHODS)})
    pfValue = serializers.DecimalField(max_digits=12, decimal_places=4, min_value=Decimal('0.0001'), required=False,
                                       allow_null=True, coerce_to_string=True)
    pfBaseCodes = serializers.ListField(child=serializers.RegexField(r'^[A-Z][A-Z0-9_]{0,39}$'), required=False, max_length=10)

    def validate(self, attrs):
        method = attrs.get('pfMethod', 'default')
        if method == 'default':
            return {**attrs, 'pfMethod': 'default', 'pfValue': None, 'pfBaseCodes': ['BASIC']}
        value = attrs.get('pfValue')
        if value is None:
            raise serializers.ValidationError({'pfValue': 'an amount is required' if method == 'fixed' else 'a percentage is required'})
        if method == 'percent' and Decimal(str(value)) > 100:
            raise serializers.ValidationError({'pfValue': 'a percentage is at most 100'})
        codes = list(dict.fromkeys(attrs.get('pfBaseCodes') or ['BASIC'])) if method == 'percent' else ['BASIC']
        return {**attrs, 'pfValue': str(value), 'pfBaseCodes': codes}


SECTION_SERIALIZERS: dict[str, type[serializers.Serializer]] = {
    'personal': PersonalIn, 'contact': ContactIn, 'bank': BankIn, 'ids': IdsIn, 'emergency': EmergencyIn,
    'family': FamilyIn, 'education': EducationIn, 'experience': ExperienceIn, 'skills': SkillsIn, 'tax': TaxIn,
    'retirement': RetirementIn,
    'health': HealthIn, 'ethnicity': EthnicityIn,
    'references': ReferencesIn, 'seminars': SeminarsIn, 'publications': PublicationsIn, 'activities': ActivitiesIn,
    'awards': AwardsIn,
}
# Sections only HR may change (never requested by the employee).
HR_EDIT_SECTIONS = ('tax', 'retirement')
