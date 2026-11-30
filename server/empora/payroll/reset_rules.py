"""
Reset income on transfer (docs/rigo-parity/08-payroll-setup.md PS-26), as Rigo's Reset Income Rule: for the event Branch
Transfer, the incomes chosen are stopped when an employee moves to another branch. The transfer sends one request
("Send Request") that stops every listed head the person is paid, from the month of the transfer; nothing changes until
another HR user approves it (people change request, section salary, the same approval as a PS-8 disable).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import PayResetRule, SalaryComponent

from . import pay_heads
from .serializers import text

Event = PayResetRule.Event


class RuleIn(serializers.Serializer):
    event = serializers.ChoiceField(tuple(Event.values))
    codes = serializers.ListField(child=text(min=1, max=60), max_length=100)


class RulesIn(serializers.Serializer):
    rules = RuleIn(many=True, max_length=10)


def _heads(cid: str) -> list[dict]:
    return [{'code': c['code'], 'name': c['name_en']} for c in
            SalaryComponent.objects.for_company(cid).filter(type=SalaryComponent.Type.EARNING, active=True).exclude(code='BASIC')
            .order_by('sort_order', 'code').values('code', 'name_en')]


def _rules(cid: str) -> list[dict]:
    have = dict(PayResetRule.objects.for_company(cid).values_list('event', 'codes'))
    return [{'event': e.value, 'label': e.label, 'codes': list(have.get(e.value) or [])} for e in Event]


def get_rules(user: AuthUser) -> dict:
    """GET /payroll/reset-rules: the rule per event, and the incomes to choose from."""
    pay_heads._require(user)
    cid = company_id_of(user)
    return {'rules': _rules(cid), 'heads': _heads(cid)}


@transaction.atomic
def put_rules(user: AuthUser, body: dict) -> dict:
    """PUT /payroll/reset-rules {rules: [{event, codes}]}."""
    pay_heads._require(user)
    b = plain(validate(RulesIn, body))
    cid = company_id_of(user)
    allowed = {h['code'] for h in _heads(cid)}
    before = _rules(cid)
    for r in b['rules']:
        codes = list(dict.fromkeys(r['codes']))
        bad = [c for c in codes if c not in allowed]
        if bad:
            raise BadRequestError(f"not incomes that can be reset: {', '.join(bad)}")
        if not PayResetRule.objects.for_company(cid).filter(event=r['event']).update(codes=codes, updated_by_id=user.id, updated_at=Now()):
            PayResetRule.objects.create(company_id=cid, event=r['event'], codes=codes, updated_by_id=user.id)
    after = _rules(cid)
    audit('update', 'pay_reset_rule', actor_id=user.id, row_id=cid, before=before, after=after)
    return {'rules': after}


def on_branch_transfer(*, company_id: str, employee_id: str, effective: date, actor_id: str | None, event_id: str | None) -> dict:
    """A career event moved the employee to another branch: send the request that stops the rule's heads from the
    transfer month. Heads the person is not paid then are left out. When the request cannot be sent (another pay
    change is already waiting, or nobody else can approve) the transfer still stands and the audit log says why."""
    from empora.people.change_requests import create_change_request
    codes = list(PayResetRule.objects.for_company(company_id).filter(event=Event.BRANCH_TRANSFER)
                 .values_list('codes', flat=True).first() or [])
    if not codes:
        return {'sent': False}
    bs = ad_to_bs(effective)
    ym = (bs.year, bs.month)
    note = 'Reset income rule: branch transfer'
    items, changes = [], []
    for code in codes:
        try:
            value, ch, _ = pay_heads.disable_value(company_id, employee_id, code, ym, None, note)
        except (BadRequestError, ConflictError, NotFoundError):
            continue
        if ch[0]['from'] is None or Decimal(ch[0]['from']) == 0:
            continue  # in the structure, but the person is paid nothing on it
        items.append(value)
        changes.extend(c for c in ch if c['field'] not in ('note', 'from') or c not in changes)
    if not items:
        return {'sent': False}
    if not actor_id:
        audit('reset_income_not_sent', 'employee', actor_id=None, row_id=str(employee_id),
              after={'codes': [i['code'] for i in items], 'reason': 'nobody recorded the transfer'})
        return {'sent': False, 'reason': 'nobody recorded the transfer'}
    value = {'op': 'reset', 'employeeId': str(employee_id), 'code': ','.join(i['code'] for i in items), 'items': items,
             'event': Event.BRANCH_TRANSFER.value, 'careerEventId': str(event_id) if event_id else None}
    try:
        with transaction.atomic():
            created = create_change_request(company_id=company_id, employee_id=str(employee_id), requested_by=actor_id, section='salary',
                                            value=value, reason=note, by_hr=True, changes=changes)
    except ConflictError as e:
        audit('reset_income_not_sent', 'employee', actor_id=actor_id, row_id=str(employee_id),
              after={'codes': value['code'], 'reason': str(e)})
        return {'sent': False, 'reason': str(e)}
    audit('create', 'profile_change_request', actor_id=actor_id, row_id=created['id'],
          after={'section': 'salary', 'employeeId': str(employee_id), 'op': 'reset', 'codes': value['code'], 'byHr': True})
    return {'sent': True, 'requestId': created['id']}
