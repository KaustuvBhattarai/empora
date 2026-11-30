"""
Employee self-onboarding. A new employee, at first sign-in, fills in the details HR has not entered, uploads the
required documents and a passport-size photo, and gives their PAN and SSF numbers; only then do they reach the app.

The company's settings (`people.onboarding`, Settings > People > Onboarding) say whether it is on, whom it applies to
(new employees, or everyone at their next sign-in) and which details are required; the required documents are the
document categories marked Required (document_category.required), and the passport photo is its own switch. What is
"there" is the record completeness check (people/completeness.py) for each detail, a current document for each
category, and a Photograph document for the photo.

The steps save into an encrypted draft on the employee's employee_onboarding row, so they can leave and come back.
Submitting turns the draft into the ordinary profile change requests (one per section, in HR's approvals) without a
push each, and sends HR one notice. Submitted unlocks the gate (core/api.IsSignedIn, core/auth.AuthUser
.must_complete_onboarding); once HR has decided every request, the onboarding is complete, or pending again if
something required was turned down.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.blind_index import pan_index_candidates
from empora.core.clock import npt_today
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, ValidationError
from empora.core.settings_store import get_setting, put_setting
from empora.core.validation import plain, validate
from empora.db.models import (AppUser, Company, CompanyMembership, DocumentCategory, Employee, EmployeeDocument,
                              EmployeeOnboarding, ProfileChangeRequest)

from . import completeness
from .profile import SECRET_FIELDS, SECTION_LABEL, mask, parse_section, read_profile

POLICY_KEY = 'people.onboarding'
Status = EmployeeOnboarding.Status


def _members(v: dict, **want) -> bool:
    return any(all(m.get(k) == x for k, x in want.items()) for m in v.get('members') or [])


#: Each detail an employee can be asked for (a record completeness check): the profile section it is filled in, and
#: whether a proposed value of that section fills it.
PROBES = {
    'dob': ('personal', lambda v: bool(v.get('dob'))),
    'gender': ('personal', lambda v: bool(v.get('gender'))),
    'marital_status': ('personal', lambda v: bool(v.get('maritalStatus'))),
    'blood_group': ('personal', lambda v: bool(v.get('bloodGroup'))),
    'phone': ('contact', lambda v: bool(v.get('personalPhone') or v.get('workPhone'))),
    'personal_email': ('contact', lambda v: bool(v.get('personalEmail'))),
    'address': ('contact', lambda v: bool((v.get('permanentAddress') or {}).get('district'))),
    'emergency': ('emergency', lambda v: bool(v.get('contacts'))),
    'father': ('family', lambda v: _members(v, relation='father')),
    'mother': ('family', lambda v: _members(v, relation='mother')),
    'grandfather': ('family', lambda v: _members(v, relation='grandfather')),
    'nominee': ('family', lambda v: _members(v, isNominee=True)),
    'education': ('education', lambda v: bool(v.get('items'))),
    'bank': ('bank', lambda v: bool(v.get('bankAccount'))),
    'pan': ('ids', lambda v: bool(v.get('pan'))),
    'ssf_id': ('ids', lambda v: bool(v.get('ssfId'))),
    'citizenship': ('ids', lambda v: bool(v.get('citizenshipNo'))),
    'national_id': ('ids', lambda v: bool(v.get('nationalId'))),
    'passport': ('ids', lambda v: bool(v.get('passportNo'))),
    'licence': ('ids', lambda v: bool(v.get('licenceNo'))),
}
FIELD_KEYS = tuple(PROBES)
#: The screens, in order, and the profile sections each one saves.
SECTION_STEP = {'personal': 'about', 'contact': 'contact', 'emergency': 'contact', 'family': 'family',
                'education': 'education', 'bank': 'bank', 'ids': 'ids'}
STEP_SECTIONS = ('personal', 'contact', 'emergency', 'family', 'education', 'bank', 'ids')
LIST_SECTIONS = ('emergency', 'family', 'education')
#: Required for every company until HR says otherwise; the SSF number only for staff in the SSF regime.
DEFAULT_FIELDS = ('dob', 'gender', 'address', 'emergency', 'pan', 'ssf_id', 'citizenship', 'bank')
PHOTO_CODE = 'photo'
PHOTO_TITLE = 'Passport-size photo'
#: A passport photo is 35 x 45 mm: at least 350 x 450 pixels, and that shape within 5%.
PHOTO_MIN = (350, 450)
PHOTO_RATIO, PHOTO_TOLERANCE = 35 / 45, 0.05
#: An item's state: on file, waiting for HR (a change request, or a document not yet verified), in this onboarding's
#: draft, excused by HR, or missing.
DONE, WAITING, DRAFT, WAIVED, MISSING = 'done', 'waiting', 'draft', 'waived', 'missing'
FILLED = (DONE, WAITING, DRAFT, WAIVED)


# ---------------------------------------------------------------- settings

class PolicyIn(serializers.Serializer):
    enabled = serializers.BooleanField(default=True)
    applyTo = serializers.ChoiceField(('new', 'everyone'), default='new')
    requiredFields = serializers.ListField(child=serializers.ChoiceField(FIELD_KEYS), max_length=len(FIELD_KEYS),
                                           default=lambda: list(DEFAULT_FIELDS))
    photoRequired = serializers.BooleanField(default=True)

    def validate_requiredFields(self, value):
        return list(dict.fromkeys(value))


class PolicyPutIn(PolicyIn):
    # The document categories every employee must have; kept on the categories (document_category.required).
    requiredDocumentCategoryIds = serializers.ListField(child=serializers.UUIDField(), max_length=100, required=False)


def policy(company_id: str) -> dict:
    """The company's onboarding settings; a stored value that no longer validates falls back to the defaults."""
    try:
        return plain(validate(PolicyIn, get_setting(company_id, POLICY_KEY) or {}))
    except ValidationError:
        return plain(validate(PolicyIn, {}))


