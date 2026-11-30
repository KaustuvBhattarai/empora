"""
Overtime types (AT-17, PS-18), as Rigo's Payroll › Options › Overtime Types: a name (Rigo's "Overtime name"), a code,
the earning it posts to (Rigo's "Pay posting income head"), and Rigo's three sections:
- Calculation: a percentage of the hourly wage (rate_method 'multiplier', 150% = 1.5) or a fixed rate per hour;
- Constraints: the least and most minutes a day, minutes not counted before the office start and after the office end
  (when the request gives its start and end time), and whether it may be asked for on a leave day;
- Eligibility: levels (the employee's job level), positions (designations) and worker categories; empty = everyone.
Active and Archived, as Rigo's tabs; a type nothing uses can be deleted. With no constraints and no eligibility set, a
type works as it did before these sections (AT-17).

A request or an HR assignment names its type (ot/services.py), which check_request holds to the type's Eligibility and
Constraints. An automatic overtime rule (ot/auto_rules.py) gives a day's slip its type. The pay run pays the approved
overtime of a typed day at that type's rate on its earning (payroll/runs.py), and the overtime of a manual attendance
record (attendance_tools/manual_month.py) by its types too. Overtime with no type is paid as before.

Public interface: list_types(user, query), create_type(user, body), update_type(user, type_id, body),
archive_type(user, type_id, body), delete_type(user, type_id), types_by_id(company_id, ids), active_type(company_id, id),
person_on(company_id, employee_id, on), eligible(type, person), check_request(company_id, type, employee_id, local_date,
minutes, start, end), tag_slips(company_id, employee_id, slips),
typed_pay(company_id, minutes_by_type, hourly, components)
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
from empora.db.models import (Designation, Employee, EmployeeAssignment, OtAutoRule, OtRequest, OtSlip, OtType,
                              SalaryComponent, WorkerCategory)

from .serializers import StrictUUIDField

CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,29}$')
FIELDS = ('id', 'code', 'name', 'rate_method', 'multiplier', 'fixed_rate', 'component_code', 'min_day_min', 'max_day_min',
          'exclude_before_min', 'exclude_after_min', 'allow_on_leave', 'eligible_levels', 'eligible_designation_ids',
          'eligible_category_ids')


class OtTypeIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    code = serializers.CharField(max_length=30, required=False, allow_blank=True)
    componentCode = serializers.CharField(max_length=40)
    # Calculation
    rateMethod = serializers.ChoiceField(tuple(OtType.RateMethod.values), default='multiplier')
    multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal('1.5'), max_value=Decimal('5'),
                                          coerce_to_string=False, required=False, allow_null=True)
    fixedRate = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), coerce_to_string=False,
                                         required=False, allow_null=True)
    # Constraints
    minDayMin = serializers.IntegerField(min_value=0, max_value=1440, required=False, allow_null=True)
    maxDayMin = serializers.IntegerField(min_value=1, max_value=1440, required=False, allow_null=True)
    excludeBeforeMin = serializers.IntegerField(min_value=0, max_value=240, default=0)
    excludeAfterMin = serializers.IntegerField(min_value=0, max_value=240, default=0)
    allowOnLeave = serializers.BooleanField(default=True)
    # Eligibility
    eligibleLevels = serializers.ListField(child=serializers.CharField(max_length=80), max_length=100, default=list)
    eligibleDesignationIds = serializers.ListField(child=StrictUUIDField(), max_length=500, default=list)
    eligibleCategoryIds = serializers.ListField(child=StrictUUIDField(), max_length=100, default=list)

    def validate(self, attrs):
        if attrs['rateMethod'] == 'multiplier' and attrs.get('multiplier') is None:
            raise serializers.ValidationError({'multiplier': ['Required']})
        if attrs['rateMethod'] == 'fixed' and attrs.get('fixedRate') is None:
            raise serializers.ValidationError({'fixedRate': ['Required']})
        lo, hi = attrs.get('minDayMin'), attrs.get('maxDayMin')
        if lo is not None and hi is not None and lo > hi:
            raise serializers.ValidationError({'maxDayMin': ['must not be less than the minimum']})
        return attrs


class ArchiveIn(serializers.Serializer):
    archived = serializers.BooleanField()


class ListIn(serializers.Serializer):
    archived = serializers.BooleanField(required=False, default=False)
    employeeId = StrictUUIDField(required=False)


def _require_hr(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _num(x):
    return None if x is None else float(x)


def _out(r: dict, components: dict[str, str]) -> dict:
    return {'id': str(r['id']), 'code': r['code'], 'name': r['name'], 'rateMethod': r['rate_method'],
            'multiplier': _num(r['multiplier']), 'fixedRate': _num(r['fixed_rate']),
            'componentCode': r['component_code'], 'componentName': components.get(r['component_code']),
            'minDayMin': r['min_day_min'], 'maxDayMin': r['max_day_min'], 'excludeBeforeMin': r['exclude_before_min'],
            'excludeAfterMin': r['exclude_after_min'], 'allowOnLeave': r['allow_on_leave'],
            'eligibleLevels': list(r['eligible_levels']),
            'eligibleDesignationIds': [str(x) for x in r['eligible_designation_ids']],
            'eligibleCategoryIds': [str(x) for x in r['eligible_category_ids']],
            'active': r['active'], 'requests': r.get('n_requests', 0)}


def _components(company_id: str) -> dict[str, str]:
    """The earnings overtime may post to: OT itself, or an earning with no formula, not pro-rated by paid days and not
    statutory (the pay run adds the overtime as that line's amount, which a formula or proration would change)."""
    return dict(SalaryComponent.objects.for_company(company_id)
                .filter(Q(code='OT') | Q(formula__isnull=True) | Q(formula=''), type=SalaryComponent.Type.EARNING,
                        active=True, depends_on_payment_days=False, statutory=False)
                .values_list('code', 'name_en'))


def _pay_row(r: dict) -> dict:
    return {'id': str(r['id']), 'code': r['code'], 'name': r['name'], 'rateMethod': r['rate_method'],
            'multiplier': r['multiplier'], 'fixedRate': r['fixed_rate'], 'componentCode': r['component_code']}


def types_by_id(company_id: str, ids) -> dict[str, dict]:
    """Overtime types by id, with their rate (archived ones too: a request keeps the type it was made with)."""
    ids = [str(i) for i in ids if i]
    if not ids:
        return {}
    return {str(r['id']): _pay_row(r) for r in OtType.objects.for_company(company_id).filter(pk__in=ids).values(*FIELDS)}


def active_type(company_id: str, type_id) -> dict:
    """An active overtime type of the company (its columns), or 400."""
    t = OtType.objects.for_company(company_id).filter(pk=parse_uuid(str(type_id)), active=True).values(*FIELDS).first()
    if not t:
        raise BadRequestError('choose an active overtime type', {'fields': {'otTypeId': 'not an active overtime type'}})
    return t


# ---------------------------------------------------------------- Eligibility and Constraints

def person_on(company_id: str, employee_id: str, on: date) -> dict:
    emp = (Employee.objects.for_company(company_id).filter(pk=employee_id)
           .values('job_level', 'designation_ref_id').first()) or {}
    category = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id=employee_id, valid__contains=on)
                .values_list('worker_category_id', flat=True).first())
    return {'level': emp.get('job_level'), 'designation': emp.get('designation_ref_id'), 'category': category}


