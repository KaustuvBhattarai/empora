"""
Overtime types (AT-17), as Rigo's Payroll › Options › Overtime Types: a name (Rigo's "Overtime name"), a code, the
multiplier of the hourly wage it pays at, and the earning it posts to (Rigo's "Pay posting income head"). Active and
Archived, as Rigo's tabs; a type no request uses can be deleted.

A request or an HR assignment names its type (ot/services.py). The pay run pays the approved overtime of a day whose
request has a type at that type's multiplier on that type's earning (payroll/runs.py), and the overtime of a manual
attendance record (attendance_tools/manual_month.py) by its types too. Overtime with no type is paid as before.

Public interface: list_types(user, query), create_type(user, body), update_type(user, type_id, body),
archive_type(user, type_id, body), delete_type(user, type_id), types_by_id(company_id, ids), active_type(company_id, id),
tag_slips(company_id, employee_id, slips), typed_pay(company_id, minutes_by_type, hourly, components)
"""
from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, validate
from empora.db.models import OtRequest, OtType, SalaryComponent

CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,29}$')


class OtTypeIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    code = serializers.CharField(max_length=30, required=False, allow_blank=True)
    multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal('1.5'), max_value=Decimal('5'),
                                          coerce_to_string=False)
    componentCode = serializers.CharField(max_length=40)


class ArchiveIn(serializers.Serializer):
    archived = serializers.BooleanField()


class ListIn(serializers.Serializer):
    archived = serializers.BooleanField(required=False, default=False)


