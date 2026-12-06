"""
The employee master beyond the basics, one schema per profile section (port of apps/api/src/modules/people/profile.ts).
Flat sections are partial (an omitted key is unchanged, null clears it); list sections (emergency, family, education,
experience) replace the whole list. ID numbers, PAN and the bank account are stored encrypted with the field cipher.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db.models.functions import Now

from empora.core.blind_index import pan_index, pan_index_candidates
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, NotFoundError, ValidationError
from empora.core.validation import validate
from empora.db.models import (Employee, EmployeeBackground, EmployeeDocument, EmployeeEducation, EmployeeEmergencyContact,
                              EmployeeExperience, EmployeeFamily, EmployeeReference)

from .history import record_field_changes
from .serializers import EDUCATION_LEVELS, FAMILY_RELATIONS, MASKED, SECTION_SERIALIZERS, VEHICLE_CATEGORIES  # noqa: F401

BLOOD_GROUPS = tuple(Employee.BloodGroup.values)

# "Left out" in a section value (the stored value is kept), as opposed to None (cleared).
MISSING: Any = type('Missing', (), {'__repr__': lambda s: 'MISSING', '__bool__': lambda s: False})()

SECTIONS = tuple(SECTION_SERIALIZERS)
SECTION_LABEL = {
    'personal': 'Personal details', 'contact': 'Contact and address', 'bank': 'Bank account', 'ids': 'ID documents',
    'emergency': 'Emergency contacts', 'family': 'Family and nominees', 'education': 'Education',
    'experience': 'Previous employment', 'skills': 'Skills and languages', 'tax': 'Income tax',
    'retirement': 'Retirement fund', 'health': 'Health', 'ethnicity': 'Ethnicity',
    # Rigo's other Education & Training records (CH-11).
    'references': 'References', 'seminars': 'Seminars', 'publications': 'Publications', 'activities': 'Extra activities',
    'awards': 'Awards',
    # HR-raised maker-checker requests about pay and employment (change_requests.HR_ONLY_SECTIONS), not profile sections.
    'salary': 'Salary', 'career': 'Job and status', 'exit': 'Exit', 'disciplinary': 'Disciplinary decision',
    'calibration': 'Calibration override', 'reporting': 'Reporting lines',
}
# Rigo's names for the employee's income tax (Accounts & Tax).
TAX_MODE_LABEL = {'slab': 'Tax slabs', 'flat': 'Fixed flat tax rate', 'none': 'Do not calculate tax'}
# Sections whose direct edits by HR need a second HR's approval when people.policy.makerChecker is on.
SENSITIVE_SECTIONS = ('bank', 'ids', 'tax', 'retirement')
# Rigo's PF Deduction Options.
PF_METHOD_LABEL = {'default': 'Default PF', 'fixed': 'Fixed amount', 'percent': 'Fixed percentage'}
# Sections only HR sees and edits (CH-10): not shown to the employee or their manager, not requested from My profile.
HR_ONLY_PROFILE_SECTIONS = ('health', 'ethnicity')


def _plain(v: Any) -> Any:
    """Validated data as plain dicts and lists (what the TS code stores as JSON)."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def parse_section(section: str, value: Any) -> tuple[str, dict]:
    if section not in SECTION_SERIALIZERS:
        raise NotFoundError(f'unknown profile section {section}')
    if value is None or value is MISSING:
        raise ValidationError([{'path': '', 'message': 'Required'}])
    return section, _plain(validate(SECTION_SERIALIZERS[section], value))


# ---------------------------------------------------------------- reading