def eligible(t: dict, p: dict) -> bool:
    if t['eligible_levels'] and p['level'] not in t['eligible_levels']:
        return False
    if t['eligible_designation_ids'] and p['designation'] not in t['eligible_designation_ids']:
        return False
    return not t['eligible_category_ids'] or p['category'] in t['eligible_category_ids']


def _hhmm(t) -> int:
    t = str(t)
    return int(t[:2]) * 60 + int(t[3:5])


def _overlap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def counted_minutes(shift, start: str, end: str, before: int, after: int) -> int:
    """The minutes from start to end less those within `before` minutes ahead of the office start and `after` minutes
    past the office end (Rigo's "time excluded before and after office hours"). No shift: nothing is excluded."""
    s = _hhmm(start)
    span = (_hhmm(end) - s) % 1440
    if not shift or not (before or after):
        return span
    os_, oe = _hhmm(shift.start), _hhmm(shift.end)
    if oe <= os_:
        oe += 1440
    out = 0
    for k in (-1440, 0, 1440):
        out += _overlap(s, s + span, os_ - before + k, os_ + k) + _overlap(s, s + span, oe + k, oe + after + k)
    return max(0, span - out)


def check_request(company_id: str, t: dict, employee_id: str, local_date: str, minutes: int, start: str | None = None,
                  end: str | None = None) -> int:
    """Hold a request or an assignment to its type's Eligibility and Constraints; returns the minutes that count."""
    from empora.attendance import repo
    if not eligible(t, person_on(company_id, employee_id, date.fromisoformat(local_date))):
        raise BadRequestError(f"not eligible for {t['name']} (its levels, positions or worker categories)",
                              {'fields': {'otTypeId': 'not eligible for this overtime type'}})
    if not t['allow_on_leave'] and repo.approved_leave(employee_id, local_date).cover != 'none':
        raise BadRequestError(f"{t['name']} is not allowed on a leave day", {'fields': {'localDate': 'a leave day'}})
    if start and (t['exclude_before_min'] or t['exclude_after_min']):
        minutes = counted_minutes(repo.resolve_shift(employee_id, local_date) or repo.regular_shift(employee_id, local_date),
                                  start, end, t['exclude_before_min'], t['exclude_after_min'])
    if t['min_day_min'] is not None and minutes < t['min_day_min']:
        raise BadRequestError(f"{t['name']}: at least {t['min_day_min']} minutes a day",
                              {'fields': {'requestedMin': f"at least {t['min_day_min']} minutes"}})
    if t['max_day_min'] is not None and minutes > t['max_day_min']:
        raise BadRequestError(f"{t['name']}: at most {t['max_day_min']} minutes a day",
                              {'fields': {'requestedMin': f"at most {t['max_day_min']} minutes"}})
    if minutes <= 0:
        raise BadRequestError('no overtime minutes count between the start and the end',
                              {'fields': {'endTime': 'no minutes count'}})
    return minutes


