"""
CIT plans and CIT requests (PP-18), as Rigo's Monthly CIT Table, CIT Request and Optimum CIT's bulk Save.

A plan (one per employee and fiscal year): the method (Fixed, Percent or Optimum), the amount or the rate of the chosen
heads, auto provision, external CIT (paid outside payroll: it counts toward the retirement deduction within its limit
and is never deducted from pay), the CIT account number (encrypted) and the 12 monthly amounts, Shrawan first. A run
deducts its month's amount; Percent deducts the rate of the month's amounts of the chosen heads. With no plan the
verified tax declaration's CIT applies as before, so nothing changes until HR or an approved request makes a plan.

A CIT request (Rigo's CIT Request, its own 'cit_change' flow apart from other tax savings): the employee asks for a new
monthly amount (and, if they like, external CIT) from a month of the year; approval changes the plan from that month,
earlier months stay as they were. Decisions are push notices; nothing e-mails anyone.

Public interface: list_plans, put_plan, import_plans, for_month(company_id, employee_id, fy, month_index),
apply_optimum_many, create_request, my_requests, cancel_request, register(), account_aad(plan_id)
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN, ad_to_bs
from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_role
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import CitChangeRequest, CitPlan, Employee, SalaryComponent, TaxDeclaration
from empora.notifications.service import notify, user_id_for_employee
from empora.workflow.service import (DecisionContext, cancel_workflow, instance_for_object, register_handler,
                                     register_makers, register_summariser, start_workflow)

from .compliance_service import effective_cit
from .numbers import fx

OBJECT_TYPE = 'cit_change'
Method = CitPlan.Method
Status = CitChangeRequest.Status
CENT = Decimal('0.01')
# Fiscal-year month i (Shrawan = 1) is BS month ((i + 2) % 12) + 1.
FY_MONTHS = [BS_MONTH_NAMES_EN[(i + 3) % 12] for i in range(12)]

_money = dict(max_digits=14, decimal_places=2, min_value=Decimal('0'), coerce_to_string=False)


def account_aad(plan_id: str) -> str:
    return f'cit_plan:{plan_id}:account'


def fy_index(bs_month: int) -> int:
    return ((bs_month - 4 + 12) % 12) + 1


def _today_index() -> tuple[int, int]:
    from empora.core.clock import npt_today
    from engines.bs_calendar import fiscal_year_of
    bs = ad_to_bs(npt_today().isoformat())
    return fiscal_year_of(bs).start_year, fy_index(bs.month)


class PlanIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    fiscalYearStart = serializers.IntegerField(min_value=2070, max_value=2200)
    method = serializers.ChoiceField(tuple(Method.values))
    amount = serializers.DecimalField(**_money, required=False, allow_null=True)
    rate = serializers.DecimalField(max_digits=6, decimal_places=4, min_value=Decimal('0.0001'), max_value=Decimal('1'),
                                    required=False, allow_null=True, coerce_to_string=False)
    baseCodes = serializers.ListField(child=serializers.CharField(max_length=40), max_length=20, default=list)
    autoProvision = serializers.BooleanField(default=False)
    externalAnnual = serializers.DecimalField(**_money, default=Decimal('0'))
    accountNo = serializers.CharField(max_length=40, required=False, allow_blank=True, allow_null=True)
    months = serializers.ListField(child=serializers.DecimalField(**_money), min_length=12, max_length=12, required=False,
                                   allow_null=True)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs['method'] == Method.PERCENT and (attrs.get('rate') is None or not attrs['baseCodes']):
            raise serializers.ValidationError({'rate': ['Percent needs a rate and the heads it is taken from']})
        if attrs['method'] != Method.PERCENT and attrs.get('amount') is None and not attrs.get('months'):
            raise serializers.ValidationError({'amount': ['Required']})
        return attrs


class PlansQuery(serializers.Serializer):
    fy = serializers.IntegerField(min_value=2070, max_value=2200, required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


class ApplyManyIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=2000)
    fromBsMonth = serializers.IntegerField(min_value=1, max_value=12, required=False)


class RequestIn(serializers.Serializer):
    amount = serializers.DecimalField(**_money)
    fromBsMonth = serializers.IntegerField(min_value=1, max_value=12)
    externalAnnual = serializers.DecimalField(**_money, required=False, allow_null=True)
    reason = serializers.CharField(min_length=1, max_length=1000)


def _payroll(user: AuthUser) -> str:
    from .services import require_payroll
    require_payroll(user)
    return company_id_of(user)


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


# ---------------------------------------------------------------- plans

def _months(method: str, amount, months) -> list[str]:
    if months:
        return [fx(m) for m in months]
    if method == Method.PERCENT:
        return []
    return [fx(amount or 0)] * 12


def _declared_months(company_id: str, employee_id: str, fy: int) -> list[str]:
    """The CIT each month of the year has now, from the verified declaration (a plan's starting point)."""
    d = (TaxDeclaration.objects.for_company(company_id)
         .filter(employee_id=employee_id, fiscal_year_start=fy, status=TaxDeclaration.Status.VERIFIED)
         .values('cit_monthly', 'cit_from_month', 'cit_prev_monthly').first())
    return [fx(effective_cit(d, i)) for i in range(1, 13)]


def _out(r: dict, account: bool = False) -> dict:
    months = list(r['months'] or [])
    out = {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r.get('emp_code'),
           'employee': r.get('name_en'), 'fiscalYearStart': r['fiscal_year_start'], 'method': r['method'],
           'amount': None if r['amount'] is None else str(r['amount']), 'rate': None if r['rate'] is None else str(r['rate']),
           'baseCodes': list(r['base_codes']), 'autoProvision': r['auto_provision'],
           'externalAnnual': str(r['external_annual']), 'months': months, 'note': r['note'],
           'hasAccountNo': r['account_no_enc'] is not None}
    for i, name in enumerate(FY_MONTHS):
        out[name] = months[i] if months else ''
    if account and r['account_no_enc'] is not None:
        out['accountNo'] = field_cipher().decrypt(bytes(r['account_no_enc']), account_aad(str(r['id'])))
    return out


FIELDS = ('id', 'employee_id', 'fiscal_year_start', 'method', 'amount', 'rate', 'base_codes', 'auto_provision',
          'external_annual', 'months', 'note', 'account_no_enc')
COLUMNS = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'employee', 'header': 'Employee'},
           {'key': 'method', 'header': 'Method'}, {'key': 'autoProvision', 'header': 'Auto provision'},
           {'key': 'amount', 'header': 'Amount'}, {'key': 'rate', 'header': 'Rate'},
           *({'key': n, 'header': n} for n in FY_MONTHS), {'key': 'externalAnnual', 'header': 'External CIT'}]