def _require_hr(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _out(r: dict, components: dict[str, str]) -> dict:
    return {'id': str(r['id']), 'code': r['code'], 'name': r['name'], 'multiplier': float(r['multiplier']),
            'componentCode': r['component_code'], 'componentName': components.get(r['component_code']),
            'active': r['active'], 'requests': r.get('n_requests', 0)}


def _components(company_id: str) -> dict[str, str]:
    """The earnings overtime may post to: OT itself, or an earning with no formula, not pro-rated by paid days and not
    statutory (the pay run adds the overtime as that line's amount, which a formula or proration would change)."""
    return dict(SalaryComponent.objects.for_company(company_id)
                .filter(Q(code='OT') | Q(formula__isnull=True) | Q(formula=''), type=SalaryComponent.Type.EARNING,
                        active=True, depends_on_payment_days=False, statutory=False)
                .values_list('code', 'name_en'))


def types_by_id(company_id: str, ids) -> dict[str, dict]:
    """Overtime types by id (archived ones too: a request keeps the type it was made with)."""
    ids = [str(i) for i in ids if i]
    if not ids:
        return {}
    return {str(r['id']): {'id': str(r['id']), 'code': r['code'], 'name': r['name'], 'multiplier': r['multiplier'],
                           'componentCode': r['component_code']}
            for r in OtType.objects.for_company(company_id).filter(pk__in=ids)
            .values('id', 'code', 'name', 'multiplier', 'component_code')}


def active_type(company_id: str, type_id) -> dict:
    """An active overtime type of the company, or 400."""
    t = (OtType.objects.for_company(company_id).filter(pk=parse_uuid(str(type_id)), active=True)
         .values('id', 'code', 'name', 'multiplier', 'component_code').first())
    if not t:
        raise BadRequestError('choose an active overtime type', {'fields': {'otTypeId': 'not an active overtime type'}})
    return t


def list_types(user: AuthUser, query: dict) -> dict:
    """GET /ot/types: everyone signed in sees the active types (to ask for overtime); HR also the archived ones, with
    the earnings they may post to."""
    company_id = company_id_of(user)
    q = validate(ListIn, query)
    hr = has_module(user, 'attendance')
    if q['archived'] and not hr:
        raise ForbiddenError('requires role hr or attendance_admin')
    components = _components(company_id)
    rows = (OtType.objects.for_company(company_id).filter(active=not q['archived'])
            .annotate(n_requests=Count('requests')).order_by('sort_order', 'name')
            .values('id', 'code', 'name', 'multiplier', 'component_code', 'active', 'n_requests'))
    out = {'types': [_out(r, components) for r in rows]}
    if hr:
        out['components'] = [{'code': c, 'name': n} for c, n in sorted(components.items(), key=lambda x: x[1])]
    return out


def _clean(company_id: str, b: dict) -> dict:
    code = (b.get('code') or re.sub(r'[^A-Z0-9]+', '_', b['name'].upper()).strip('_') or 'OT')[:30]
    if not code[0].isalpha():
        code = f'OT_{code}'[:30]
    if not CODE.match(code):
        raise BadRequestError('code: capital letters, digits and _ only, starting with a letter',
                              {'fields': {'code': 'capital letters, digits and _'}})
    if b['componentCode'] not in _components(company_id):
        raise BadRequestError('post to OT or an active earning with no formula that is not pro-rated by paid days',
                              {'fields': {'componentCode': 'not an earning overtime can post to'}})
    return {'code': code, 'name': b['name'].strip(), 'multiplier': b['multiplier'], 'component_code': b['componentCode']}


def _get(company_id: str, type_id: str):
    t = OtType.objects.for_company(company_id).select_for_update().filter(pk=parse_uuid(type_id)).first()
    if not t:
        raise NotFoundError('overtime type not found')
    return t


def _snapshot(t) -> dict:
    return {'code': t.code, 'name': t.name, 'multiplier': str(t.multiplier), 'componentCode': t.component_code,
            'active': t.active}


def create_type(user: AuthUser, body: dict) -> dict:
    """POST /ot/types (Add Overtime Type)."""
    company_id = _require_hr(user)
    v = _clean(company_id, validate(OtTypeIn, body))
    try:
        with transaction.atomic():
            t = OtType.objects.create(company_id=company_id, created_by_id=user.id, **v)
            audit('create', 'ot_type', actor_id=user.id, row_id=str(t.pk), after=_snapshot(t))
    except IntegrityError:
        raise ConflictError(f"an overtime type with code {v['code']} exists already") from None
    return {'id': str(t.pk)}


def update_type(user: AuthUser, type_id: str, body: dict) -> dict:
    """PUT /ot/types/<id>. A new multiplier or earning applies to overtime paid from then on."""
    company_id = _require_hr(user)
    v = _clean(company_id, validate(OtTypeIn, body))
    try:
        with transaction.atomic():
            t = _get(company_id, type_id)
            before = _snapshot(t)
            OtType.objects.for_company(company_id).filter(pk=t.pk).update(**v, updated_at=Now())
            t.refresh_from_db()
            audit('update', 'ot_type', actor_id=user.id, row_id=str(t.pk), before=before, after=_snapshot(t))
    except IntegrityError:
        raise ConflictError(f"an overtime type with code {v['code']} exists already") from None
    return {'ok': True}


def archive_type(user: AuthUser, type_id: str, body: dict) -> dict:
    """POST /ot/types/<id>/archive {archived}: Archive, or bring back. Archived types are not offered for new requests."""
    company_id = _require_hr(user)
    b = validate(ArchiveIn, body)
    with transaction.atomic():
        t = _get(company_id, type_id)
        if t.active == (not b['archived']):
            return {'ok': True}
        OtType.objects.for_company(company_id).filter(pk=t.pk).update(active=not b['archived'], updated_at=Now())
        audit('archive' if b['archived'] else 'restore', 'ot_type', actor_id=user.id, row_id=str(t.pk))
    return {'ok': True}


def delete_type(user: AuthUser, type_id: str) -> dict:
    """DELETE /ot/types/<id>: only a type no request uses (archive the others)."""
    company_id = _require_hr(user)
    with transaction.atomic():
        t = _get(company_id, type_id)
        if OtRequest.objects.for_company(company_id).filter(ot_type_id=t.pk).exists():
            raise ConflictError('requests use this overtime type; archive it instead')
        before = _snapshot(t)
        OtType.objects.for_company(company_id).filter(pk=t.pk).delete()
        audit('delete', 'ot_type', actor_id=user.id, row_id=str(type_id), before=before)
    return {'ok': True}


# ---------------------------------------------------------------- pay (payroll/runs.py)

def tag_slips(company_id: str, employee_id: str, slips: list[dict]) -> None:
    """Mark each overtime slip whose day has an approved request with a type: slip['otTypeId']. Typed overtime is paid
    at its type's multiplier on its type's earning (typed_pay), without the day-type multipliers or the night premium."""
    if not slips:
        return
    typed = {d.isoformat(): str(t) for d, t in OtRequest.objects.for_company(company_id)
             .filter(employee_id=employee_id, local_date__in=[date.fromisoformat(s['date']) for s in slips],
                     status=OtRequest.Status.APPROVED, ot_type__isnull=False)
             .values_list('local_date', 'ot_type_id')}
    for s in slips:
        if s['date'] in typed:
            s['otTypeId'] = typed[s['date']]
            s.pop('nightMin', None)
            s.pop('nightRate', None)


def _line(company_id: str, code: str) -> dict:
    """The payslip line of an earning overtime posts to that is not in the person's salary structure."""
    c = (SalaryComponent.objects.for_company(company_id).filter(code=code)
         .values('name_en', 'name_ne', 'taxable', 'rounding', 'sort_order').first()) or {}
    return {'code': code, 'type': 'earning', 'nameEn': c.get('name_en') or code, 'nameNe': c.get('name_ne'),
            'formula': None, 'condition': None, 'dependsOnPaymentDays': False, 'taxable': c.get('taxable', True),
            'statutory': False, 'rounding': c.get('rounding') or 'paisa', 'sortOrder': c.get('sort_order') or 0}


def typed_pay(company_id: str, minutes_by_type: dict[str, int], hourly: Decimal, components: list[dict]) -> dict | None:
    """
    Overtime paid by type (Rigo: approved overtime is paid by its overtime type): for each type, its hours times the
    hourly wage times its multiplier, on its earning. Returns {'inputs' (one-time amounts by earning), 'components'
    (the structure plus a line per earning it lacks), 'explain', 'codesAdded', 'detail'}, or None when nothing is due.
    """
    types = types_by_id(company_id, [t for t, m in minutes_by_type.items() if m > 0])
    totals: dict[str, Decimal] = {}
    explain, detail = [], []
    for tid, minutes in minutes_by_type.items():
        t = types.get(str(tid))
        if not t or minutes <= 0:
            continue
        hours = (Decimal(minutes) / 60).quantize(Decimal('0.01'), ROUND_HALF_UP)
        mult = Decimal(t['multiplier'])
        amount = (hours * hourly * mult).quantize(Decimal('0.01'), ROUND_HALF_UP)
        code = t['componentCode']
        totals[code] = totals.get(code, Decimal(0)) + amount
        explain.append({'code': code, 'text': f"{t['name']}: {hours} h × hourly wage {hourly.quantize(Decimal('0.01'))} "
                                              f'× {mult.normalize()} = {amount} (overtime type, Labour Act Sec 31(1))'})
        detail.append({'otTypeId': str(tid), 'name': t['name'], 'code': code, 'minutes': int(minutes),
                       'multiplier': str(mult), 'amount': str(amount)})
    if not totals:
        return None
    have = {c['code'] for c in components}
    added = [code for code in totals if code not in have]
    return {'inputs': [{'code': code, 'amount': str(v), 'note': 'overtime types'} for code, v in totals.items()],
            'components': [*components, *(_line(company_id, code) for code in added)], 'explain': explain,
            'codesAdded': added, 'detail': detail}