# ---------------------------------------------------------------- the list and the form

def list_types(user: AuthUser, query: dict) -> dict:
    """GET /ot/types: everyone signed in sees the active types they (or, with employeeId, the person they ask for) are
    eligible for; HR also the archived ones and every type, with the earnings they may post to and the choices for
    Eligibility."""
    company_id = company_id_of(user)
    q = validate(ListIn, query)
    hr = has_module(user, 'attendance')
    if q['archived'] and not hr:
        raise ForbiddenError('requires role hr or attendance_admin')
    components = _components(company_id)
    rows = list(OtType.objects.for_company(company_id).filter(active=not q['archived'])
                .annotate(n_requests=Count('requests')).order_by('sort_order', 'name').values(*FIELDS, 'active', 'n_requests'))
    who = str(q['employeeId']) if q.get('employeeId') else (None if hr else user.employee_id)
    if who:
        if who != str(user.employee_id) and not hr:
            from empora.workflow.service import assert_manages
            assert_manages(user, who, 'attendance')
        from empora.core.clock import npt_today
        p = person_on(company_id, who, npt_today())
        rows = [r for r in rows if eligible(r, p)]
    out = {'types': [_out(r, components) for r in rows]}
    if hr:
        out['components'] = [{'code': c, 'name': n} for c, n in sorted(components.items(), key=lambda x: x[1])]
        out['levels'] = sorted({lv for lv in Employee.objects.for_company(company_id).exclude(job_level__isnull=True)
                               .exclude(job_level='').values_list('job_level', flat=True)})
        out['positions'] = [{'id': str(i), 'name': n} for i, n in Designation.objects.for_company(company_id)
                            .filter(active=True).order_by('name_en').values_list('id', 'name_en')]
        out['categories'] = [{'id': str(i), 'name': n} for i, n in WorkerCategory.objects.for_company(company_id)
                             .filter(active=True).order_by('name_en').values_list('id', 'name_en')]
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
    positions = set(Designation.objects.for_company(company_id).filter(pk__in=b['eligibleDesignationIds'])
                    .values_list('pk', flat=True))
    categories = set(WorkerCategory.objects.for_company(company_id).filter(pk__in=b['eligibleCategoryIds'])
                     .values_list('pk', flat=True))
    if len(positions) != len(set(b['eligibleDesignationIds'])):
        raise BadRequestError('unknown position', {'fields': {'eligibleDesignationIds': 'not a position of the company'}})
    if len(categories) != len(set(b['eligibleCategoryIds'])):
        raise BadRequestError('unknown worker category', {'fields': {'eligibleCategoryIds': 'not a category of the company'}})
    fixed = b['rateMethod'] == 'fixed'
    return {'code': code, 'name': b['name'].strip(), 'component_code': b['componentCode'], 'rate_method': b['rateMethod'],
            'multiplier': None if fixed else b['multiplier'], 'fixed_rate': b['fixedRate'] if fixed else None,
            'min_day_min': b.get('minDayMin'), 'max_day_min': b.get('maxDayMin'),
            'exclude_before_min': b['excludeBeforeMin'], 'exclude_after_min': b['excludeAfterMin'],
            'allow_on_leave': b['allowOnLeave'],
            'eligible_levels': sorted({x.strip() for x in b['eligibleLevels'] if x.strip()}),
            'eligible_designation_ids': sorted(positions, key=str), 'eligible_category_ids': sorted(categories, key=str)}