#: Required until HR first saves the settings (document_category.required takes over from then on).
DEFAULT_DOCUMENTS = ('citizenship',)


def _categories(company_id: str) -> list[dict]:
    """The active document categories, `required` as onboarding reads it: the stored flag, and, while the company
    has never saved the onboarding settings, the default documents as well (read so, never written: 0077 changes no
    company's categories)."""
    cats = list(DocumentCategory.objects.for_company(company_id).filter(active=True)
                .order_by('sort_order', 'name').values('id', 'code', 'name', 'required', 'employee_can_upload', 'expiry_required'))
    if get_setting(company_id, POLICY_KEY) is None:
        cats = [{**c, 'required': c['required'] or c['code'] in DEFAULT_DOCUMENTS} for c in cats]
    return cats


def _documents_on(company_id: str) -> bool:
    from empora.features.service import feature_on
    return feature_on(company_id, 'documents')


def get_policy(user: AuthUser) -> dict:
    _require_hr(user)
    cid = company_id_of(user)
    cats = _categories(cid)
    return {'policy': {**policy(cid), 'requiredDocumentCategoryIds': [str(c['id']) for c in cats if c['required']]},
            'fields': [{'key': k, 'label': completeness.BY_KEY[k].label, 'step': SECTION_STEP[PROBES[k][0]]} for k in FIELD_KEYS],
            'categories': [{'id': str(c['id']), 'name': c['name'], 'code': c['code'], 'required': c['required'],
                            'employeeCanUpload': c['employee_can_upload']} for c in cats],
            'documentsOn': _documents_on(cid)}


def put_policy(user: AuthUser, body: dict) -> dict:
    """Save the settings. With "Everyone", the people who have a required item missing are asked at their next
    sign-in; nobody else is."""
    _require_hr(user)
    cid = company_id_of(user)
    b = plain(validate(PolicyPutIn, body))
    ids = b.pop('requiredDocumentCategoryIds', None)
    if ids is None and get_setting(cid, POLICY_KEY) is None:
        ids = [c['id'] for c in _categories(cid) if c['required']]     # the first save keeps what HR was shown
    before = policy(cid)
    with transaction.atomic():
        if ids is not None:
            ids = list(dict.fromkeys(str(x) for x in ids))
            cats = DocumentCategory.objects.for_company(cid)
            if cats.filter(pk__in=ids).count() != len(ids):
                raise BadRequestError('a chosen document type does not exist')
            cats.filter(pk__in=ids).update(required=True)
            cats.exclude(pk__in=ids).update(required=False)
        put_setting(cid, POLICY_KEY, b, updated_by=user.id)
        audit('update', 'company_setting', actor_id=user.id, row_id=cid, before={POLICY_KEY: before},
              after={POLICY_KEY: b, **({'requiredDocumentCategoryIds': ids} if ids is not None else {})})
        asked = _ask_everyone(cid, user.id) if b['enabled'] and b['applyTo'] == 'everyone' else 0
    return {**get_policy(user), 'asked': asked}