def list_plans(user: AuthUser, query: dict) -> dict:
    """GET /payroll/cit-plans?fy=: Rigo's Monthly CIT Table (with ?format=csv the same rows as CSV)."""
    company_id = _payroll(user)
    q = validate(PlansQuery, query)
    fy = q.get('fy') or _today_index()[0]
    qs = CitPlan.objects.for_company(company_id).filter(fiscal_year_start=fy)
    if q.get('branchId') or q.get('orgUnitId'):
        from empora.reports.service import placed_in
        from empora.workflow.service import npt_today
        qs = qs.filter(placed_in(company_id, {k: str(v) for k, v in q.items() if k in ('branchId', 'orgUnitId')},
                                 on=npt_today()))
    rows = [_out(r) for r in qs.order_by('employee__emp_code')
            .values(*FIELDS, emp_code=F('employee__emp_code'), name_en=F('employee__name_en'))]
    heads = [{'code': c, 'name': n} for c, n in SalaryComponent.objects.for_company(company_id)
             .filter(type=SalaryComponent.Type.EARNING, active=True).order_by('sort_order', 'code').values_list('code', 'name_en')]
    return {'fiscalYearStart': fy, 'plans': rows, 'columns': COLUMNS, 'months': FY_MONTHS, 'heads': heads}


def get_plan(user: AuthUser, plan_id: str) -> dict:
    company_id = _payroll(user)
    r = CitPlan.objects.for_company(company_id).filter(pk=parse_uuid(plan_id)).values(*FIELDS).first()
    if not r:
        raise NotFoundError('CIT plan not found')
    return _out(r, account=True)


