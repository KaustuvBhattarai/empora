"""
The request contract of Documents & letters (the zod schemas of apps/api/src/modules/documents/routes.ts) as DRF
serializers. Field names are the TS body keys, so the JSON API, the page forms and the services speak one shape;
`empora.core.validation.validate` reports problems in the TS issue wording.
"""
from __future__ import annotations

from rest_framework import serializers

from empora.core.validation import IsoDateField
from empora.db.models import CareerEvent, CompanyPolicy, EmployeeDocument, LetterRequest

from .letters import INPUT_TYPES

CODE_RE = r'^[a-z0-9_]{2,40}$'
CODE_MESSAGE = 'lowercase letters, digits and _'
REF_PREFIX_RE = r'^[A-Za-z0-9/_-]{1,20}$'
REQUEST_FILTERS = (*LetterRequest.Status.values, 'open')


def _code():
    return serializers.RegexField(CODE_RE, error_messages={'invalid': CODE_MESSAGE})


def _text(max_length: int, **kw):
    """z.string().trim().max(n) with optional extras (no minimum, so '' is allowed)."""
    return serializers.CharField(max_length=max_length, allow_blank=True, **kw)


def _nullish_text(max_length: int, *, trim: bool = True):
    return serializers.CharField(max_length=max_length, required=False, allow_null=True, allow_blank=True,
                                 trim_whitespace=trim)


# ---------------------------------------------------------------- categories and documents

class DocumentCategoryIn(serializers.Serializer):
    code = _code()
    name = serializers.CharField(min_length=1, max_length=80)
    employeeCanUpload = serializers.BooleanField(default=True)
    expiryRequired = serializers.BooleanField(default=False)
    visibleToEmployee = serializers.BooleanField(default=True)
    sortOrder = serializers.IntegerField(min_value=0, max_value=999, default=50)
    required = serializers.BooleanField(default=False)


class DocumentCategoryPatchIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80, required=False)
    employeeCanUpload = serializers.BooleanField(required=False)
    expiryRequired = serializers.BooleanField(required=False)
    visibleToEmployee = serializers.BooleanField(required=False)
    sortOrder = serializers.IntegerField(min_value=0, max_value=999, required=False)
    active = serializers.BooleanField(required=False)
    required = serializers.BooleanField(required=False)


class DocumentIn(serializers.Serializer):
    categoryId = serializers.UUIDField()
    title = serializers.CharField(min_length=1, max_length=120)
    fileId = serializers.UUIDField()
    expiryDate = IsoDateField(required=False, allow_null=True)
    visibleToEmployee = serializers.BooleanField(required=False)
    notes = _nullish_text(500)
    replacesId = serializers.UUIDField(required=False, allow_null=True)


class DocumentPatchIn(serializers.Serializer):
    title = serializers.CharField(min_length=1, max_length=120, required=False)
    expiryDate = IsoDateField(required=False, allow_null=True)
    visibleToEmployee = serializers.BooleanField(required=False)
    notes = _nullish_text(500)


class DocumentVerifyIn(serializers.Serializer):
    decision = serializers.ChoiceField(('verify', 'reject'))
    reason = _text(300, required=False)


class DocumentHistoryQuery(serializers.Serializer):
    history = serializers.ChoiceField(('0', '1'), required=False)


class DocumentQueueQuery(serializers.Serializer):
    days = serializers.IntegerField(min_value=0, max_value=365, default=30)


# ---------------------------------------------------------------- letters

# A formatted template keeps its markup, so its body may be longer than a plain one.
BODY_MAX = 100000
BODY_FORMATS = ('text', 'html')
PAGE_SIZES = ('A4', 'A5', 'Letter', 'Legal')
ORIENTATIONS = ('portrait', 'landscape')
KEY_RE = r'^[a-z][a-z0-9_]{0,29}$'
KEY_MESSAGE = 'lowercase letters, digits and _, starting with a letter'