def _require_hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('only HR can manage onboarding')


# ---------------------------------------------------------------- what is required, and what is there

def _aad(company_id: str, employee_id: str) -> str:
    return f'employee_onboarding:{company_id}:{employee_id}'


def _draft(row) -> dict:
    if row is None or not row.draft_enc:
        return {}
    return json.loads(field_cipher().decrypt(bytes(row.draft_enc), _aad(str(row.company_id), str(row.employee_id))))


def _save_draft(row, draft: dict) -> None:
    blob = (field_cipher().encrypt(json.dumps(draft, ensure_ascii=False), _aad(str(row.company_id), str(row.employee_id)))
            if draft else None)
    EmployeeOnboarding.objects.for_company(row.company_id).filter(pk=row.pk).update(draft_enc=blob, updated_at=Now())


def _pending_values(company_id: str, employee_id: str) -> dict[str, dict]:
    """The employee's profile changes waiting for HR, by section."""
    from .change_requests import decrypt_payload, pending_requests
    rows = pending_requests(company_id).filter(employee_id=employee_id, section__in=STEP_SECTIONS)
    return {r['section']: decrypt_payload(r) for r in rows.values('section', 'payload_enc', 'company_id', 'employee_id')}


def _flags(company_id: str, employee_ids) -> dict[str, dict]:
    qs = completeness.annotate(Employee.objects.for_company(company_id).filter(pk__in=list(employee_ids)), company_id,
                               npt_today())
    return {str(x['id']): {**completeness.flags(x), 'regime': x['regime']}
            for x in qs.values('id', 'regime', *completeness.values())}


def _doc_states(company_id: str, employee_ids, category_ids) -> dict[tuple[str, str], str]:
    """(employee, category) -> done (verified) or waiting (not yet verified), from the current documents; a rejected
    one has to be uploaded again."""
    out: dict[tuple[str, str], str] = {}
    docs = (EmployeeDocument.objects.for_company(company_id)
            .filter(employee_id__in=list(employee_ids), category_id__in=list(category_ids), is_current=True,
                    deleted_at__isnull=True)
            .exclude(status=EmployeeDocument.Status.REJECTED).values('employee_id', 'category_id', 'status'))
    for d in docs:
        k = (str(d['employee_id']), str(d['category_id']))
        state = DONE if d['status'] == EmployeeDocument.Status.VERIFIED else WAITING
        if out.get(k) != DONE:
            out[k] = state
    return out


def _required(pol: dict, cats: list[dict], regime: str, documents_on: bool) -> list[dict]:
    """What this company requires of one employee: details, then documents, then the photo."""
    out = [{'key': k, 'kind': 'field', 'label': completeness.BY_KEY[k].label, 'step': SECTION_STEP[PROBES[k][0]],
            'section': PROBES[k][0]}
           for k in FIELD_KEYS if k in pol['requiredFields'] and (k != 'ssf_id' or regime == Employee.Regime.SSF)]
    if documents_on:
        out += [{'key': f"doc:{c['id']}", 'kind': 'document', 'label': c['name'], 'step': 'documents',
                 'categoryId': str(c['id'])}
                for c in cats if c['required'] and c['employee_can_upload'] and c['code'] != PHOTO_CODE]
    if pol['photoRequired']:
        out.append({'key': 'photo', 'kind': 'photo', 'label': PHOTO_TITLE, 'step': 'photo'})
    return out