def _save(company_id: str, user: AuthUser, b: dict, action: str) -> str:
    emp = str(b['employeeId'])
    if not Employee.objects.for_company(company_id).filter(pk=emp).exists():
        raise NotFoundError('employee not found')
    assert_not_self(user, emp, 'another HR user must change your own CIT plan')
    months = _months(b['method'], b.get('amount'), b.get('months'))
    values = {'method': b['method'], 'amount': None if b['method'] == Method.PERCENT else b.get('amount'),
              'rate': b.get('rate') if b['method'] == Method.PERCENT else None,
              'base_codes': b['baseCodes'] if b['method'] == Method.PERCENT else [],
              'auto_provision': b['autoProvision'], 'external_annual': b['externalAnnual'], 'months': months,
              'note': b.get('note') or None, 'updated_by_id': user.id, 'updated_at': Now()}
    mine = CitPlan.objects.for_company(company_id)
    cur = mine.select_for_update(of=('self',)).filter(employee_id=emp, fiscal_year_start=b['fiscalYearStart']).first()
    if cur:
        before = {'method': cur.method, 'months': cur.months, 'externalAnnual': str(cur.external_annual)}
        mine.filter(pk=cur.pk).update(**values)
        pid = str(cur.pk)
    else:
        before = None
        pid = str(CitPlan.objects.create(employee_id=emp, fiscal_year_start=b['fiscalYearStart'], **values).pk)
    if b.get('accountNo') is not None:
        enc = field_cipher().encrypt(b['accountNo'].strip(), account_aad(pid)) if b['accountNo'].strip() else None
        mine.filter(pk=pid).update(account_no_enc=enc)
    audit(action, 'cit_plan', actor_id=user.id, row_id=pid, before=before,
          after={'employeeId': emp, 'fiscalYearStart': b['fiscalYearStart'], 'method': b['method'], 'months': months,
                 'externalAnnual': fx(b['externalAnnual']), 'accountNoChanged': b.get('accountNo') is not None})
    return pid


def put_plan(user: AuthUser, body: dict) -> dict:
    """PUT /payroll/cit-plans: add or replace an employee's plan for a fiscal year."""
    company_id = _payroll(user)
    b = validate(PlanIn, body)
    with transaction.atomic():
        pid = _save(company_id, user, b, 'update')
    return {'id': pid}


def import_plans(user: AuthUser, text: str) -> dict:
    """POST /payroll/cit-plans/import (CSV): Employee code, Fiscal year, Method, Amount, Rate, Heads (space separated),
    External CIT, and optionally the 12 month columns (Shrawan … Ashadh). All rows or none."""
    company_id = _payroll(user)
    rows = list(csv.DictReader(io.StringIO(text.lstrip('﻿'))))
    if not rows:
        raise BadRequestError('the file has no rows')
    codes = dict(Employee.objects.for_company(company_id).values_list('emp_code', 'id'))
    errors, bodies = [], []
    for n, r in enumerate(rows, start=2):
        code = (r.get('Employee code') or '').strip()
        months = [r.get(m) for m in FY_MONTHS]
        body = {'employeeId': str(codes[code]) if code in codes else None, 'fiscalYearStart': r.get('Fiscal year'),
                'method': (r.get('Method') or 'fixed').strip().lower(), 'amount': (r.get('Amount') or '').strip() or None,
                'rate': (r.get('Rate') or '').strip() or None, 'baseCodes': (r.get('Heads') or '').split(),
                'externalAnnual': (r.get('External CIT') or '').strip() or '0',
                'months': [m.strip() for m in months] if all(m and m.strip() for m in months) else None}
        if code not in codes:
            errors.append({'row': n, 'error': f'unknown employee code {code!r}'})
            continue
        try:
            bodies.append(validate(PlanIn, body))
        except BadRequestError as e:
            errors.append({'row': n, 'error': str(e)})
    if errors:
        raise BadRequestError('fix the rows and import again', {'rows': errors})
    with transaction.atomic():
        for b in bodies:
            _save(company_id, user, b, 'import')
    return {'imported': len(bodies)}


def for_month(company_id: str, employee_id: str, fy: int, month_index: int) -> dict | None:
    """What a run of the month takes from the employee's plan: {'citMonthly'} or {'citRate', 'citBaseCodes'}, with
    'external' (annual); None with no plan (the declaration applies)."""
    r = (CitPlan.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy)
         .values('method', 'amount', 'rate', 'base_codes', 'months', 'external_annual').first())
    if not r:
        return None
    out = {'external': fx(r['external_annual'])}
    if r['method'] == Method.PERCENT:
        return {**out, 'citMonthly': '0', 'citRate': str(r['rate']), 'citBaseCodes': list(r['base_codes'])}
    months = r['months'] or []
    return {**out, 'citMonthly': fx(months[month_index - 1] if len(months) == 12 else (r['amount'] or 0))}


def _from_month(company_id: str, employee_id: str, fy: int, from_index: int, amount: Decimal, method: str, user_id,
                external=None) -> tuple[str, list[str]]:
    """Set the plan's months from `from_index` on (earlier months keep theirs); a new plan starts from the declaration."""
    mine = CitPlan.objects.for_company(company_id)
    cur = mine.select_for_update(of=('self',)).filter(employee_id=employee_id, fiscal_year_start=fy).first()
    if cur and cur.method != Method.PERCENT and len(cur.months or []) == 12:
        months = list(cur.months)
    else:
        months = _declared_months(company_id, employee_id, fy)
    months = months[:from_index - 1] + [fx(amount)] * (13 - from_index)
    values = {'method': method, 'amount': amount, 'rate': None, 'base_codes': [], 'months': months, 'updated_by_id': user_id,
              'updated_at': Now(), **({'external_annual': external} if external is not None else {})}
    if cur:
        mine.filter(pk=cur.pk).update(**values)
        return str(cur.pk), months
    return str(CitPlan.objects.create(employee_id=employee_id, fiscal_year_start=fy, **values).pk), months