class MarginsIn(serializers.Serializer):
    """Page margins in mm."""
    top = serializers.IntegerField(min_value=0, max_value=60)
    right = serializers.IntegerField(min_value=0, max_value=60)
    bottom = serializers.IntegerField(min_value=0, max_value=60)
    left = serializers.IntegerField(min_value=0, max_value=60)


class TemplateInputIn(serializers.Serializer):
    """A custom input asked for when the letter is issued (RigoHR: Letter Number, Number, Short Text, Long Text, Date,
    Date in BS); {{input.<key>}} in the template."""
    key = serializers.RegexField(KEY_RE, error_messages={'invalid': KEY_MESSAGE})
    label = serializers.CharField(min_length=1, max_length=60)
    type = serializers.ChoiceField(INPUT_TYPES)
    required = serializers.BooleanField(default=False)


def _inputs(**kw):
    return TemplateInputIn(many=True, **kw)


def _unique_inputs(rows):
    keys = [r['key'] for r in rows or []]
    if len(keys) != len(set(keys)):
        raise serializers.ValidationError('each input needs its own key')
    if len(keys) > 20:
        raise serializers.ValidationError('a template takes at most 20 inputs')
    return rows


class LetterTemplateIn(serializers.Serializer):
    code = _code()
    name = serializers.CharField(min_length=1, max_length=80)
    subject = serializers.CharField(min_length=1, max_length=160)
    body = serializers.CharField(min_length=1, max_length=BODY_MAX)
    requestable = serializers.BooleanField(default=False)
    visibleToEmployee = serializers.BooleanField(default=True)
    # RigoHR's template editor (EV-18).
    bodyFormat = serializers.ChoiceField(BODY_FORMATS, default='text')
    pageSize = serializers.ChoiceField(PAGE_SIZES, default='A4')
    orientation = serializers.ChoiceField(ORIENTATIONS, default='portrait')
    margins = MarginsIn(required=False)
    careerKind = serializers.ChoiceField(CareerEvent.Kind.values, required=False, allow_null=True)
    inputs = _inputs(required=False)

    def validate_inputs(self, v):
        return _unique_inputs(v)


class LetterTemplatePatchIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80, required=False)
    subject = serializers.CharField(min_length=1, max_length=160, required=False)
    body = serializers.CharField(min_length=1, max_length=BODY_MAX, required=False)
    requestable = serializers.BooleanField(required=False)
    visibleToEmployee = serializers.BooleanField(required=False)
    active = serializers.BooleanField(required=False)
    bodyFormat = serializers.ChoiceField(BODY_FORMATS, required=False)
    pageSize = serializers.ChoiceField(PAGE_SIZES, required=False)
    orientation = serializers.ChoiceField(ORIENTATIONS, required=False)
    margins = MarginsIn(required=False)
    careerKind = serializers.ChoiceField(CareerEvent.Kind.values, required=False, allow_null=True)
    inputs = _inputs(required=False)

    def validate_inputs(self, v):
        return _unique_inputs(v)


class LetterSettingsIn(serializers.Serializer):
    # z.string().trim().max(80).nullable(): the key is required, null clears it.
    signatoryName = _text(80, allow_null=True)
    signatoryTitle = _text(80, allow_null=True)
    refPrefix = serializers.RegexField(REF_PREFIX_RE, error_messages={'invalid': 'letters, digits, / _ - only'})
    # RigoHR's Configurations (EV-18): print the letterhead or leave room for a pre-printed one, and the company's
    # e-mail, phone and website for {{company.email}}, {{company.phone}} and {{company.website}}.
    printLetterhead = serializers.BooleanField(required=False)
    topMargin = serializers.IntegerField(min_value=0, max_value=400, required=False)
    companyEmail = _text(120, allow_null=True, required=False)
    companyPhone = _text(40, allow_null=True, required=False)
    companyWebsite = _text(120, allow_null=True, required=False)


class CustomPlaceholderIn(serializers.Serializer):
    key = serializers.RegexField(KEY_RE, error_messages={'invalid': KEY_MESSAGE})
    label = serializers.CharField(min_length=1, max_length=60)
    value = serializers.CharField(max_length=500, allow_blank=True)