def _items(company_id: str, employee_ids, rows: dict, pol: dict | None = None) -> dict[str, list[dict]]:
    """Each employee's required items with their state."""
    pol = pol or policy(company_id)
    cats = _categories(company_id)
    documents_on = _documents_on(company_id)
    photo_cat = next((c for c in cats if c['code'] == PHOTO_CODE), None)
    flags = _flags(company_id, employee_ids)
    cat_ids = [c['id'] for c in cats if c['required']] + ([photo_cat['id']] if photo_cat else [])
    docs = _doc_states(company_id, flags, cat_ids) if documents_on else {}
    out = {}
    for eid, f in flags.items():
        row = rows.get(eid)
        draft = _draft(row)
        waived = (row.waived if row else None) or {}
        pending = _pending_values(company_id, eid) if row else {}
        items = []
        for it in _required(pol, cats, f['regime'], documents_on):
            k = it['key']
            if it['kind'] == 'field':
                section, fills = PROBES[k]
                state = (DONE if f[k] else WAITING if section in pending and fills(pending[section])
                         else DRAFT if section in draft and fills(draft[section]) else MISSING)
            elif it['kind'] == 'document':
                state = docs.get((eid, it['categoryId']), MISSING)
            elif documents_on and photo_cat:
                state = docs.get((eid, str(photo_cat['id'])), MISSING)
            else:
                state = DONE if f['photo'] else MISSING
            if state == MISSING and k in waived:
                state = WAIVED
            items.append({**it, 'state': state})
        out[eid] = items
    return out


def missing_items(company_id: str, employee_id: str) -> list[dict]:
    """The required items one employee has not given yet (for HR's list and reminders)."""
    rows = {str(r.employee_id): r for r in EmployeeOnboarding.objects.for_company(company_id).filter(employee_id=employee_id)}
    return [i for i in _items(company_id, [employee_id], rows)[str(employee_id)] if i['state'] == MISSING]


def _row(company_id: str, employee_id: str, lock: bool = False):
    qs = EmployeeOnboarding.objects.for_company(company_id).filter(employee_id=employee_id)
    return (qs.select_for_update() if lock else qs).first()


def holds_notices(company_id: str, employee_id: str) -> bool:
    """Is this employee's onboarding pending (their uploads reach HR in one notice, when they submit)?"""
    return (EmployeeOnboarding.objects.for_company(company_id).filter(employee_id=employee_id, status=Status.PENDING).exists()
            and policy(company_id)['enabled'])


# ---------------------------------------------------------------- starting

def _linked(company_id: str):
    """Employees of the company with an active sign-in account."""
    home = AppUser.objects.home_of(company_id).filter(employee_id=OuterRef('pk'), status=AppUser.Status.ACTIVE)
    member = CompanyMembership.objects.for_company(company_id).filter(
        employee_id=OuterRef('pk'), status=CompanyMembership.Status.ACTIVE, user__status=AppUser.Status.ACTIVE)
    return (Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
            .filter(Exists(home) | Exists(member)))


def _open(company_id: str, employee_ids, actor_id: str | None, rows: dict, items: dict) -> list[str]:
    """Open (or reopen) the onboarding of the people with a required item missing; returns whom."""
    opened = []
    for eid in employee_ids:
        eid = str(eid)
        missing = [i['key'] for i in items.get(eid, []) if i['state'] == MISSING]
        if not missing:
            continue
        row = rows.get(eid)
        snapshot = [i['key'] for i in items[eid]]
        if row is None:
            row = EmployeeOnboarding.objects.create(company_id=company_id, employee_id=eid, required_snapshot=snapshot,
                                                    started_by_id=actor_id)
        elif row.status == Status.PENDING:
            continue
        else:
            EmployeeOnboarding.objects.for_company(row.company_id).filter(pk=row.pk).update(
                status=Status.PENDING, required_snapshot=snapshot, started_by_id=actor_id, started_at=Now(),
                submitted_at=None, completed_at=None, waived_by_id=None, waived_at=None, waive_reason=None,
                request_ids=[], updated_at=Now())
        audit('start', 'employee_onboarding', actor_id=actor_id, row_id=str(row.pk), after={'employeeId': eid, 'missing': missing})
        opened.append(eid)
    return opened