def has_plan(company_id: str, employee_id: str, fy: int) -> bool:
    return CitPlan.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy).exists()


def set_from_month(company_id: str, employee_id: str, fy: int, from_index: int, amount, user_id) -> None:
    """Optimum CIT applied to one employee (compliance.apply_cit) when they have a plan."""
    _from_month(company_id, employee_id, fy, from_index, Decimal(str(amount)), Method.OPTIMUM, user_id)


def apply_optimum_many(user: AuthUser, body: dict) -> dict:
    """POST /payroll/optimum-cit/apply-many {employeeIds, fromBsMonth}: each selected employee's plan takes their optimum
    monthly CIT from that month on, in one audited action."""
    from .compliance import optimum_for
    company_id = _hr(user)
    b = validate(ApplyManyIn, body)
    ids = list(dict.fromkeys(str(i) for i in b['employeeIds']))
    if user.employee_id and str(user.employee_id) in ids:
        raise ForbiddenError('another HR user must apply CIT to your own plan')
    fy, now_index = _today_index()
    from_index = fy_index(b['fromBsMonth']) if b.get('fromBsMonth') else now_index
    if from_index < now_index:
        raise BadRequestError('choose this month or a later month of the fiscal year')
    known = set(str(i) for i in Employee.objects.for_company(company_id).filter(pk__in=ids).values_list('pk', flat=True))
    if known != set(ids):
        raise NotFoundError('employee not found')
    applied, skipped = [], []
    with transaction.atomic():
        for eid in ids:
            o = optimum_for(company_id, eid, fy)
            if not o.get('available'):
                skipped.append({'employeeId': eid, 'reason': o.get('reason')})
                continue
            amount = Decimal(o['optimumMonthly'])
            _from_month(company_id, eid, fy, from_index, amount, Method.OPTIMUM, user.id)
            applied.append({'employeeId': eid, 'monthly': fx(amount)})
        audit('apply_optimum_cit', 'cit_plan', actor_id=user.id, row_id=company_id,
              after={'fiscalYearStart': fy, 'fromMonthIndex': from_index, 'applied': applied, 'skipped': skipped})
        for a in applied:
            uid = user_id_for_employee(a['employeeId'])
            if uid:
                notify(company_id=company_id, user_id=uid, employee_id=a['employeeId'], template='payroll.cit_applied',
                       title='Your CIT contribution changed',
                       body=f"HR set your Citizen Investment Trust contribution to NPR {a['monthly']} a month from "
                            f"{FY_MONTHS[from_index - 1]}.", payload={'fiscalYearStart': fy}, channels=('push',))
    return {'applied': len(applied), 'skipped': skipped, 'fromMonthIndex': from_index}


# ---------------------------------------------------------------- CIT requests

def create_request(user: AuthUser, body: dict) -> dict:
    """POST /me/cit-requests: a new monthly CIT from a month of this fiscal year (this month or later)."""
    if not user.employee_id:
        raise ForbiddenError('no employee linked to this user')
    company_id = company_id_of(user)
    b = plain(validate(RequestIn, body))
    fy, now_index = _today_index()
    from_index = fy_index(b['fromBsMonth'])
    if from_index < now_index:
        raise BadRequestError('choose this month or a later month of the fiscal year', {'fields': {'fromBsMonth': 'past'}})
    with transaction.atomic():
        if CitChangeRequest.objects.for_company(company_id).filter(employee_id=user.employee_id,
                                                                    status=Status.PENDING).exists():
            raise ConflictError('a CIT request of yours is already waiting for a decision')
        r = CitChangeRequest.objects.create(employee_id=user.employee_id, fiscal_year_start=fy, method='fixed',
                                            amount=Decimal(str(b['amount'])), from_month=from_index,
                                            external_annual=None if b.get('externalAnnual') is None
                                            else Decimal(str(b['externalAnnual'])),
                                            reason=b['reason'].strip(), created_by_id=user.id)
        inst = start_workflow(company_id=company_id, object_type=OBJECT_TYPE, object_id=str(r.pk),
                              employee_id=user.employee_id, title='CIT request',
                              body=f"NPR {fx(b['amount'])} a month from {FY_MONTHS[from_index - 1]}")
        CitChangeRequest.objects.for_company(company_id).filter(pk=r.pk).update(workflow_instance_id=inst['id'])
        audit('create', 'cit_change_request', actor_id=user.id, row_id=str(r.pk),
              after={'amount': fx(b['amount']), 'fromMonthIndex': from_index, 'fiscalYearStart': fy})
    return {'id': str(r.pk)}