FIELD_LABEL = {
    'gender': 'Gender', 'dob': 'Date of birth', 'maritalStatus': 'Tax status', 'civilStatus': 'Marital status', 'bloodGroup': 'Blood group',
    'nationality': 'Nationality', 'personalEmail': 'Personal email', 'personalPhone': 'Personal phone', 'workPhone': 'Work phone',
    'permanentAddress': 'Permanent address', 'temporaryAddress': 'Current address', 'sameAddress': 'Current address same as permanent',
    'addressType': 'Current address type', 'geoLocation': 'Geo location', 'correspondence': 'Preferred address for correspondence',
    'height': 'Height', 'weightKg': 'Weight (kg)', 'birthmark': 'Birthmark', 'healthStatus': 'Health status',
    'healthCondition': 'Health condition', 'ongoingTreatment': 'Ongoing treatment', 'disability': 'Disability',
    'disabilityNote': 'Disability details', 'ethnicity': 'Ethnicity', 'bankCode': 'Bank', 'bankBranch': 'Bank branch', 'bankAccount': 'Bank account', 'pan': 'PAN',
    'citizenshipNo': 'Citizenship number', 'citizenshipDistrict': 'Citizenship issue district', 'citizenshipIssuedOn': 'Citizenship issue date',
    'passportNo': 'Passport number', 'passportExpiry': 'Passport expiry', 'licenceNo': 'Driving licence number',
    'licenceExpiry': 'Driving licence expiry', 'licenceCategory': 'Driving licence category', 'nationalId': 'National ID number',
    'ssfId': 'SSF ID', 'citId': 'CIT ID', 'pfId': 'PF number',
    'taxMode': 'Income tax', 'flatTaxRate': 'Flat tax rate',
    'ssfPayToEmployee': 'Pay SSF to employee', 'pfMethod': 'PF deduction', 'pfValue': 'PF amount or percentage',
    'pfBaseCodes': 'PF percentage of',
    'licenceIssuedOn': 'Driving licence issue date', 'licenceCategories': 'Driving licence vehicle categories',
    'passportIssuedOn': 'Passport issue date', 'passportIssueDistrict': 'Passport issue district',
    'citizenshipDocId': 'Citizenship scan', 'nationalIdDocId': 'National ID scan', 'licenceDocId': 'Driving licence scan',
    'passportDocId': 'Passport scan',
    'contacts': 'Emergency contacts', 'members': 'Family members', 'skills': 'Skills', 'languages': 'Languages',
}
LIST_LABEL = {'education': 'Education', 'experience': 'Previous employment', 'references': 'References',
              'seminars': 'Seminars', 'publications': 'Publications', 'activities': 'Extra activities', 'awards': 'Awards'}

# Background records kept in employee_background, one row each (CH-11): the section and the kind of its rows. Skills
# and languages are the two lists of the 'skills' section. References are a structured list of their own
# (EmployeeReference, RP-18), not a background record.
BACKGROUND_SECTIONS = {'seminars': 'seminar', 'publications': 'publication',
                       'activities': 'activity', 'awards': 'award'}
# Records that carry a file in Rigo: a skill and an award (education has its own column).
FILE_KINDS = ('skill', 'award')
# Uploads a record may carry: its own, or a proof uploaded with a change request, a certificate or a document.
RECORD_FILE_PURPOSES = ('profile_record', 'profile_change', 'training_certificate', 'employee_document')


# Each ID and the employee column of its scan (CH-12): citizenshipDocId -> citizenship_doc_id.
ID_SCANS = {'citizenship': 'citizenship', 'nationalId': 'national_id', 'licence': 'licence', 'passport': 'passport'}


def own_documents(employee_id: str, value: dict) -> None:
    """An ID's scan must be one of the person's own documents. Checked as the change is worked out, so a request
    with someone else's document is refused before anyone is asked to approve it. The callers have checked that the
    employee is in the active company, and the documents must be that employee's."""
    doc_ids = [value[f'{k}DocId'] for k in ID_SCANS if value.get(f'{k}DocId') not in (None, MISSING)]
    if not doc_ids:
        return
    found = set(str(x) for x in EmployeeDocument.objects.filter(
        pk__in=doc_ids, employee_id=employee_id, deleted_at__isnull=True).values_list('id', flat=True))
    if any(str(x) not in found for x in doc_ids):
        raise BadRequestError("the scan is not one of this person's documents")


def sync_id_scans(company_id: str, employee_id: str) -> None:
    """The licence and passport scans carry the expiry date of the ID, so the document expiry list covers them."""
    from empora.documents.licences import sync_document_expiry
    e = (Employee.objects.for_company(company_id).filter(pk=employee_id)
         .values('licence_doc_id', 'licence_expiry', 'passport_doc_id', 'passport_expiry').first()) or {}
    for doc, expiry in (('licence_doc_id', 'licence_expiry'), ('passport_doc_id', 'passport_expiry')):
        if e.get(doc) and e.get(expiry):
            sync_document_expiry(company_id, str(e[doc]), e[expiry])


def record_target(employee_id: str) -> str:
    """What a record's file is attached to (one target for every record of the person, as rows are rewritten)."""
    return f'employee_record:{employee_id}'


def _background(employee_id: str, kind: str) -> list[dict]:
    rows = EmployeeBackground.objects.filter(employee_id=employee_id, kind=kind).order_by('sort').values('details', 'file_id')
    out = []
    for r in rows:
        item = dict(r['details'] or {})
        if kind in FILE_KINDS:
            item['fileId'] = str(r['file_id']) if r['file_id'] else None
        out.append(item)
    return out


def field_label(f: str, section: str | None = None) -> str:
    if f == 'items' and section in LIST_LABEL:
        return LIST_LABEL[section]
    return FIELD_LABEL.get(f, f)


