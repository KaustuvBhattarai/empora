"""
Salary advance rule and employee advance request (docs/rigo-parity/08-payroll-setup.md PS-19), as Rigo's Salary Advance
Rule (Payroll › Options) and Advance Requests.

The rule names the advance head the advance is recovered on (a loan scheme, PS-10), the most repayment months, how many
months the start may be put off, the eligible salary heads, where service is counted from, and per worker category
(Rigo's Status) the minimum service months and the most % of the eligible salary. A category that is not listed, or has
0 %, cannot request.

An employee requests within the rule; the request goes through the approvals inbox (request type advance_request; no
approver is seeded, so a company without a flow gets the default chain), and approval creates the loan of the rule's
head with its schedule.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_DOWN, Decimal
from types import SimpleNamespace

from django.db import transaction
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (AdvanceRequest, Employee, EmployeeAssignment, LoanScheme, SalaryAdvanceRule, SalaryComponent,
                              WorkerCategory)

from . import loans as loan_service
from . import pay_heads
from .numbers import fx
from .serializers import amount, bs_month, text

OBJECT_TYPE = 'advance_request'
Status = AdvanceRequest.Status
ADVANCE_KINDS = (LoanScheme.Kind.ADVANCE, LoanScheme.Kind.GENERAL_ADVANCE)
# Rigo's form for a company that has not saved one: 6 repayment months, the start put off by up to 2 months, service
# from the date of joining, requests switched on, no category allowed yet (so nobody can request until HR sets a %).
DEFAULT_SCHEME_CODE = 'SALA'
# A company without its advance head (SALA or ADVAN) refuses an advance with this, never a server error.
NO_HEAD = 'Set up the advance head first'


class CategoryIn(serializers.Serializer):
    categoryId = serializers.UUIDField()
    minServiceMonths = serializers.IntegerField(min_value=0, max_value=600, default=0)
    maxPercent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0), max_value=Decimal(100))


class RuleIn(serializers.Serializer):
    schemeId = serializers.UUIDField(allow_null=True)
    maxInstallments = serializers.IntegerField(min_value=1, max_value=120)
    maxStartDeferral = serializers.IntegerField(min_value=0, max_value=12)
    baseCodes = serializers.ListField(child=text(min=1, max=60), max_length=100)
    serviceFrom = serializers.ChoiceField(tuple(SalaryAdvanceRule.ServiceFrom.values))
    requestsEnabled = serializers.BooleanField()
    categories = CategoryIn(many=True, max_length=200)


class RequestIn(serializers.Serializer):
    amount = amount()
    installments = serializers.IntegerField(min_value=1, max_value=120)
    startBsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    startBsMonth = bs_month()
    reason = text(trim=True, min=3, max=1000)


def _require(user: AuthUser) -> None:
    loan_service._require(user)


def _rule(cid: str) -> dict:
    r = (SalaryAdvanceRule.objects.for_company(cid)
         .values('scheme_id', 'max_installments', 'max_start_deferral', 'base_codes', 'service_from', 'requests_enabled',
                 'categories', 'updated_at').first())
    if r:
        return {'schemeId': str(r['scheme_id']) if r['scheme_id'] else None, 'maxInstallments': r['max_installments'],
                'maxStartDeferral': r['max_start_deferral'], 'baseCodes': list(r['base_codes'] or []),
                'serviceFrom': r['service_from'], 'requestsEnabled': r['requests_enabled'], 'categories': r['categories'] or [],
                'saved': True}
    scheme = (LoanScheme.objects.for_company(cid).filter(code=DEFAULT_SCHEME_CODE, kind__in=ADVANCE_KINDS)
              .values_list('id', flat=True).first())
    return {'schemeId': str(scheme) if scheme else None, 'maxInstallments': 6, 'maxStartDeferral': 2, 'baseCodes': ['BASIC'],
            'serviceFrom': SalaryAdvanceRule.ServiceFrom.JOIN, 'requestsEnabled': True, 'categories': [], 'saved': False}


def get_rule(user: AuthUser) -> dict:
    """GET /payroll/advance-rule: the rule, with the advance heads, income heads and statuses to choose from."""
    _require(user)
    cid = company_id_of(user)
    loan_service.ensure_loan_defaults(cid, user.id)
    schemes = list(LoanScheme.objects.for_company(cid).filter(kind__in=ADVANCE_KINDS).order_by('sort_order', 'name')
                   .values('id', 'code', 'name', 'active'))
    heads = list(SalaryComponent.objects.for_company(cid).filter(type=SalaryComponent.Type.EARNING, active=True)
                 .order_by('sort_order', 'code').values('code', 'name_en'))
    cats = list(WorkerCategory.objects.for_company(cid).filter(active=True).order_by('name_en').values('id', 'code', 'name_en'))
    return {'rule': _rule(cid),
            'schemes': [{'id': str(s['id']), 'code': s['code'], 'name': s['name'], 'active': s['active']} for s in schemes],
            'heads': [{'code': h['code'], 'name': h['name_en']} for h in heads],
            'categories': [{'id': str(c['id']), 'code': c['code'], 'name': c['name_en']} for c in cats]}


@transaction.atomic
def put_rule(user: AuthUser, body: dict) -> dict:
    """PUT /payroll/advance-rule: save the rule (Rigo's Save)."""
    _require(user)
    b = plain(validate(RuleIn, body))
    cid = company_id_of(user)
    if b['schemeId'] and not LoanScheme.objects.for_company(cid).filter(pk=b['schemeId'], kind__in=ADVANCE_KINDS).exists():
        raise BadRequestError('choose an advance head (Advance or General Advance)')
    if b['requestsEnabled'] and not b['schemeId'] and not LoanScheme.objects.for_company(cid).filter(kind__in=ADVANCE_KINDS).exists():
        raise ConflictError(NO_HEAD)
    if b['requestsEnabled'] and not b['schemeId']:
        raise BadRequestError('choose the advance head the advance is recovered on')
    codes = list(dict.fromkeys(b['baseCodes']))
    known = set(SalaryComponent.objects.for_company(cid).filter(type=SalaryComponent.Type.EARNING, code__in=codes)
                .values_list('code', flat=True))
    bad = [c for c in codes if c not in known]
    if bad:
        raise BadRequestError(f"not income heads of this company: {', '.join(bad)}")
    ids = [str(c['categoryId']) for c in b['categories']]
    if len(set(ids)) != len(ids):
        raise BadRequestError('a status is listed twice')
    if len(set(WorkerCategory.objects.for_company(cid).filter(pk__in=ids).values_list('id', flat=True))) != len(ids):
        raise BadRequestError('a status is not one of this company')
    cats = [{'categoryId': str(c['categoryId']), 'minServiceMonths': c['minServiceMonths'], 'maxPercent': fx(c['maxPercent'])}
            for c in b['categories']]
    before = _rule(cid)
    values = {'scheme_id': b['schemeId'], 'max_installments': b['maxInstallments'], 'max_start_deferral': b['maxStartDeferral'],
              'base_codes': codes, 'service_from': b['serviceFrom'], 'requests_enabled': b['requestsEnabled'], 'categories': cats,
              'updated_by_id': user.id, 'updated_at': Now()}
    if not SalaryAdvanceRule.objects.for_company(cid).filter(company_id=cid).update(**values):
        SalaryAdvanceRule.objects.create(company_id=cid, **values)
    after = _rule(cid)
    audit('update', 'salary_advance_rule', actor_id=user.id, row_id=cid, before=before, after=after)
    return {'rule': after}


# ---------------------------------------------------------------- what an employee may request

def _months_since(start: date, today: date) -> int:
    m = (today.year - start.year) * 12 + today.month - start.month
    return max(m - (1 if today.day < start.day else 0), 0)


def _status_since(cid: str, eid: str, cat_id, today: date) -> date | None:
    """When the employee's present worker category began (Rigo's Eligible Status change date)."""
    since = None
    for a in (EmployeeAssignment.objects.for_company(cid).filter(employee_id=eid).order_by('-valid')
              .values('valid', 'worker_category_id')):
        v = a['valid']
        if v.lower and v.lower > today:
            continue
        if a['worker_category_id'] != cat_id:
            break
        since = v.lower
    return since


def _head_amount(cid: str, eid: str, code: str, on: date, comps: dict, depth: int = 0) -> Decimal:
    from .pay_batches import _PCT, _amount_on
    _, amt = _amount_on(cid, eid, code, on)
    if amt is not None:
        return Decimal(amt)
    c = comps.get(code) or {}
    m = _PCT.match(c.get('formula') or '')
    if m and depth < 5:
        return _head_amount(cid, eid, m.group(1), on, comps, depth + 1) * Decimal(m.group(2))
    return Decimal(0)


def _start_months(rule: dict, today: date) -> list[dict]:
    bs = ad_to_bs(today)
    y, m = bs.year, bs.month
    out = []
    for _ in range(rule['maxStartDeferral'] + 1):
        out.append({'bsYear': y, 'bsMonth': m, 'label': bs_month_name(y, m)})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def eligibility(cid: str, eid: str, today: date | None = None) -> dict:
    """What the employee may request today: available or the reason not, the most they may request and its parts."""
    today = today or npt_today()
    rule = _rule(cid)
    out = {'available': False, 'reason': None, 'maxAmount': '0.00', 'eligibleSalary': '0.00', 'maxPercent': '0.00',
           'maxInstallments': rule['maxInstallments'], 'startMonths': _start_months(rule, today), 'scheme': None}
    scheme = (LoanScheme.objects.for_company(cid).filter(pk=rule['schemeId']).values('name', 'active').first()
              if rule['schemeId'] else None)
    if scheme:
        out['scheme'] = scheme['name']
    if not rule['requestsEnabled']:
        out['reason'] = 'Advance requests are switched off.'
        return out
    if not scheme:
        out['reason'] = NO_HEAD
        return out
    if not scheme['active']:
        out['reason'] = 'Salary advances are not available: the advance head is switched off.'
        return out
    emp = Employee.objects.for_company(cid).filter(pk=eid).values('join_date', 'status').first()
    if not emp or emp['status'] != Employee.Status.ACTIVE:
        out['reason'] = 'Salary advances are only for active employees.'
        return out
    at = (EmployeeAssignment.objects.for_company(cid).filter(employee_id=eid, valid__contains=today).values('worker_category_id').first()) or {}
    cat_id = at.get('worker_category_id')
    row = next((c for c in rule['categories'] if cat_id and c['categoryId'] == str(cat_id)), None)
    pct = Decimal(str(row['maxPercent'])) if row else Decimal(0)
    out['maxPercent'] = fx(pct)
    if pct <= 0:
        out['reason'] = 'Salary advances are not available for your status.'
        return out
    start = emp['join_date'] if rule['serviceFrom'] == SalaryAdvanceRule.ServiceFrom.JOIN else _status_since(cid, eid, cat_id, today)
    served = _months_since(start, today) if start else 0
    if served < int(row['minServiceMonths']):
        out['reason'] = f"Salary advances need {row['minServiceMonths']} months of service; you have {served}."
        return out
    comps = pay_heads._components(cid)
    base = sum((_head_amount(cid, eid, c, today, comps) for c in rule['baseCodes']), Decimal(0))
    most = (base * pct / 100).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    out.update(eligibleSalary=fx(base), maxAmount=fx(most))
    if most <= 0:
        out['reason'] = 'Salary advances are not available: you have no eligible salary.'
        return out
    out['available'] = True
    return out


def check(cid: str, eid: str, b: dict, today: date | None = None) -> dict:
    """The rule's limits for a request (Rigo refuses one above the maximum or with too many instalments)."""
    e = eligibility(cid, eid, today)
    if not e['available']:
        raise ConflictError(e['reason'])
    if Decimal(str(b['amount'])) > Decimal(e['maxAmount']):
        raise BadRequestError(f"the most you can request is {e['maxAmount']}")
    if int(b['installments']) > e['maxInstallments']:
        raise BadRequestError(f"an advance is repaid over at most {e['maxInstallments']} months")
    if not any((m['bsYear'], m['bsMonth']) == (b['startBsYear'], b['startBsMonth']) for m in e['startMonths']):
        raise BadRequestError(f"repayment can start from {e['startMonths'][0]['label']} to {e['startMonths'][-1]['label']}")
    return e


# ---------------------------------------------------------------- the employee's requests

def _row(r: dict) -> dict:
    return {'id': str(r['id']), 'amount': fx(r['amount']), 'installments': r['installments'],
            'startBsYear': r['start_bs_year'], 'startBsMonth': r['start_bs_month'],
            'start': bs_month_name(r['start_bs_year'], r['start_bs_month']), 'reason': r['reason'], 'status': r['status'],
            'statusLabel': Status(r['status']).label, 'maxAllowed': fx(r['max_allowed']),
            'loanId': str(r['loan_id']) if r['loan_id'] else None,
            'workflowInstanceId': str(r['workflow_instance_id']) if r['workflow_instance_id'] else None,
            'createdAt': r['created_at'].isoformat(), 'decisionReason': r['decision_reason']}


ROW_FIELDS = ('id', 'amount', 'installments', 'start_bs_year', 'start_bs_month', 'reason', 'status', 'max_allowed', 'loan_id',
              'workflow_instance_id', 'created_at', 'decision_reason')


def _me(user: AuthUser) -> tuple[str, str]:
    if not user.employee_id:
        raise ForbiddenError('only employees can request a salary advance')
    return company_id_of(user), str(user.employee_id)


def my_requests(user: AuthUser) -> dict:
    """GET /me/advance-requests: what the employee may request, and their requests."""
    cid, eid = _me(user)
    loan_service.ensure_loan_defaults(cid, user.id)
    rows = AdvanceRequest.objects.for_company(cid).filter(employee_id=eid).order_by('-created_at').values(*ROW_FIELDS)[:100]
    return {'eligibility': eligibility(cid, eid), 'requests': [_row(r) for r in rows]}


def create_request(user: AuthUser, body: dict) -> dict:
    """POST /me/advance-requests: Rigo's Advance request, within the rule, to the approvals inbox."""
    from empora.workflow.service import start_workflow
    cid, eid = _me(user)
    b = plain(validate(RequestIn, body))
    e = check(cid, eid, b)
    rule = _rule(cid)
    name = Employee.objects.for_company(cid).filter(pk=eid).values_list('name_en', flat=True).first()
    with transaction.atomic():
        r = AdvanceRequest.objects.create(company_id=cid, employee_id=eid, scheme_id=rule['schemeId'], amount=b['amount'],
                                          installments=b['installments'], start_bs_year=b['startBsYear'],
                                          start_bs_month=b['startBsMonth'], reason=b['reason'], max_allowed=e['maxAmount'],
                                          created_by_id=user.id)
        inst = start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=str(r.pk), employee_id=eid,
                              title='Salary advance to approve',
                              body=f"{name}: NPR {fx(Decimal(str(b['amount'])))} over {b['installments']} months", amount=b['amount'])
        AdvanceRequest.objects.for_company(cid).filter(pk=r.pk).update(workflow_instance_id=inst['id'])
        audit('create', 'advance_request', actor_id=user.id, row_id=str(r.pk),
              after={'amount': fx(Decimal(str(b['amount']))), 'installments': b['installments'],
                     'start': bs_month_name(b['startBsYear'], b['startBsMonth'])})
    return {'id': str(r.pk), 'status': Status.PENDING}