def start_for_new_account(company_id: str | None, employee_id: str | None, actor_id: str | None) -> bool:
    """A sign-in account was made for an employee: with onboarding on, their first sign-in goes through it when
    something required is missing. Accounts without an employee record are never onboarded."""
    if not company_id or not employee_id or not policy(company_id)['enabled']:
        return False
    rows = {str(r.employee_id): r for r in EmployeeOnboarding.objects.for_company(company_id).filter(employee_id=employee_id)}
    if rows:
        return False
    return bool(_open(company_id, [employee_id], actor_id, rows, _items(company_id, [employee_id], rows)))


def _ask_everyone(company_id: str, actor_id: str) -> int:
    """"Everyone": each signed-up employee with a required item missing completes it at their next sign-in (a person
    HR excused stays excused)."""
    ids = [str(x) for x in _linked(company_id).values_list('pk', flat=True)]
    rows = {str(r.employee_id): r for r in EmployeeOnboarding.objects.for_company(company_id).filter(employee_id__in=ids)}
    ids = [e for e in ids if e not in rows or rows[e].status == Status.COMPLETE]
    return len(_open(company_id, ids, actor_id, rows, _items(company_id, ids, rows)))


# ---------------------------------------------------------------- the employee's steps

def _employee(user: AuthUser) -> tuple[str, str]:
    if not user.employee_id:
        raise ForbiddenError('only employees have an onboarding')
    return company_id_of(user), user.employee_id


def _masked(draft: dict) -> dict:
    """The draft as the steps show it: secret numbers masked (blank keeps them)."""
    return {s: {k: mask(v) if k in SECRET_FIELDS and isinstance(v, str) else v for k, v in value.items()}
            for s, value in draft.items()}


def state(user: AuthUser) -> dict:
    """GET /people/me/onboarding: what is required, what is there, the saved steps and the profile to start from. A
    pending onboarding with nothing left to give (HR filled it in meanwhile) completes here."""
    cid, eid = _employee(user)
    row = _row(cid, eid)
    if row is not None and row.status == Status.PENDING:
        items = _items(cid, [eid], {eid: row})[eid]
        if not row.draft_enc and all(i['state'] != MISSING for i in items):
            _finish(row, Status.COMPLETE, user.id)
            row = _row(cid, eid)
    items = _items(cid, [eid], {eid: row} if row else {})[eid]
    company = Company.objects.for_company(cid).values('name_en').first() or {}
    profile = get_setting(cid, 'company.profile') or {}
    cats = {str(c['id']): c for c in _categories(cid)}
    photo_cat = next((c for c in cats.values() if c['code'] == PHOTO_CODE), None)
    emp = Employee.objects.for_company(cid).filter(pk=eid).values('name_en', 'regime').first()
    return {
        'status': row.status if row else None,
        'company': {'name': profile.get('nameEn') or company.get('name_en'), 'logo': profile.get('logoDataUrl')},
        'employee': {'id': eid, 'name': emp['name_en'], 'regime': emp['regime']},
        'documentsOn': _documents_on(cid),
        'items': items,
        'documents': [{'categoryId': i['categoryId'], 'name': i['label'], 'state': i['state'],
                       'expiryRequired': cats[i['categoryId']]['expiry_required']} for i in items if i['kind'] == 'document'],
        'photoCategoryId': str(photo_cat['id']) if photo_cat else None,
        'draft': _masked(_draft(row)),
        'pendingSections': sorted(_pending_values(cid, eid)),
        'profile': read_profile(eid),
    }


def _ssf_digits(value: dict) -> None:
    ssf = value.get('ssfId')
    if isinstance(ssf, str) and ssf and not ssf.isdigit():
        raise BadRequestError('The SSF number has digits only.')