# Encrypted ID numbers: column and AAD suffix. PAN and bank keep the AADs the employees module already uses.
SECRET_COLS = {
    'pan': ('pan_enc', 'pan'), 'bankAccount': ('bank_account_enc', 'bank'),
    'citizenshipNo': ('citizenship_no_enc', 'citizenship'), 'passportNo': ('passport_no_enc', 'passport'),
    'licenceNo': ('licence_no_enc', 'licence'), 'nationalId': ('national_id_enc', 'national_id'),
}
SECRET_FIELDS = tuple(SECRET_COLS)
# A family member's ID numbers (CH-10), encrypted the same way; members are rewritten on each save, so the AAD names
# the employee and the kind of number, not the row.
FAMILY_SECRET_COLS = {'citizenshipNo': ('citizenship_no_enc', 'family_citizenship'),
                      'nationalId': ('national_id_enc', 'family_national_id')}


def secret_aad(employee_id: str, f: str) -> str:
    return f'employee:{employee_id}:{SECRET_COLS[f][1]}'


def family_aad(employee_id: str, f: str) -> str:
    return f'employee:{employee_id}:{FAMILY_SECRET_COLS[f][1]}'


def mask(v: str | None) -> str | None:
    if not v:
        return None
    return '••••' if len(v) <= 4 else f'•••• {v[-4:]}'


