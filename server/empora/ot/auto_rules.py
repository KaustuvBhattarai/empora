"""
Rigo's Automatic Overtime Rules (PS-18): on Regular days, Holidays and Festival holidays, the overtime type a day's
work becomes after so many hours. Used only while the company has Automatic Overtime on
(attendance.policy.automaticOvertime, Rigo's Allowance & Overtime › Automatic Overtime), which is off until HR turns
it on; no rule exists until HR adds one.

On such a day every minute worked after the rule's hours is overtime of its type, without a pre-approval (the engine:
DayContext.ot_after_min); the slip records the type (ot_slip.auto_ot_type_id) and is approved and paid as any slip, at
the type's rate on its earning (ot/types.py). A request with a type for the day comes first.

Kinds of day: a public holiday of a festival kind (national or community festival) is a Festival holiday when a
Festival holidays rule exists, else a Holiday; a weekly off is a Holiday (Rigo's weekly holiday); every other day is a
Regular day.

Public interface: rule_for_day(company_id, policy_raw, holiday, weekly_off, local_date), get_rules(user),
put_rules(user, body)
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.settings_store import get_setting, put_setting
from empora.core.validation import validate
from empora.db.models import Holiday, OtAutoRule, OtType

KINDS = tuple(OtAutoRule.DayKind.values)
FESTIVAL_KINDS = (Holiday.Kind.NATIONAL_FESTIVAL, Holiday.Kind.COMMUNITY)


class RuleIn(serializers.Serializer):
    dayKind = serializers.ChoiceField(KINDS)
    otTypeId = serializers.UUIDField()
    afterHours = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=24,
                                          coerce_to_string=False)


class RulesIn(serializers.Serializer):
    automaticOvertime = serializers.BooleanField()
    rules = RuleIn(many=True, max_length=len(KINDS))


def rule_for_day(company_id: str, policy_raw: dict | None, holiday: bool, weekly_off: bool,
                 local_date: str) -> tuple[int, str] | None:
    """(after_min, ot_type_id) of the rule for the day's kind, or None: the switch is off, or no rule for it."""
    if (policy_raw or {}).get('automaticOvertime') is not True:
        return None
    rules = {r['day_kind']: (r['after_min'], str(r['ot_type_id']))
             for r in OtAutoRule.objects.for_company(company_id).values('day_kind', 'after_min', 'ot_type_id')}
    if not rules:
        return None
    if holiday and 'festival' in rules and (
            Holiday.objects.for_company(company_id)
            .filter(local_date=date.fromisoformat(local_date), kind__in=FESTIVAL_KINDS)
            .exclude(status='cancelled').exists()):
        return rules['festival']
    return rules.get('holiday' if holiday or weekly_off else 'regular')


def _require_hr(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _rows(company_id: str) -> list[dict]:
    rows = (OtAutoRule.objects.for_company(company_id).order_by('day_kind')
            .values('day_kind', 'ot_type_id', 'ot_type__name', 'after_min'))
    order = {k: i for i, k in enumerate(KINDS)}
    return sorted(({'dayKind': r['day_kind'], 'otTypeId': str(r['ot_type_id']), 'otTypeName': r['ot_type__name'],
                    'afterHours': round(r['after_min'] / 60, 2)} for r in rows), key=lambda r: order[r['dayKind']])


def get_rules(user: AuthUser) -> dict:
    """GET /ot/auto-rules -> {automaticOvertime, rules: [{dayKind, otTypeId, otTypeName, afterHours}]}."""
    company_id = _require_hr(user)
    policy = get_setting(company_id, 'attendance.policy') or {}
    return {'automaticOvertime': policy.get('automaticOvertime') is True, 'rules': _rows(company_id)}


def _recompute_this_month(company_id: str) -> None:
    """Queue this BS month's days up to today of the active staff, so a changed rule reaches their overtime (days
    whose payroll is locked stay as they are)."""
    from engines.bs_calendar import ad_to_bs, bs_month_bounds

    from empora.attendance.service import date_range, enqueue_recompute
    from empora.core.clock import npt_today
    from empora.db.models import Employee
    today = npt_today()
    bs = ad_to_bs(today)
    days = date_range(bs_month_bounds(bs.year, bs.month)['startAd'], today.isoformat())
    people = Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE).values_list('pk', flat=True)
    enqueue_recompute([(str(e), d) for e in people for d in days], 'ot_auto_rule_changed')


def put_rules(user: AuthUser, body: dict) -> dict:
    """PUT /ot/auto-rules {automaticOvertime, rules}: the switch and one rule per kind of day (a kind left out has no
    rule). Audited; this month's days are recomputed."""
    company_id = _require_hr(user)
    b = validate(RulesIn, body)
    kinds = [r['dayKind'] for r in b['rules']]
    if len(set(kinds)) != len(kinds):
        raise BadRequestError('one rule for each kind of day', {'fields': {'rules': 'a kind of day twice'}})
    types = set(OtType.objects.for_company(company_id).filter(active=True, pk__in=[r['otTypeId'] for r in b['rules']])
                .values_list('pk', flat=True))
    bad = [r['dayKind'] for r in b['rules'] if r['otTypeId'] not in types]
    if bad:
        raise BadRequestError('choose an active overtime type', {'fields': {'rules': f'no active type for {bad[0]}'}})
    with transaction.atomic():
        before = {'automaticOvertime': (get_setting(company_id, 'attendance.policy') or {}).get('automaticOvertime') is True,
                  'rules': _rows(company_id)}
        # Only the switch changes: the rest of the stored policy, and its version, stay as they are (the switch is not
        # part of the version), so days no rule covers keep their inputs hash.
        stored = get_setting(company_id, 'attendance.policy') or {}
        put_setting(company_id, 'attendance.policy', {**stored, 'automaticOvertime': b['automaticOvertime']},
                    updated_by=user.id)
        OtAutoRule.objects.for_company(company_id).exclude(day_kind__in=kinds).delete()
        for r in b['rules']:
            after = int(round(r['afterHours'] * 60))
            OtAutoRule.objects.for_company(company_id).update_or_create(company_id=company_id, day_kind=r['dayKind'],
                                                defaults={'ot_type_id': r['otTypeId'], 'after_min': after, 'updated_at': Now()},
                                                create_defaults={'ot_type_id': r['otTypeId'], 'after_min': after,
                                                                 'created_by_id': user.id})
        after_rows = {'automaticOvertime': b['automaticOvertime'], 'rules': _rows(company_id)}
        audit('update', 'ot_auto_rule', actor_id=user.id, row_id=str(company_id), before=before, after=after_rows)
    if before != after_rows:
        _recompute_this_month(company_id)
    return after_rows