def _request_out(r: dict) -> dict:
    return {'id': str(r['id']), 'fiscalYearStart': r['fiscal_year_start'], 'amount': fx(r['amount'] or 0),
            'fromMonth': FY_MONTHS[r['from_month'] - 1],
            'externalAnnual': None if r['external_annual'] is None else fx(r['external_annual']), 'reason': r['reason'],
            'status': r['status'], 'createdAt': r['created_at'], 'decidedAt': r['decided_at']}


def my_requests(user: AuthUser) -> dict:
    if not user.employee_id:
        raise ForbiddenError('no employee linked to this user')
    company_id = company_id_of(user)
    fy, _ = _today_index()
    plan = for_month(company_id, user.employee_id, fy, _today_index()[1])
    rows = (CitChangeRequest.objects.for_company(company_id).filter(employee_id=user.employee_id).order_by('-created_at')
            .values('id', 'fiscal_year_start', 'amount', 'from_month', 'external_annual', 'reason', 'status', 'created_at',
                    'decided_at')[:100])
    return {'requests': [_request_out(r) for r in rows], 'plan': plan}


def cancel_request(user: AuthUser, request_id: str) -> dict:
    company_id = company_id_of(user)
    with transaction.atomic():
        r = (CitChangeRequest.objects.for_company(company_id).select_for_update(of=('self',))
             .filter(pk=parse_uuid(request_id), employee_id=user.employee_id).first())
        if not r:
            raise NotFoundError('request not found')
        if r.status != Status.PENDING:
            raise ConflictError(f'only a pending request can be cancelled (it is {r.status})')
        CitChangeRequest.objects.for_company(company_id).filter(pk=r.pk).update(status=Status.CANCELLED, updated_at=Now())
        cancel_workflow(OBJECT_TYPE, str(r.pk))
    return {'ok': True}


def apply_decision(request_id: str, state: str, ctx: DecisionContext) -> None:
    inst = instance_for_object(OBJECT_TYPE, str(request_id))
    if not inst:
        raise NotFoundError('request not found')
    cid = inst['company_id']
    mine = CitChangeRequest.objects.for_company(cid)
    r = mine.select_for_update(of=('self',)).filter(pk=request_id).first()
    if not r or r.status != Status.PENDING:
        raise ConflictError('request already decided')
    mine.filter(pk=r.pk).update(status=state, decided_at=Now(), updated_at=Now())
    if state == 'approved':
        pid, months = _from_month(cid, str(r.employee_id), r.fiscal_year_start, r.from_month, r.amount, Method.FIXED,
                                  ctx.actor_id, r.external_annual)
        audit('apply_cit_request', 'cit_plan', actor_id=ctx.actor_id, row_id=pid,
              after={'requestId': str(r.pk), 'fromMonthIndex': r.from_month, 'months': months})
    uid = user_id_for_employee(str(r.employee_id))
    if uid:
        notify(company_id=cid, user_id=uid, employee_id=str(r.employee_id), template=f'cit_change.{state}',
               title=f'CIT request {state}',
               body=f'Your CIT of NPR {fx(r.amount)} a month from {FY_MONTHS[r.from_month - 1]} was {state}.',
               payload={'requestId': str(r.pk)}, channels=('push',))


def _summary(inst: dict) -> dict:
    r = (CitChangeRequest.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .values('amount', 'from_month', 'external_annual', 'reason').first())
    if not r:
        return {}
    return {'amount': fx(r['amount'] or 0), 'from': FY_MONTHS[r['from_month'] - 1],
            'externalAnnual': None if r['external_annual'] is None else fx(r['external_annual']), 'reason': r['reason']}


def _makers(inst: dict) -> set:
    return set(CitChangeRequest.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
               .values_list('created_by_id', flat=True))


def register() -> None:
    register_handler(OBJECT_TYPE, apply_decision)
    register_summariser(OBJECT_TYPE, _summary)
    register_makers(OBJECT_TYPE, _makers)


__all__ = ['list_plans', 'get_plan', 'put_plan', 'import_plans', 'for_month', 'apply_optimum_many', 'create_request',
           'my_requests', 'cancel_request', 'register', 'account_aad']
