"""
Professional licences (docs/rigo-parity CH-12; Rigo's Professional Licenses and Professional Licence Register).

The company keeps a list of licence types (Rigo's licence master). A person's licence has its type, number, issue
date, validity (years or months) and expiry; its scan is an employee document of the category professional_licence
whose expiry date is the licence's, so the document expiry list and its reminders cover licences without more code.
HR adds and edits licences; the person sees their own. As in Rigo, a licence needs its scan and an expiry date
(given, or worked out from how long it is valid for).
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import DocumentCategory, DocumentExpiryAlert, Employee, EmployeeDocument, EmployeeLicence, LicenceType

CATEGORY = 'professional_licence'


class LicenceTypeIn(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    active = serializers.BooleanField(required=False)


class LicenceIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    typeId = serializers.UUIDField()
    number = serializers.CharField(max_length=60)
    issuedOn = IsoDateField()
    validFor = serializers.IntegerField(min_value=1, max_value=100, required=False, allow_null=True)
    validUnit = serializers.ChoiceField(('year', 'month'), required=False, allow_null=True)
    expiresOn = IsoDateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=500, required=False, allow_null=True, allow_blank=True)
    fileId = serializers.UUIDField(required=False, allow_null=True)


class LicencesQuery(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    typeId = serializers.UUIDField(required=False)
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    expiring = serializers.IntegerField(min_value=0, max_value=3650, required=False)


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def add_period(start: date, n: int, unit: str) -> date:
    """`start` plus n years or months, less a day (a licence issued 1 Baishakh for a year ends the day before the next
    1 Baishakh's AD date), clamped to a shorter month."""
    months = n * 12 if unit == 'year' else n
    total = start.month - 1 + months
    y, m = start.year + total // 12, total % 12 + 1
    return date(y, m, min(start.day, calendar.monthrange(y, m)[1])) - timedelta(days=1)


def sync_document_expiry(company_id: str, doc_id: str | None, expiry: date | str | None) -> None:
    """Give a linked scan its ID's or licence's expiry date, so the document expiry list and its reminders follow the
    record; a changed date starts the 30, 7 and 0 day reminders afresh."""
    if not doc_id:
        return
    expiry = date.fromisoformat(expiry) if isinstance(expiry, str) else expiry
    qs = EmployeeDocument.objects.for_company(company_id).filter(pk=doc_id)
    qs = qs.filter(expiry_date__isnull=False) if expiry is None else qs.exclude(expiry_date=expiry)
    if qs.update(expiry_date=expiry):
        DocumentExpiryAlert.objects.for_company(company_id).filter(document_id=doc_id).delete()


# ---------------------------------------------------------------- licence types

def list_types(user: AuthUser) -> dict:
    company_id = company_id_of(user)
    rows = LicenceType.objects.for_company(company_id).order_by('-active', 'name').values('id', 'name', 'active')
    return {'types': [{**r, 'id': str(r['id'])} for r in rows]}


def save_type(user: AuthUser, body: dict, type_id: str | None = None) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    b = validate(LicenceTypeIn, body, partial=bool(type_id))
    name = b.get('name', '').strip() if 'name' in b else None
    if name == '':
        raise BadRequestError('name the licence')
    try:
        with transaction.atomic():
            if type_id:
                qs = LicenceType.objects.for_company(company_id).filter(pk=parse_uuid(str(type_id)))
                sets = {k: v for k, v in (('name', name), ('active', b.get('active'))) if v is not None}
                if not (qs.update(**sets) if sets else qs.exists()):
                    raise NotFoundError('licence type not found')
                row_id = str(type_id)
            else:
                row_id = str(LicenceType.objects.create(company_id=company_id, name=name).pk)
            audit('update' if type_id else 'create', 'licence_type', actor_id=user.id, row_id=row_id, after=b)
    except IntegrityError as e:
        raise ConflictError('a licence of that name is already on the list') from e
    return {'id': row_id}


# ---------------------------------------------------------------- licences

def _rows(company_id: str):
    return (EmployeeLicence.objects.for_company(company_id).filter(deleted_at__isnull=True)
            .values('id', 'employee_id', 'licence_type_id', 'number', 'issued_on', 'valid_for', 'valid_unit', 'expires_on',
                    'note', 'document_id', 'created_at', type_name=F('licence_type__name'),
                    employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                    file_id=F('document__file_id'), filename=F('document__file__filename')))


def _out(r: dict, today: date) -> dict:
    exp = r['expires_on']
    return {
        'id': str(r['id']), 'employeeId': str(r['employee_id']), 'employeeName': r['employee_name'], 'empCode': r['emp_code'],
        'typeId': str(r['licence_type_id']), 'typeName': r['type_name'], 'number': r['number'], 'issuedOn': r['issued_on'],
        'validFor': r['valid_for'], 'validUnit': r['valid_unit'], 'expiresOn': exp, 'note': r['note'],
        'documentId': r['document_id'] and str(r['document_id']), 'filename': r['filename'],
        'daysLeft': (exp - today).days if exp else None,
        'state': 'no_expiry' if not exp else 'expired' if exp < today else 'expiring' if (exp - today).days <= 30 else 'valid',
    }


def list_licences(user: AuthUser, query: dict | None = None) -> dict:
    """GET /documents/licences: HR's register (Rigo's Professional Licence Register); a person sees their own."""
    company_id = company_id_of(user)
    q = plain(validate(LicencesQuery, query or {}))
    rs = _rows(company_id)
    if not has_role(user, 'hr'):
        if not user.employee_id or (q.get('employeeId') and str(q['employeeId']) != user.employee_id):
            raise ForbiddenError('requires role hr')
        rs = rs.filter(employee_id=user.employee_id)
    elif q.get('employeeId'):
        rs = rs.filter(employee_id=q['employeeId'])
    if q.get('typeId'):
        rs = rs.filter(licence_type_id=q['typeId'])
    today = npt_today()
    if q.get('expiring') is not None:
        rs = rs.filter(expires_on__isnull=False, expires_on__lte=today + timedelta(days=q['expiring']))
    if q.get('q'):
        t = q['q'].strip()
        rs = rs.filter(Q(employee__name_en__icontains=t) | Q(employee__emp_code__icontains=t) | Q(number__icontains=t)
                       | Q(licence_type__name__icontains=t))
    rs = rs.order_by(F('expires_on').asc(nulls_last=True), 'employee__name_en')[:2000]
    return {'licences': [_out(r, today) for r in rs]}


def _checked(company_id: str, b: dict) -> tuple[LicenceType, date | None]:
    t = LicenceType.objects.for_company(company_id).filter(pk=b['typeId']).first()
    if not t:
        raise BadRequestError('choose a licence from the list')
    if not Employee.objects.for_company(company_id).filter(pk=b['employeeId']).exists():
        raise BadRequestError('employee does not exist in your company')
    issued = date.fromisoformat(b['issuedOn'])
    expires = date.fromisoformat(b['expiresOn']) if b.get('expiresOn') else None
    if not expires and b.get('validFor') and b.get('validUnit'):
        expires = add_period(issued, b['validFor'], b['validUnit'])
    if not expires:
        raise BadRequestError('give the expiry date or how long the licence is valid for')
    if expires and expires < issued:
        raise BadRequestError('the licence expires before it was issued')
    return t, expires


def _document(company_id: str, user: AuthUser, employee_id: str, title: str, file_id: str, expires: date | None,
              replaces: str | None) -> str:
    """The licence's scan as an employee document (category professional_licence), verified as HR adds it."""
    from empora.documents.services import add_document
    cat = DocumentCategory.objects.for_company(company_id).filter(code=CATEGORY).values_list('id', flat=True).first()
    if not cat:
        from empora.documents.letters import seed_document_defaults
        seed_document_defaults(company_id)
        cat = DocumentCategory.objects.for_company(company_id).filter(code=CATEGORY).values_list('id', flat=True).first()
    if not cat:
        cat = DocumentCategory.objects.create(company_id=company_id, code=CATEGORY, name='Professional licence',
                                              expiry_required=False).pk
    body = {'categoryId': str(cat), 'title': title[:200], 'fileId': str(file_id),
            **({'expiryDate': expires.isoformat()} if expires else {}), **({'replacesId': replaces} if replaces else {})}
    return add_document(user, employee_id, body)['id']


def create_licence(user: AuthUser, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(LicenceIn, body))
    t, expires = _checked(company_id, b)
    if not b.get('fileId'):
        raise BadRequestError('upload the licence')
    with transaction.atomic():
        doc_id = _document(company_id, user, str(b['employeeId']), f"{t.name} {b['number'].strip()}", b['fileId'], expires,
                           None)
        lic = EmployeeLicence.objects.create(
            company_id=company_id, employee_id=b['employeeId'], licence_type_id=t.pk, number=b['number'].strip(),
            issued_on=b['issuedOn'], valid_for=b.get('validFor'), valid_unit=b.get('validUnit') if b.get('validFor') else None,
            expires_on=expires, note=(b.get('note') or '').strip() or None, document_id=doc_id, created_by_id=user.id)
        audit('create', 'employee_licence', actor_id=user.id, row_id=str(lic.pk),
              after={'employeeId': str(b['employeeId']), 'type': t.name, 'expiresOn': expires and expires.isoformat()})
    return {'id': str(lic.pk)}


def update_licence(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /documents/licences/:id: the same fields; a new file replaces the scan (a new document version)."""
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(LicenceIn, body))
    t, expires = _checked(company_id, b)
    with transaction.atomic():
        lic = (EmployeeLicence.objects.for_company(company_id).select_for_update()
               .filter(pk=parse_uuid(str(id_)), deleted_at__isnull=True).first())
        if not lic or str(lic.employee_id) != str(b['employeeId']):
            raise NotFoundError('licence not found')
        doc_id = lic.document_id and str(lic.document_id)
        if b.get('fileId'):
            doc_id = _document(company_id, user, str(lic.employee_id), f"{t.name} {b['number'].strip()}", b['fileId'], expires,
                               doc_id)
        else:
            sync_document_expiry(company_id, doc_id, expires)
        EmployeeLicence.objects.for_company(company_id).filter(pk=lic.pk).update(
            licence_type_id=t.pk, number=b['number'].strip(), issued_on=b['issuedOn'], valid_for=b.get('validFor'),
            valid_unit=b.get('validUnit') if b.get('validFor') else None, expires_on=expires,
            note=(b.get('note') or '').strip() or None, document_id=doc_id)
        audit('update', 'employee_licence', actor_id=user.id, row_id=str(lic.pk),
              after={'type': t.name, 'expiresOn': expires and expires.isoformat()})
    return {'ok': True}


def delete_licence(user: AuthUser, id_: str) -> dict:
    """DELETE: the licence leaves the register (kept for the audit); its scan stays among the person's documents."""
    _hr(user)
    company_id = company_id_of(user)
    n = (EmployeeLicence.objects.for_company(company_id).filter(pk=parse_uuid(str(id_)), deleted_at__isnull=True)
         .update(deleted_at=Now()))
    if not n:
        raise NotFoundError('licence not found')
    audit('delete', 'employee_licence', actor_id=user.id, row_id=str(id_))
    return {'ok': True}