def _get(company_id: str, type_id: str):
    t = OtType.objects.for_company(company_id).select_for_update().filter(pk=parse_uuid(type_id)).first()
    if not t:
        raise NotFoundError('overtime type not found')
    return t


def _snapshot(t) -> dict:
    def s(x):
        return None if x is None else str(x)
    return {'code': t.code, 'name': t.name, 'rateMethod': t.rate_method, 'multiplier': s(t.multiplier),
            'fixedRate': s(t.fixed_rate), 'componentCode': t.component_code, 'minDayMin': t.min_day_min,
            'maxDayMin': t.max_day_min, 'excludeBeforeMin': t.exclude_before_min, 'excludeAfterMin': t.exclude_after_min,
            'allowOnLeave': t.allow_on_leave, 'eligibleLevels': list(t.eligible_levels),
            'eligibleDesignationIds': [str(x) for x in t.eligible_designation_ids],
            'eligibleCategoryIds': [str(x) for x in t.eligible_category_ids], 'active': t.active}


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
    """PUT /ot/types/<id>. A new rate or earning applies to overtime paid from then on; new constraints and
    eligibility to requests made from then on."""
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
    """POST /ot/types/<id>/archive {archived}: Archive, or bring back. Archived types are not offered for new requests,
    and an automatic overtime rule cannot use one."""
    company_id = _require_hr(user)
    b = validate(ArchiveIn, body)
    with transaction.atomic():
        t = _get(company_id, type_id)
        if t.active == (not b['archived']):
            return {'ok': True}
        if b['archived'] and OtAutoRule.objects.for_company(company_id).filter(ot_type_id=t.pk).exists():
            raise ConflictError('an automatic overtime rule uses this type; change the rule first')
        OtType.objects.for_company(company_id).filter(pk=t.pk).update(active=not b['archived'], updated_at=Now())
        audit('archive' if b['archived'] else 'restore', 'ot_type', actor_id=user.id, row_id=str(t.pk))
    return {'ok': True}


