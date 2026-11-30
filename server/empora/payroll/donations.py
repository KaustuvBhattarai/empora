"""Donations (PP-20), as Rigo's Charity and Donation has it: each donation with its date, type, institution, amount and
receipt. HR records them (approved at once) or reviews the ones employees send; a run uses the approved ones in place
of the declared donation once the employee has any in the year:
- to a tax-exempt organisation (Sec 12): deducted up to the lower of 5% of the adjusted taxable income and the cap of
  the tax.deductions rule in force;
- to the Prime Minister's Disaster Relief Fund: deducted in full (Rigo's rule).
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, fiscal_year, fiscal_year_of
from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import IsoDateField, validate
from empora.db.models import DonationEntry, Employee

from .rules import resolve_rules
from .serializers import amount, fiscal_year as fy_field

KINDS = ('exempt_entity', 'pm_relief_fund')
KIND_LABEL = {'exempt_entity': 'Tax-exempt organisation', 'pm_relief_fund': 'PM Disaster Relief Fund'}
STATUSES = ('pending', 'approved', 'rejected')


class DonationIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    date = IsoDateField()
    kind = serializers.ChoiceField(KINDS)
    institution = serializers.CharField(max_length=200, trim_whitespace=True)
    amount = amount()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
    fileId = serializers.UUIDField(required=False, allow_null=True)

    def validate_amount(self, v):
        if D(v) <= 0:
            raise serializers.ValidationError('must be more than 0')
        return v


class DonationDecisionIn(serializers.Serializer):
    status = serializers.ChoiceField(('approved', 'rejected'))
    reviewNote = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs['status'] == 'rejected' and not (attrs.get('reviewNote') or '').strip():
            raise serializers.ValidationError({'reviewNote': 'say why the donation is rejected'})
        return attrs


class DonationQueryIn(serializers.Serializer):
    fy = fy_field()
    employeeId = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(STATUSES, required=False)


def _require(user: AuthUser) -> None:
    if not has_module(user, 'payroll'):
        raise ForbiddenError('requires the payroll module')


def _fy_of(date_ad: str) -> int:
    return fiscal_year_of(ad_to_bs(str(date_ad))).start_year


_FIELDS = ('id', 'employee_id', 'employee__emp_code', 'employee__name_en', 'fiscal_year_start', 'donation_date', 'kind',
           'institution', 'amount', 'note', 'file_id', 'status', 'created_at', 'reviewed_by__name', 'reviewed_at', 'review_note')


def _row(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r['employee__emp_code'], 'name': r['employee__name_en'],
            'fiscalYearStart': r['fiscal_year_start'], 'date': r['donation_date'].isoformat(), 'kind': r['kind'],
            'kindLabel': KIND_LABEL[r['kind']], 'institution': r['institution'], 'amount': to_fixed(r['amount'], 2), 'note': r['note'],
            'fileId': str(r['file_id']) if r['file_id'] else None, 'status': r['status'],
            'requestedAt': r['created_at'].isoformat(), 'reviewedBy': r['reviewed_by__name'],
            'reviewedAt': r['reviewed_at'].isoformat() if r['reviewed_at'] else None, 'reviewNote': r['review_note']}


def _list(qs, q: dict) -> list[dict]:
    qs = qs.filter(fiscal_year_start=q['fy'])
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    if q.get('status'):
        qs = qs.filter(status=q['status'])
    return [_row(r) for r in qs.order_by('employee__emp_code', 'donation_date', 'id').values(*_FIELDS)]


def limits(fy: int) -> dict:
    """The donation rule in force for the year, for the hints and the Add donation sheet."""
    rules, _ = resolve_rules(fiscal_year(fy).start_ad)
    d = rules.get('tax.deductions') or {}
    return {'donationCap': to_fixed(D(d.get('donationCap') or '100000'), 2), 'donationFraction': str(d.get('donationFraction') or '0.05'),
            'medicalCreditCap': to_fixed(D(d.get('medicalCreditCap') or '1500'), 2),
            'medicalCreditRate': str(d.get('medicalCreditRate') or '0.15')}


def list_donations(user: AuthUser, query: dict) -> dict:
    _require(user)
    q = validate(DonationQueryIn, query)
    cid = company_id_of(user)
    rows = _list(DonationEntry.objects.for_company(cid), q)
    approved = [r for r in rows if r['status'] == 'approved']
    return {'donations': rows, 'limits': limits(q['fy']),
            'approvedExempt': to_fixed(sum((D(r['amount']) for r in approved if r['kind'] == 'exempt_entity'), Decimal(0)), 2),
            'approvedPmFund': to_fixed(sum((D(r['amount']) for r in approved if r['kind'] == 'pm_relief_fund'), Decimal(0)), 2)}


def my_donations(user: AuthUser, query: dict) -> dict:
    if not user.employee_id:
        raise ForbiddenError('only employees record their own donations')
    q = validate(DonationQueryIn, query)
    rows = _list(DonationEntry.objects.for_company(company_id_of(user)).filter(employee_id=user.employee_id),
                 {**q, 'employeeId': None})
    return {'donations': rows, 'limits': limits(q['fy'])}


def _create(user: AuthUser, b: dict, employee_id: str, *, approved: bool) -> dict:
    from empora.files.store import attach_file
    cid = company_id_of(user)
    if not Employee.objects.for_company(cid).filter(pk=as_uuid(str(employee_id))).exists():
        raise NotFoundError('employee not found')
    row = DonationEntry.objects.create(
        company_id=cid, employee_id=employee_id, fiscal_year_start=_fy_of(b['date']), donation_date=b['date'], kind=b['kind'],
        institution=b['institution'].strip(), amount=b['amount'], note=(b.get('note') or '').strip() or None, file_id=b.get('fileId'),
        status='approved' if approved else 'pending', requested_by=user.id,
        **({'reviewed_by_id': user.id, 'reviewed_at': Now()} if approved else {}))
    if b.get('fileId'):
        attach_file(company_id=cid, file_id=str(b['fileId']), user_id=user.id, purpose='tax_proof', attached_to=f'donation:{row.id}')
    audit('create', 'donation_entry', actor_id=user.id, row_id=str(row.id),
          after={'employeeId': str(employee_id), 'kind': b['kind'], 'amount': str(b['amount']), 'status': row.status})
    return {'id': str(row.id), 'fiscalYearStart': row.fiscal_year_start, 'status': row.status}


@transaction.atomic
def add_donation(user: AuthUser, body: dict) -> dict:
    """HR's Add Donation: recorded as approved."""
    _require(user)
    b = validate(DonationIn, body)
    if not b.get('employeeId'):
        raise BadRequestError('employeeId required')
    return _create(user, b, str(b['employeeId']), approved=True)