class CustomPlaceholdersIn(serializers.Serializer):
    """RigoHR's Custom Placeholders: fixed values used in every letter, {{custom.<key>}}."""
    items = CustomPlaceholderIn(many=True)

    def validate_items(self, v):
        keys = [r['key'] for r in v]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError('each placeholder needs its own key')
        if len(keys) > 50:
            raise serializers.ValidationError('at most 50 custom placeholders')
        return v


class LetterPreviewIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    templateId = serializers.UUIDField(required=False)
    subject = _text(160, required=False, trim_whitespace=False)
    body = _text(BODY_MAX, required=False, trim_whitespace=False)
    purpose = _nullish_text(300, trim=False)
    addressedTo = _nullish_text(200, trim=False)
    # An unsaved template's format, page, event and inputs (EV-18), the inputs' values and the event to fill it from.
    bodyFormat = serializers.ChoiceField(BODY_FORMATS, required=False)
    pageSize = serializers.ChoiceField(PAGE_SIZES, required=False)
    orientation = serializers.ChoiceField(ORIENTATIONS, required=False)
    margins = MarginsIn(required=False)
    careerKind = serializers.ChoiceField(CareerEvent.Kind.values, required=False, allow_null=True)
    inputs = _inputs(required=False)
    inputValues = serializers.DictField(child=serializers.CharField(max_length=2000, allow_blank=True), required=False)
    eventId = serializers.UUIDField(required=False)


class LetterIssueIn(serializers.Serializer):
    templateId = serializers.UUIDField()
    employeeId = serializers.UUIDField()
    visibleToEmployee = serializers.BooleanField(required=False)
    purpose = _nullish_text(300)
    addressedTo = _nullish_text(200)
    requestId = serializers.UUIDField(required=False)
    allowMissing = serializers.BooleanField(default=False)
    # The template's custom inputs (EV-18) and the career event an event letter is for.
    inputs = serializers.DictField(child=serializers.CharField(max_length=2000, allow_blank=True), required=False)
    eventId = serializers.UUIDField(required=False)


class LettersQuery(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    q = _text(80, required=False, trim_whitespace=False)
    limit = serializers.IntegerField(min_value=1, max_value=500, default=200)
    # RigoHR's Letter Generation History filters (EV-17): issued between two days, the event kind, the template, event
    # letters or other letters, and who issued them.
    to = IsoDateField(required=False)
    kind = serializers.ChoiceField(CareerEvent.Kind.values, required=False)
    templateId = serializers.UUIDField(required=False)
    type = serializers.ChoiceField(('event', 'other'), required=False)
    issuedBy = serializers.UUIDField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)    # a Python keyword
        return fields


class EventLettersQuery(serializers.Serializer):
    """The event letter queue (EV-17): Not processed (pending), Processed or all, filtered like the events register."""
    state = serializers.ChoiceField(('pending', 'processed', 'all'), default='pending')
    kind = serializers.ChoiceField(CareerEvent.Kind.values, required=False)
    to = IsoDateField(required=False)
    employeeId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    q = _text(80, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=500, default=500)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField(required=False)
        return fields


class EventLetterIssueIn(serializers.Serializer):
    inputs = serializers.DictField(child=serializers.CharField(max_length=2000, allow_blank=True), required=False)
    visibleToEmployee = serializers.BooleanField(required=False)
    allowMissing = serializers.BooleanField(default=False)


class MarkProcessedIn(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)


class LetterVoidIn(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=300)


class LetterRequestIn(serializers.Serializer):
    templateId = serializers.UUIDField()
    purpose = serializers.CharField(min_length=3, max_length=300)
    addressedTo = _nullish_text(200)


class RequestsQuery(serializers.Serializer):
    status = serializers.ChoiceField(REQUEST_FILTERS, required=False)


# ---------------------------------------------------------------- policies