def delete_type(user: AuthUser, type_id: str) -> dict:
    """DELETE /ot/types/<id>: only a type no request, slip or automatic rule uses (archive the others)."""
    company_id = _require_hr(user)
    with transaction.atomic():
        t = _get(company_id, type_id)
        if (OtRequest.objects.for_company(company_id).filter(ot_type_id=t.pk).exists()
                or OtSlip.objects.for_company(company_id).filter(auto_ot_type_id=t.pk).exists()
                or OtAutoRule.objects.for_company(company_id).filter(ot_type_id=t.pk).exists()):
            raise ConflictError('requests, overtime or an automatic rule use this overtime type; archive it instead')
        before = _snapshot(t)
        OtType.objects.for_company(company_id).filter(pk=t.pk).delete()
        audit('delete', 'ot_type', actor_id=user.id, row_id=str(type_id), before=before)
    return {'ok': True}


# ---------------------------------------------------------------- pay (payroll/runs.py)

def tag_slips(company_id: str, employee_id: str, slips: list[dict]) -> None:
    """Mark each overtime slip whose day has a type: slip['otTypeId'], from the day's approved request with a type, else
    from the automatic overtime rule that found it. Typed overtime is paid at its type's rate on its type's earning
    (typed_pay), without the day-type multipliers or the night premium."""
    if not slips:
        return
    days = [date.fromisoformat(s['date']) for s in slips]
    typed = {d.isoformat(): str(t) for d, t in OtSlip.objects.for_company(company_id)
             .filter(employee_id=employee_id, local_date__in=days, auto_ot_type__isnull=False)
             .values_list('local_date', 'auto_ot_type_id')}
    typed.update({d.isoformat(): str(t) for d, t in OtRequest.objects.for_company(company_id)
                  .filter(employee_id=employee_id, local_date__in=days, status=OtRequest.Status.APPROVED,
                          ot_type__isnull=False)
                  .values_list('local_date', 'ot_type_id')})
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
    hourly wage times its multiplier, or its hours times its fixed rate per hour, on its earning. Returns {'inputs'
    (one-time amounts by earning), 'components' (the structure plus a line per earning it lacks), 'explain',
    'codesAdded', 'detail'}, or None when nothing is due.
    """
    types = types_by_id(company_id, [t for t, m in minutes_by_type.items() if m > 0])
    totals: dict[str, Decimal] = {}
    explain, detail = [], []
    for tid, minutes in minutes_by_type.items():
        t = types.get(str(tid))
        if not t or minutes <= 0:
            continue
        hours = (Decimal(minutes) / 60).quantize(Decimal('0.01'), ROUND_HALF_UP)
        code = t['componentCode']
        if t['rateMethod'] == 'fixed':
            rate = Decimal(t['fixedRate'])
            amount = (hours * rate).quantize(Decimal('0.01'), ROUND_HALF_UP)
            text = f"{t['name']}: {hours} h × fixed rate {rate} per hour = {amount} (overtime type)"
            item = {'fixedRate': str(rate), 'multiplier': None}
        else:
            mult = Decimal(t['multiplier'])
            amount = (hours * hourly * mult).quantize(Decimal('0.01'), ROUND_HALF_UP)
            text = (f"{t['name']}: {hours} h × hourly wage {hourly.quantize(Decimal('0.01'))} × {mult.normalize()} = "
                    f'{amount} (overtime type, Labour Act Sec 31(1))')
            item = {'multiplier': str(mult), 'fixedRate': None}
        totals[code] = totals.get(code, Decimal(0)) + amount
        explain.append({'code': code, 'text': text})
        detail.append({'otTypeId': str(tid), 'name': t['name'], 'code': code, 'minutes': int(minutes), **item,
                       'amount': str(amount)})
    if not totals:
        return None
    have = {c['code'] for c in components}
    added = [code for code in totals if code not in have]
    return {'inputs': [{'code': code, 'amount': str(v), 'note': 'overtime types'} for code, v in totals.items()],
            'components': [*components, *(_line(company_id, code) for code in added)], 'explain': explain,
            'codesAdded': added, 'detail': detail}