def cancel_request(user: AuthUser, request_id: str) -> dict:
    """POST /me/advance-requests/<id>/cancel: withdraw a request still waiting."""
    from empora.workflow.service import cancel_workflow
    cid, eid = _me(user)
    rid = parse_uuid(request_id)
    with transaction.atomic():
        r = (AdvanceRequest.objects.for_company(cid).select_for_update().filter(pk=rid, employee_id=eid)
             .values('status').first())
        if not r:
            raise NotFoundError('advance request not found')
        if r['status'] != Status.PENDING:
            raise ConflictError(f"this request is already {r['status']}")
        AdvanceRequest.objects.for_company(cid).filter(pk=rid).update(status=Status.CANCELLED, decided_at=Now())
        cancel_workflow(OBJECT_TYPE, str(rid))
        audit('cancel', 'advance_request', actor_id=user.id, row_id=str(rid))
    return {'ok': True}


# ---------------------------------------------------------------- approval

def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision (inside the decision's transaction): approval creates the loan of the rule's advance head."""
    r = AdvanceRequest.objects.select_for_update().filter(pk=object_id).first()
    if r is None or r.status != Status.PENDING:
        raise ConflictError('this request was already decided')
    actor = str(ctx.actor_id)
    cid = str(r.company_id)
    if state == 'approved':
        if r.created_by_id and actor == str(r.created_by_id):
            raise ForbiddenError('someone else must approve your own advance')
        scheme = LoanScheme.objects.for_company(cid).filter(pk=r.scheme_id).values('id', 'code', 'name', 'kind', 'active').first()
        if not scheme:
            raise ConflictError(NO_HEAD)
        if not scheme['active']:
            raise ConflictError('the advance head is switched off; switch it on to approve the advance')
        p = loan_service._plan({'principal': str(r.amount), 'installments': r.installments, 'startBsYear': r.start_bs_year,
                                'startBsMonth': r.start_bs_month, 'scheduleMode': 'fixed'})
        loan = loan_service._save_loan(SimpleNamespace(id=actor), str(r.employee_id), scheme, p, kind='advance',
                                       taken_on=npt_today(), mode='fixed', account_ref=None,
                                       note=f'Advance request: {r.reason}'[:500])
        AdvanceRequest.objects.for_company(cid).filter(pk=r.pk).update(status=Status.APPROVED, loan_id=loan.pk, decided_by_id=actor,
                                                                       decided_at=Now())
        audit('approve', 'advance_request', actor_id=actor, row_id=str(r.pk), after={'loanId': str(loan.pk)})
        audit('create', 'loan', actor_id=actor, row_id=str(loan.pk),
              after={'advanceRequestId': str(r.pk), 'principal': fx(r.amount), 'installments': p['installments'], 'emi': fx(p['emi'])})
    else:
        AdvanceRequest.objects.for_company(cid).filter(pk=r.pk).update(status=Status.REJECTED, decided_by_id=actor, decided_at=Now(),
                                                                       decision_reason=ctx.reason or None)
        audit('reject', 'advance_request', actor_id=actor, row_id=str(r.pk), after={'reason': ctx.reason})


def summarise(inst: dict) -> dict:
    cid = str(inst['company_id'])
    r = AdvanceRequest.objects.for_company(cid).filter(pk=inst['object_id']).values(*ROW_FIELDS).first()
    return _row(r) if r else {}


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    return {'main': f"NPR {s.get('amount')} over {s.get('installments')} months",
            'extra': [f"From {s.get('start')}", f"Most allowed {s.get('maxAllowed')}", s.get('reason') or '']}


def makers(inst: dict) -> set:
    r = (AdvanceRequest.objects.for_company(str(inst['company_id'])).filter(pk=inst['object_id'])
         .values_list('created_by_id', flat=True).first())
    return {str(r)} if r else set()


def register() -> None:
    """Wire the decision handler, the inbox card and who made it (PayrollConfig.ready)."""
    from empora.workflow.services import register_card, register_handler, register_makers, register_summariser
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_makers(OBJECT_TYPE, makers)
    register_card(OBJECT_TYPE, _card)