class CompanyPolicyIn(serializers.Serializer):
    """A resource (EV-27): a file (fileId) or a page (body), a draft or published at once."""
    title = serializers.CharField(min_length=1, max_length=160)
    description = _nullish_text(2000)
    kind = serializers.ChoiceField(CompanyPolicy.Kind.values, default=CompanyPolicy.Kind.FILE)
    fileId = serializers.UUIDField(required=False, allow_null=True)
    body = _nullish_text(100000, trim=False)
    stage = serializers.ChoiceField(CompanyPolicy.Stage.values, default=CompanyPolicy.Stage.PUBLISHED)
    audience = serializers.ChoiceField(CompanyPolicy.Audience.values, default=CompanyPolicy.Audience.ALL)
    audienceIds = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)
    accessGroupId = serializers.UUIDField(required=False, allow_null=True)
    categoryId = serializers.UUIDField(required=False, allow_null=True)
    ackTemplateId = serializers.UUIDField(required=False, allow_null=True)
    onboarding = serializers.BooleanField(default=False)
    requiresAck = serializers.BooleanField(default=True)


class CompanyPolicyPatchIn(serializers.Serializer):
    title = serializers.CharField(min_length=1, max_length=160, required=False)
    description = _nullish_text(2000)
    requiresAck = serializers.BooleanField(required=False)
    archived = serializers.BooleanField(required=False)
    # Publishing a draft notifies its audience; a published resource does not go back to draft.
    stage = serializers.ChoiceField((CompanyPolicy.Stage.PUBLISHED,), required=False)
    body = _nullish_text(100000, trim=False)
    categoryId = serializers.UUIDField(required=False, allow_null=True)
    ackTemplateId = serializers.UUIDField(required=False, allow_null=True)
    onboarding = serializers.BooleanField(required=False)


class PolicyArchivedQuery(serializers.Serializer):
    archived = serializers.ChoiceField(('0', '1'), required=False)
    stage = serializers.ChoiceField(CompanyPolicy.Stage.values, required=False)
    categoryId = serializers.UUIDField(required=False)
    accessGroupId = serializers.UUIDField(required=False)
    onboarding = serializers.ChoiceField(('0', '1'), required=False)


class ResourceCategoryIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)


class AccessRuleIn(serializers.Serializer):
    level = _nullish_text(80)
    orgUnitId = serializers.UUIDField(required=False, allow_null=True)
    designation = _nullish_text(120)


class ResourceAccessGroupIn(serializers.Serializer):
    """Rigo's access group: levels paired with departments or job titles (one rule a pair)."""
    name = serializers.CharField(min_length=1, max_length=80)
    rules = AccessRuleIn(many=True, max_length=200)


class AckTemplateIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    body = serializers.CharField(min_length=1, max_length=4000)


# ---------------------------------------------------------------- responses (JSON API documentation)

class DocumentIdOut(serializers.Serializer):
    id = serializers.UUIDField()


class DocumentOkOut(serializers.Serializer):
    ok = serializers.BooleanField()


class DocumentCategoryOut(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    employee_can_upload = serializers.BooleanField()
    expiry_required = serializers.BooleanField()
    visible_to_employee = serializers.BooleanField()
    sort_order = serializers.IntegerField()
    active = serializers.BooleanField()
    required = serializers.BooleanField()


class DocumentOut(serializers.Serializer):
    id = serializers.UUIDField()
    employee_id = serializers.UUIDField()
    category_id = serializers.UUIDField()
    category_name = serializers.CharField()
    title = serializers.CharField()
    version = serializers.IntegerField()
    is_current = serializers.BooleanField()
    status = serializers.ChoiceField(EmployeeDocument.Status.values)
    reject_reason = serializers.CharField(allow_null=True)
    expiry_date = serializers.CharField(allow_null=True)
    visible_to_employee = serializers.BooleanField()
    filename = serializers.CharField()
    mime = serializers.CharField()
    bytes = serializers.IntegerField()


class LetterIssuedOut(serializers.Serializer):
    id = serializers.UUIDField()
    refNo = serializers.CharField()


class PolicyRemindOut(serializers.Serializer):
    sent = serializers.IntegerField()


class LetterPreviewOut(serializers.Serializer):
    html = serializers.CharField()
    missing = serializers.ListField(child=serializers.CharField())
    unknown = serializers.ListField(child=serializers.CharField())