def save_step(user: AuthUser, section: str, body) -> dict:
    """PUT /people/me/onboarding/draft/<section>: keep a step's answers (checked as the profile form checks them) until
    the employee submits. Blank secret numbers keep the ones saved before."""
    cid, eid = _employee(user)
    if section not in STEP_SECTIONS:
        raise BadRequestError(f'unknown onboarding step {section}')
    section, value = parse_section(section, body)
    if section == 'ids':
        _ssf_digits(value)
        pan = value.get('pan')
        if isinstance(pan, str) and Employee.objects.for_company(cid).filter(
                pan_bidx__in=pan_index_candidates(pan)).exclude(pk=eid).exists():
            raise ConflictError('This PAN is already used by another employee.')
    with transaction.atomic():
        row = _row(cid, eid, lock=True)
        if row is None or row.status != Status.PENDING:
            raise ConflictError('your onboarding is not open')
        if section in _pending_values(cid, eid):
            raise ConflictError(f'Your change to {SECTION_LABEL[section].lower()} is already waiting for HR.')
        draft = _draft(row)
        draft[section] = value if section in LIST_SECTIONS else {**draft.get(section, {}), **value}
        _save_draft(row, draft)
    return state(user)


def save_photo(user: AuthUser, body: dict) -> dict:
    """POST /people/me/onboarding/photo {fileId}: the passport-size photo, checked for size and shape, kept as a
    Photograph document for HR and made the profile photo (a square from its top part)."""
    from empora.core.images import image_size, square_jpeg
    from empora.documents.services import add_document
    from empora.files.store import ParsedFile, read_file, save_file

    from .service import set_avatar
    cid, eid = _employee(user)
    file_id = str(plain(validate(_query('PhotoIn', {'fileId': serializers.UUIDField()}), body))['fileId'])
    row = _row(cid, eid)
    if row is None or row.status != Status.PENDING:
        raise ConflictError('your onboarding is not open')
    f = read_file(cid, file_id)
    if f['uploaded_by'] != user.id:
        raise ForbiddenError('You can only use a photo you uploaded.')
    size = image_size(f['data']) if f['mime'].startswith('image/') else None
    if not size:
        raise BadRequestError('Choose a photo (JPEG, PNG or WebP).')
    w, h = size
    if w < PHOTO_MIN[0] or h < PHOTO_MIN[1]:
        raise BadRequestError(f'The photo is too small ({w} x {h} pixels). Use one of at least {PHOTO_MIN[0]} x {PHOTO_MIN[1]}.')
    if abs(w / h - PHOTO_RATIO) > PHOTO_RATIO * PHOTO_TOLERANCE:
        raise BadRequestError('A passport-size photo is 35 x 45: crop it to that shape.')
    photo_cat = DocumentCategory.objects.for_company(cid).filter(code=PHOTO_CODE, active=True).values_list('pk', flat=True).first()
    with transaction.atomic():
        if photo_cat and _documents_on(cid):
            current = (EmployeeDocument.objects.for_company(cid)
                       .filter(employee_id=eid, category_id=photo_cat, is_current=True, deleted_at__isnull=True)
                       .exclude(status=EmployeeDocument.Status.REJECTED).values_list('pk', flat=True).first())
            add_document(user, eid, {'categoryId': str(photo_cat), 'title': PHOTO_TITLE, 'fileId': file_id,
                                     **({'replacesId': str(current)} if current else {})})
        avatar = save_file(company_id=cid, purpose='avatar', filename='photo.jpg',
                           file=ParsedFile('image/jpeg', square_jpeg(f['data'], top=0.35)), uploaded_by=user.id)
        set_avatar(user, eid, avatar['id'])
    return state(user)


def _query(name: str, fields: dict):
    return type(name, (serializers.Serializer,), fields)