@transaction.atomic
def request_donation(user: AuthUser, body: dict) -> dict:
    """An employee's own donation, for HR to review."""
    if not user.employee_id:
        raise ForbiddenError('only employees record their own donations')
    b = validate(DonationIn, body)
    if b.get('employeeId') and str(b['employeeId']) != str(user.employee_id):
        raise ForbiddenError('you can record only your own donations')
    return _create(user, b, str(user.employee_id), approved=False)


@transaction.atomic
def decide_donation(user: AuthUser, id_: str, body: dict) -> dict:
    _require(user)
    b = validate(DonationDecisionIn, body)
    cid = company_id_of(user)
    found = DonationEntry.objects.for_company(cid).select_for_update().filter(pk=as_uuid(id_))
    cur = found.values('employee_id', 'status').first()
    if not cur:
        raise NotFoundError('donation not found')
    if str(cur['employee_id']) == str(user.employee_id):
        raise ForbiddenError('you cannot review your own donation')
    if cur['status'] == b['status']:
        raise ConflictError(f"the donation is already {cur['status']}")
    found.update(status=b['status'], reviewed_by_id=user.id, reviewed_at=Now(), review_note=(b.get('reviewNote') or '').strip() or None)
    audit(b['status'], 'donation_entry', actor_id=user.id, row_id=str(id_), before={'status': cur['status']}, after=b)
    return {'ok': True}


def engine_declaration(company_id: str, employee_id: str, fy: int) -> dict:
    """What a run passes the engine once the employee has an approved donation in the year: the approved donations to
    tax-exempt organisations (capped by the engine) in place of the declared donation, and the PM Disaster Relief Fund
    ones (deducted in full). Empty otherwise (the declaration stands)."""
    r = (DonationEntry.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy, status='approved')
         .aggregate(n=Count('id'), exempt=Sum('amount', filter=Q(kind='exempt_entity')), pm=Sum('amount', filter=Q(kind='pm_relief_fund'))))
    if not r['n']:
        return {}
    out = {'donation': to_fixed(D(r['exempt'] or 0), 2)}
    if r['pm']:
        out['donationUncapped'] = to_fixed(D(r['pm']), 2)
    return out