def _iso(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


def js_num(v):
    """Number(v) of a numeric column: integral values as int, so JSON and text match the TS output."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    f = float(v) if isinstance(v, (Decimal, str)) else v
    if isinstance(f, float) and f.is_integer():
        return int(f)
    return f


_PROFILE_COLS = ('id', 'gender', 'dob', 'marital_status', 'blood_group', 'nationality', 'personal_email', 'personal_phone',
                 'work_phone', 'permanent_address', 'temporary_address', 'bank_code', 'bank_branch', 'bank_account_last4',
                 'ssf_id', 'cit_id', 'pf_id', 'citizenship_district', 'citizenship_issued_on', 'passport_expiry',
                 'licence_expiry', 'licence_category', 'skills', 'languages', 'pan_enc', 'bank_account_enc', 'citizenship_no_enc',
                 'passport_no_enc', 'licence_no_enc', 'national_id_enc', 'tax_mode', 'flat_tax_rate',
                 'ssf_pay_to_employee', 'pf_method', 'pf_value', 'pf_base_codes',
                 'civil_status', 'same_address', 'address_type',
                 'geo_location', 'correspondence_address', 'height', 'weight_kg', 'birthmark', 'health_status', 'health_condition',
                 'ongoing_treatment', 'disability', 'disability_note', 'ethnicity', 'citizenship_doc_id', 'national_id_doc_id',
                 'licence_doc_id', 'passport_doc_id', 'licence_issued_on', 'licence_categories', 'passport_issued_on',
                 'passport_issue_district')


def _load_emp(employee_id: str) -> dict:
    r = Employee.objects.filter(pk=employee_id).values(*_PROFILE_COLS).first()
    if not r:
        raise NotFoundError('employee not found')
    return r


def read_profile(employee_id: str, *, reveal: bool = False) -> dict:
    """The whole profile, section by section. Encrypted numbers are masked unless `reveal` (the caller audits that).
    Callers have already checked that the employee belongs to the active company."""
    employee_id = str(employee_id)
    e = _load_emp(employee_id)
    cipher = field_cipher()

    def secret(f: str) -> str | None:
        blob = e[SECRET_COLS[f][0]]
        if not blob:
            return None
        plain = cipher.decrypt(bytes(blob), secret_aad(employee_id, f))
        return plain if reveal else mask(plain)
    contacts = EmployeeEmergencyContact.objects.filter(employee_id=employee_id).order_by('sort', 'name').values(
        'name', 'relation', 'phone', 'alt_phone', 'address')
    family = EmployeeFamily.objects.filter(employee_id=employee_id).order_by('sort', 'name').values(
        'name', 'relation', 'dob', 'occupation', 'phone', 'is_dependent', 'is_nominee', 'nominee_share', 'nationality',
        'citizenship_no_enc', 'national_id_enc', 'insurance_eligible', 'note', 'nominee_address')

    def family_secret(m: dict, f: str) -> str | None:
        blob = m[FAMILY_SECRET_COLS[f][0]]
        if not blob:
            return None
        plain = cipher.decrypt(bytes(blob), family_aad(employee_id, f))
        return plain if reveal else mask(plain)
    education = EmployeeEducation.objects.filter(employee_id=employee_id).order_by('sort').values(
        'level', 'degree', 'field', 'institution', 'board', 'start_year', 'end_year', 'result', 'faculty', 'country',
        'passed_month', 'grade_type', 'major_subjects', 'file_id')
    experience = EmployeeExperience.objects.filter(employee_id=employee_id).order_by('sort').values(
        'organisation', 'designation', 'from_date', 'to_date', 'responsibilities', 'reason_for_leaving', 'place', 'country')
    references = EmployeeReference.objects.filter(employee_id=employee_id).order_by('sort', 'name').values(
        'name', 'organisation', 'position', 'phone', 'email')
    return {
        'personal': {'gender': e['gender'], 'dob': _iso(e['dob']), 'civilStatus': e['civil_status'], 'maritalStatus': e['marital_status'],
                     'bloodGroup': e['blood_group'], 'nationality': e['nationality']},
        'contact': {'personalEmail': e['personal_email'], 'personalPhone': e['personal_phone'], 'workPhone': e['work_phone'],
                    'permanentAddress': e['permanent_address'], 'temporaryAddress': e['temporary_address'],
                    'sameAddress': e['same_address'], 'addressType': e['address_type'], 'geoLocation': e['geo_location'],
                    'correspondence': e['correspondence_address']},
        'bank': {'bankCode': e['bank_code'], 'bankBranch': e['bank_branch'], 'bankAccount': secret('bankAccount')},
        'ids': {
            'pan': secret('pan'), 'citizenshipNo': secret('citizenshipNo'), 'citizenshipDistrict': e['citizenship_district'],
            'citizenshipIssuedOn': _iso(e['citizenship_issued_on']), 'passportNo': secret('passportNo'),
            'passportExpiry': _iso(e['passport_expiry']), 'licenceNo': secret('licenceNo'), 'licenceExpiry': _iso(e['licence_expiry']),
            'licenceCategory': e['licence_category'], 'nationalId': secret('nationalId'), 'ssfId': e['ssf_id'], 'citId': e['cit_id'], 'pfId': e['pf_id'],
            'licenceIssuedOn': _iso(e['licence_issued_on']), 'licenceCategories': list(e['licence_categories'] or []),
            'passportIssuedOn': _iso(e['passport_issued_on']), 'passportIssueDistrict': e['passport_issue_district'],
            **{f'{k}DocId': e[f'{c}_doc_id'] and str(e[f'{c}_doc_id']) for k, c in ID_SCANS.items()},
        },
        'emergency': {'contacts': [{'name': c['name'], 'relation': c['relation'], 'phone': c['phone'], 'altPhone': c['alt_phone'],
                                    'address': c['address']} for c in contacts]},
        'family': {'members': [{
            'name': m['name'], 'relation': m['relation'], 'dob': _iso(m['dob']), 'occupation': m['occupation'], 'phone': m['phone'],
            'isDependent': m['is_dependent'], 'isNominee': m['is_nominee'], 'nomineeShare': js_num(m['nominee_share']),
            'nationality': m['nationality'], 'citizenshipNo': family_secret(m, 'citizenshipNo'),
            'nationalId': family_secret(m, 'nationalId'), 'insuranceEligible': m['insurance_eligible'], 'note': m['note'],
            'nomineeAddress': m['nominee_address'],
        } for m in family]},
        'education': {'items': [{'level': x['level'], 'degree': x['degree'], 'field': x['field'], 'institution': x['institution'],
                                 'board': x['board'], 'startYear': x['start_year'], 'endYear': x['end_year'], 'result': x['result'],
                                 'faculty': x['faculty'], 'country': x['country'], 'passedMonth': x['passed_month'],
                                 'gradeType': x['grade_type'], 'majorSubjects': x['major_subjects'],
                                 'fileId': str(x['file_id']) if x['file_id'] else None}
                                for x in education]},
        'experience': {'items': [{'organisation': x['organisation'], 'designation': x['designation'], 'fromDate': _iso(x['from_date']),
                                  'toDate': _iso(x['to_date']), 'responsibilities': x['responsibilities'],
                                  'reasonForLeaving': x['reason_for_leaving'], 'place': x['place'], 'country': x['country']}
                                 for x in experience]},
        # Skills with their level and languages with their fluency (CH-11); employee.skills and .languages keep the names.
        'skills': {'skills': _background(employee_id, 'skill'), 'languages': _background(employee_id, 'language')},
        # References (RP-18), one structured row each; jobTitle is the stored position column.
        'references': {'items': [{'name': r['name'], 'organisation': r['organisation'], 'jobTitle': r['position'],
                                  'email': r['email'], 'phone': r['phone']} for r in references]},
        **{section: {'items': _background(employee_id, kind)} for section, kind in BACKGROUND_SECTIONS.items()},
        'health': {'height': e['height'], 'weightKg': js_num(e['weight_kg']), 'birthmark': e['birthmark'],
                   'healthStatus': e['health_status'], 'healthCondition': e['health_condition'],
                   'ongoingTreatment': e['ongoing_treatment'], 'disability': e['disability'], 'disabilityNote': e['disability_note']},
        'ethnicity': {'ethnicity': e['ethnicity']},
        'tax': {'taxMode': e['tax_mode'], 'flatTaxRate': None if e['flat_tax_rate'] is None else f"{e['flat_tax_rate']:.4f}"},
        'retirement': {'ssfPayToEmployee': e['ssf_pay_to_employee'], 'pfMethod': e['pf_method'],
                       'pfValue': None if e['pf_value'] is None else f"{e['pf_value']:.4f}",
                       'pfBaseCodes': list(e['pf_base_codes'] or ['BASIC'])},
    }


def hr_only_removed(profile: dict) -> dict:
    """The profile without the sections only HR sees."""
    return {k: v for k, v in profile.items() if k not in HR_ONLY_PROFILE_SECTIONS}


def _name_key(s) -> str:
    return ' '.join(str(s or '').lower().split())


def resolve_masked(employee_id: str, section: str, value: dict) -> dict:
    """A family list comes back with unchanged ID numbers masked ("•••• 1234"): put the stored numbers back, matching
    the member by relation and name, else by position. A masked number that matches nothing must be typed again."""
    if section != 'family' or not any(str(m.get(k) or '').startswith(MASKED) for m in value.get('members') or []
                                       for k in FAMILY_SECRET_COLS):
        return value
    current = read_profile(employee_id, reveal=True)['family']['members']
    by_key = {(c['relation'], _name_key(c['name'])): c for c in current}
    out = []
    for i, m in enumerate(value['members']):
        m = dict(m)
        for k in FAMILY_SECRET_COLS:
            v = m.get(k)
            if not (isinstance(v, str) and v.startswith(MASKED)):
                continue
            cands = [by_key.get((m['relation'], _name_key(m['name']))), current[i] if i < len(current) else None]
            hit = next((c[k] for c in cands if c and c.get(k) and mask(c[k]) == v), None)
            if hit is None:
                what = 'citizenship number' if k == 'citizenshipNo' else 'national ID number'
                raise ValidationError([{'path': f'members.{i}.{k}', 'message': f'Type the {what} of {m["name"]} again'}])
            m[k] = hit
        out.append(m)
    return {**value, 'members': out}


# ---------------------------------------------------------------- diffing

def _js(v) -> str:
    """String(v) in JavaScript for scalars."""
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float, Decimal)):
        n = js_num(v)
        return str(n)
    return str(v)


def display(field: str, v: Any) -> str | None:
    """A readable one-line form of any section value, for history and the approval inbox."""
    if v is None or v == '':
        return None
    if isinstance(v, (list, tuple)):
        if not v:
            return None
        if not isinstance(v[0], dict):
            return ', '.join(_js(x) for x in v)
        parts = []
        for o in v:
            head = next((_js(o[k]) for k in ('name', 'institution', 'organisation', 'organiser', 'language')
                         if o.get(k) is not None), '')
            tail = next((_js(o[k]) for k in ('relation', 'degree', 'level', 'designation', 'speaking', 'type', 'givenBy')
                         if o.get(k) is not None), '').replace('_', ' ')
            share = f", nominee {_js(o['nomineeShare'])}%" if o.get('isNominee') and o.get('nomineeShare') else ''
            parts.append(f'{head} ({tail}{share})' if tail else head)
        return '; '.join(parts)
    if isinstance(v, dict):
        a = v
        bits = [a.get('street'), a.get('street2'), f"Ward {_js(a['ward'])}" if a.get('ward') else None, a.get('municipality'),
                a.get('district'), a.get('province'), a.get('country')]
        return ', '.join(_js(x) for x in bits if x is not None and x != '') or None
    if field == 'taxMode':
        return TAX_MODE_LABEL.get(str(v), str(v))
    if field == 'pfMethod':
        return PF_METHOD_LABEL.get(str(v), str(v))
    if field == 'ssfPayToEmployee':
        return 'On' if v else 'Off'
    if field == 'pfValue':
        return None if v is None else f'{Decimal(str(v)).normalize():f}'
    if field == 'flatTaxRate':
        return f'{(Decimal(str(v)) * 100).normalize():f}%'
    if field.endswith('DocId'):
        return 'Attached'
    if field in ('gender', 'maritalStatus', 'civilStatus', 'healthStatus', 'addressType', 'correspondence'):
        s = str(v).replace('_', ' ')
        return s[:1].upper() + s[1:]
    return _js(v)


def normalise(v: Any) -> Any:
    if v is MISSING or v == '':
        return None
    if isinstance(v, (list, tuple)):
        return [normalise(x) for x in v]
    if isinstance(v, dict):
        items = [(k, normalise(x)) for k, x in v.items()]
        # An address with nothing in it is no address.
        return {k: x for k, x in sorted(items) if x is not None and x is not False} or None
    if isinstance(v, (Decimal, float)) and not isinstance(v, bool):
        return js_num(v)
    return v


def _same(a, b) -> bool:
    return json.dumps(normalise(a), ensure_ascii=False, default=str) == json.dumps(normalise(b), ensure_ascii=False, default=str)


def diff_section(employee_id: str, section: str, value: dict, *, reveal: bool = False) -> list[dict]:
    """Field-by-field differences between the stored section and a proposed value. Secret numbers are compared in
    clear and shown masked unless `reveal`."""
    value = resolve_masked(employee_id, section, value)
    if section == 'ids':
        own_documents(employee_id, value)
    current = read_profile(employee_id, reveal=True)[section]
    out = []
    for k, nxt in value.items():
        if nxt is MISSING:
            continue
        before = current.get(k)
        if _same(before, nxt):
            continue
        hide = k in SECRET_COLS and not reveal
        frm, to = display(k, before), display(k, nxt)
        out.append({'field': k, 'label': field_label(k, section), 'from': mask(frm) if hide else frm, 'to': mask(to) if hide else to})
    return out


# ---------------------------------------------------------------- writing

def _address(a: dict | None) -> dict | None:
    """A nominee's address as stored: the parts given, or nothing."""
    parts = {k: x for k, x in dict(a or {}).items() if x not in (None, '')}
    return parts or None


def apply_section(*, company_id: str, employee_id: str, section: str, value: dict, actor_id: str | None, source: str,
                  ref_id: str | None = None) -> list[dict]:
    """Write a validated section value and record field history. Call inside a transaction. Returns what changed."""
    employee_id = str(employee_id)
    value = resolve_masked(employee_id, section, value)
    changes = diff_section(employee_id, section, value)
    if not changes:
        return []
    v = value
    cipher = field_cipher()
    U = MISSING

    def g(k):
        return v.get(k, U)

    def set_(cols: dict) -> None:
        sets = {c: x for c, x in cols.items() if x is not U}
        if sets:
            Employee.objects.filter(pk=employee_id).update(**sets, updated_at=Now())

    def enc(f: str, plain):
        if plain is U:
            return U
        if plain is None:
            return None
        return cipher.encrypt(str(plain), secret_aad(employee_id, f))

    def fam_enc(f: str, plain):
        return cipher.encrypt(str(plain), family_aad(employee_id, f)) if plain else None

    def replace(model, items: list[dict], build) -> None:
        """List sections replace the whole list, keeping the posted order."""
        model.objects.filter(employee_id=employee_id).delete()
        model.objects.bulk_create([model(employee_id=employee_id, sort=i, **build(x)) for i, x in enumerate(items)])

    def replace_background(kind: str, items: list[dict]) -> None:
        """A background list (CH-11): its rows replaced, each record's fields in `details`, its file in file_id."""
        EmployeeBackground.objects.for_company(company_id).filter(employee_id=employee_id, kind=kind).delete()
        EmployeeBackground.objects.bulk_create([EmployeeBackground(
            employee_id=employee_id, kind=kind, sort=i, file_id=x.get('fileId'),
            details={k: (str(y) if isinstance(y, (date, Decimal)) else y) for k, y in x.items()
                     if k != 'fileId' and y is not None and y != ''}) for i, x in enumerate(items)])

    if section == 'personal':
        tax = g('maritalStatus')
        civil = g('civilStatus')
        if tax is U and civil and any(c['field'] == 'civilStatus' for c in changes):
            # A new marital status suggests the tax status when none is given: married files as a couple; single,
            # divorced and widowed as single (HR sets couple where the law allows it).
            was = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('marital_status', flat=True).first()
            tax = 'couple' if civil == 'married' else 'single'
            if tax != was:
                changes.append({'field': 'maritalStatus', 'label': field_label('maritalStatus'), 'from': display('maritalStatus', was),
                                'to': display('maritalStatus', tax)})
        set_({'gender': g('gender'), 'dob': g('dob'), 'marital_status': tax, 'civil_status': civil, 'blood_group': g('bloodGroup'),
              'nationality': g('nationality')})
    elif section == 'contact':
        geo = g('geoLocation')
        temp = g('temporaryAddress')
        if g('sameAddress') is True:
            perm = g('permanentAddress')
            temp = perm if perm is not U else (Employee.objects.for_company(company_id).filter(pk=employee_id)
                                               .values_list('permanent_address', flat=True).first())
        set_({'personal_email': g('personalEmail'), 'personal_phone': g('personalPhone'), 'work_phone': g('workPhone'),
              'permanent_address': g('permanentAddress'), 'temporary_address': temp, 'same_address': g('sameAddress'),
              'address_type': g('addressType'), 'geo_location': re.sub(r'\s+', '', geo) if isinstance(geo, str) else geo,
              'correspondence_address': g('correspondence')})
    elif section == 'health':
        set_({'height': g('height'), 'weight_kg': g('weightKg'), 'birthmark': g('birthmark'), 'health_status': g('healthStatus'),
              'health_condition': g('healthCondition'), 'ongoing_treatment': g('ongoingTreatment'), 'disability': g('disability'),
              'disability_note': g('disabilityNote')})
    elif section == 'ethnicity':
        set_({'ethnicity': g('ethnicity')})
    elif section == 'bank':
        acct = g('bankAccount')
        set_({'bank_code': g('bankCode'), 'bank_branch': g('bankBranch'), 'bank_account_enc': enc('bankAccount', acct),
              'bank_account_last4': U if acct is U else str(acct)[-4:]})
    elif section == 'ids':
        scans = {k: g(f'{k}DocId') for k in ID_SCANS if g(f'{k}DocId') is not U}
        pan = g('pan')
        if isinstance(pan, str):
            owner = (Employee.objects.for_company(company_id).filter(pan_bidx__in=pan_index_candidates(pan)).exclude(pk=employee_id)
                     .values_list('emp_code', flat=True).first())
            if owner:
                raise ConflictError(f'this PAN is already recorded for employee {owner}')
        set_({
            'pan_enc': enc('pan', pan), 'pan_bidx': U if pan is U else None if pan is None else pan_index(str(pan)),
            'citizenship_no_enc': enc('citizenshipNo', g('citizenshipNo')), 'citizenship_district': g('citizenshipDistrict'),
            'citizenship_issued_on': g('citizenshipIssuedOn'), 'passport_no_enc': enc('passportNo', g('passportNo')),
            'passport_expiry': g('passportExpiry'), 'licence_no_enc': enc('licenceNo', g('licenceNo')), 'licence_expiry': g('licenceExpiry'),
            'licence_category': g('licenceCategory'), 'national_id_enc': enc('nationalId', g('nationalId')), 'ssf_id': g('ssfId'), 'cit_id': g('citId'), 'pf_id': g('pfId'),
            'licence_issued_on': g('licenceIssuedOn'), 'passport_issued_on': g('passportIssuedOn'),
            'passport_issue_district': g('passportIssueDistrict'),
            'licence_categories': U if g('licenceCategories') is U else [c for c in VEHICLE_CATEGORIES if c in (g('licenceCategories') or [])],
            **{f'{c}_doc_id': scans[k] for k, c in ID_SCANS.items() if k in scans},
        })
        sync_id_scans(company_id, employee_id)
    elif section == 'emergency':
        replace(EmployeeEmergencyContact, v['contacts'], lambda c: {
            'name': c['name'], 'relation': c['relation'], 'phone': c['phone'], 'alt_phone': c.get('altPhone'), 'address': c.get('address')})
    elif section == 'family':
        replace(EmployeeFamily, v['members'], lambda m: {
            'name': m['name'], 'relation': m['relation'], 'dob': m.get('dob'), 'occupation': m.get('occupation'), 'phone': m.get('phone'),
            'is_dependent': m.get('isDependent', False), 'is_nominee': m.get('isNominee', False),
            'nominee_share': m.get('nomineeShare') if m.get('isNominee') else None, 'nationality': m.get('nationality'),
            'citizenship_no_enc': fam_enc('citizenshipNo', m.get('citizenshipNo')), 'national_id_enc': fam_enc('nationalId', m.get('nationalId')),
            'insurance_eligible': m.get('insuranceEligible', False), 'note': m.get('note'),
            'nominee_address': _address(m.get('nomineeAddress')) if m.get('isNominee') else None})
    elif section == 'education':
        attach_record_files(company_id, employee_id, v['items'], actor_id)
        replace(EmployeeEducation, v['items'], lambda x: {
            'level': x['level'], 'degree': x.get('degree'), 'field': x.get('field'), 'institution': x['institution'],
            'board': x.get('board'), 'start_year': x.get('startYear'), 'end_year': x.get('endYear'), 'result': x.get('result'),
            'faculty': x.get('faculty'), 'country': x.get('country'), 'passed_month': x.get('passedMonth'),
            'grade_type': x.get('gradeType'), 'major_subjects': x.get('majorSubjects'), 'file_id': x.get('fileId')})
    elif section == 'experience':
        replace(EmployeeExperience, v['items'], lambda x: {
            'organisation': x['organisation'], 'designation': x.get('designation'), 'from_date': x.get('fromDate'),
            'to_date': x.get('toDate'), 'responsibilities': x.get('responsibilities'), 'reason_for_leaving': x.get('reasonForLeaving'),
            'place': x.get('place'), 'country': x.get('country')})
    elif section == 'references':
        replace(EmployeeReference, v['items'], lambda x: {
            'name': x['name'], 'organisation': x.get('organisation'), 'position': x.get('jobTitle'),
            'phone': x.get('phone'), 'email': x.get('email')})
    elif section == 'skills':
        cols = {}
        if g('skills') is not U:
            attach_record_files(company_id, employee_id, v['skills'], actor_id)
            replace_background('skill', v['skills'])
            cols['skills'] = [x['name'] for x in v['skills']]
        if g('languages') is not U:
            replace_background('language', v['languages'])
            cols['languages'] = [x['language'] for x in v['languages']]
        set_(cols)
    elif section in BACKGROUND_SECTIONS:
        attach_record_files(company_id, employee_id, v['items'], actor_id)
        replace_background(BACKGROUND_SECTIONS[section], v['items'])
    elif section == 'tax':
        set_({'tax_mode': g('taxMode'), 'flat_tax_rate': g('flatTaxRate')})
    elif section == 'retirement':
        set_({'ssf_pay_to_employee': g('ssfPayToEmployee'), 'pf_method': g('pfMethod'), 'pf_value': g('pfValue'),
              'pf_base_codes': g('pfBaseCodes')})
    else:
        raise BadRequestError('unknown section')
    record_field_changes(company_id=company_id, employee_id=employee_id, changes=changes, source=source, ref_id=ref_id,
                         actor_id=actor_id)
    if section == 'bank':
        notify_bank_change(company_id, employee_id)
    return changes


def attach_record_files(company_id: str, employee_id: str, items: list[dict], actor_id: str | None) -> None:
    """The files named on records (education, skills, background): uploaded for a record by the person saving it or by
    the employee (whose change request HR is approving), and not attached elsewhere. Each is attached to the person's
    records, so it stays theirs as rows are rewritten."""
    from empora.db.models import StoredFile
    from empora.files.store import file_meta
    from empora.notifications.service import user_id_for_employee
    ids = {str(x['fileId']) for x in items if x.get('fileId')}
    if not ids:
        return
    target = record_target(employee_id)
    allowed = {str(u) for u in (actor_id, user_id_for_employee(employee_id)) if u}
    for fid in ids:
        meta = file_meta(company_id, fid)
        if not meta:
            raise BadRequestError('An attached file was not found. Upload it again.')
        if meta['attached_to'] == target:
            continue
        if meta['purpose'] not in RECORD_FILE_PURPOSES or meta['attached_to']:
            raise BadRequestError('An attached file was uploaded for something else. Upload it again.')
        if str(meta['uploaded_by']) not in allowed:
            raise BadRequestError('An attached file was uploaded by someone else. Upload it again.')
        StoredFile.objects.for_company(company_id).filter(pk=fid).update(attached_to=target, attached_at=Now())


def record_file_ids(company_id: str, employee_id: str) -> set[str]:
    """Every file a record of the person names (education, skills and background records)."""
    ids = set(EmployeeEducation.objects.for_company(company_id).filter(employee_id=employee_id, file_id__isnull=False)
              .values_list('file_id', flat=True))
    ids |= set(EmployeeBackground.objects.for_company(company_id).filter(employee_id=employee_id, file_id__isnull=False)
               .values_list('file_id', flat=True))
    return {str(i) for i in ids}


def notify_bank_change(company_id: str, employee_id: str) -> None:
    """Tell the employee (in the app and by e-mail) that the bank account their salary is paid to changed, so a change
    they did not ask for is noticed before payday (SEC-A-04)."""
    from empora.notifications.service import notify
    from .accounts import user_id_for_employee
    uid = user_id_for_employee(str(employee_id))
    if uid:
        notify(company_id=str(company_id), user_id=uid, employee_id=str(employee_id), template='people.bank_changed',
               title='Your bank details changed',
               body='The bank account your salary is paid to was changed. If you did not ask for this, tell HR straight away.',
               channels=('email',))