def submit(user: AuthUser) -> dict:
    """POST /people/me/onboarding/submit: every required item given (or waiting for HR), the draft becomes the profile
    change requests, HR gets one notice, and the employee reaches the app."""
    from empora.notifications.service import notify_role

    from .change_requests import create_change_request
    cid, eid = _employee(user)
    with transaction.atomic():
        row = _row(cid, eid, lock=True)
        if row is None or row.status != Status.PENDING:
            raise ConflictError('your onboarding is not open')
        items = _items(cid, [eid], {eid: row})[eid]
        missing = [i['label'] for i in items if i['state'] == MISSING]
        if missing:
            raise BadRequestError(f"Still missing: {', '.join(missing)}.")
        requests = []
        for section in STEP_SECTIONS:
            value = _draft(row).get(section)
            if not value:
                continue
            try:
                r = create_change_request(company_id=cid, employee_id=eid, requested_by=user.id, section=section,
                                          value=value, by_hr=False, quiet=True)
            except ConflictError as e:
                if str(e).startswith('nothing would change'):
                    continue
                raise
            audit('create', 'profile_change_request', actor_id=user.id, row_id=r['id'],
                  after={'section': section, 'fields': [x['label'] for x in r['summary'].get('changes') or []],
                         'onboarding': True})
            requests.append(r['id'])
        waiting = requests or any(i['state'] == WAITING for i in items)
        EmployeeOnboarding.objects.for_company(row.company_id).filter(pk=row.pk).update(request_ids=requests, submitted_at=Now(), updated_at=Now())
        _finish(row, Status.SUBMITTED if requests else Status.COMPLETE, user.id)
        _tick_lifecycle(cid, eid, user.id)
        name = Employee.objects.for_company(cid).filter(pk=eid).values_list('name_en', flat=True).first()
        notify_role(cid, 'hr', template='onboarding.submitted', title='Onboarding submitted',
                    body=f'{name} finished onboarding.' + (' Their details and documents wait for your approval.' if waiting else ''),
                    payload={'link': '/employees/onboarding?tab=self', 'employeeId': eid}, employee_id=eid)
    return {'status': Status.SUBMITTED if requests else Status.COMPLETE}


def _finish(row, status: str, actor_id: str | None) -> None:
    now = datetime.now(timezone.utc)
    fields = {'status': status, 'updated_at': now, 'draft_enc': None}
    if status == Status.COMPLETE:
        fields['completed_at'] = now
    EmployeeOnboarding.objects.for_company(row.company_id).filter(pk=row.pk).update(**fields)
    audit(status if status != Status.SUBMITTED else 'submit', 'employee_onboarding', actor_id=actor_id, row_id=str(row.pk),
          after={'employeeId': str(row.employee_id), 'status': status})


def _tick_lifecycle(company_id: str, employee_id: str, user_id: str) -> None:
    """The employee's own tasks on their onboarding checklist (complete the profile and bank details, upload the
    documents) are done by this; the case closes when nothing else is open."""
    from empora.db.models import LifecycleTask
    from empora.lifecycle.service import ONBOARDING, complete_case_if_done
    mine = [t for t in ONBOARDING if t[1] == 'employee' and t[4] in ('/me/profile', '/me/profile/documents')]
    tasks = (LifecycleTask.objects.for_company(company_id)
             .filter(employee_id=employee_id, case__kind='onboarding', case__status='active', status='open',
                     assignee_type='employee')
             .filter(Q(link__in=[t[4] for t in mine]) | Q(title__in=[t[0] for t in mine])))
    cases = set(tasks.values_list('case_id', flat=True))
    tasks.update(status='done', done_by_id=user_id, done_at=Now(), note='Done through self-onboarding')
    for case_id in cases:
        complete_case_if_done(str(case_id))


def request_settled(company_id: str, employee_id: str) -> None:
    """A profile change was decided or withdrawn: a submitted onboarding whose requests are all settled is complete,
    or pending again when something required is missing after all (a request turned down)."""
    row = (EmployeeOnboarding.objects.for_company(company_id).select_for_update()
           .filter(employee_id=employee_id, status=Status.SUBMITTED).first())
    if row is None or ProfileChangeRequest.objects.for_company(company_id).filter(
            pk__in=row.request_ids or [], status=ProfileChangeRequest.Status.PENDING).exists():
        return
    missing = [i for i in _items(company_id, [employee_id], {str(employee_id): row})[str(employee_id)] if i['state'] == MISSING]
    if missing:
        EmployeeOnboarding.objects.for_company(row.company_id).filter(pk=row.pk).update(status=Status.PENDING, updated_at=Now())
        audit('reopen', 'employee_onboarding', row_id=str(row.pk),
              after={'employeeId': str(employee_id), 'missing': [i['key'] for i in missing]})
    else:
        _finish(row, Status.COMPLETE, None)
