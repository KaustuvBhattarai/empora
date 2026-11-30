"""
Insurance policies (PP-19), as Rigo's Employee Insurance and Insurance Record Request.

A policy is one employee's life, health or housing insurance for a fiscal year: insurer, policy number, start and end,
payment date, annual premium, sum assured, paid by the employee or the company, and the proof document. HR adds,
edits, renews and imports policies (they are Active at once). An employee's New Record or Renew is a Pending policy
approved through the 'insurance_policy' flow (push notices only; nothing e-mails anyone); approval makes it Active.

Tax: for each kind that has Active policies paid by the employee in the year, their premiums add up into the year's
life, health or housing premium, replacing the declaration's figure for that kind, so nothing is typed twice. The
engine caps them by the tax.deductions rule (life 40,000 and health 20,000 today); housing is deducted on its own only
when the rule has a housingInsuranceCap (PR-9; proposed by migration 0102, pending approval). Company-paid premiums are
recorded but not deducted.

Public interface: list_policies, get_policy, create_policy, update_policy, renew_policy, import_policies,
my_policies, request_policy, cancel_request, document, premiums, with_policies(company_id, employee_id, fy, decl),
register()
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Sum
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_module
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee, InsurancePolicy
from empora.notifications.service import notify, user_id_for_employee
from empora.workflow.service import (DecisionContext, cancel_workflow, instance_for_object, register_handler,
                                     register_makers, register_summariser, start_workflow)

from .numbers import fx
from .tax_savings import current_fiscal_year_start

OBJECT_TYPE = 'insurance_policy'
Kind = InsurancePolicy.Kind
Status = InsurancePolicy.Status
KIND_NAMES = dict(Kind.choices)
_money = dict(max_digits=14, decimal_places=2, min_value=Decimal('0'), coerce_to_string=False)


class PolicyIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    fiscalYearStart = serializers.IntegerField(min_value=2070, max_value=2200)
    kind = serializers.ChoiceField(Kind.values)
    insurer = serializers.CharField(min_length=1, max_length=120)
    policyNo = serializers.CharField(min_length=1, max_length=60)
    startDate = serializers.DateField()
    endDate = serializers.DateField()
    paymentDate = serializers.DateField(required=False, allow_null=True)
    annualPremium = serializers.DecimalField(**_money)
    sumAssured = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=Decimal('0'), coerce_to_string=False,
                                          required=False, allow_null=True)
    paidBy = serializers.ChoiceField(('employee', 'company'), default='employee')
    documentFileId = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs['endDate'] < attrs['startDate']:
            raise serializers.ValidationError({'endDate': 'the end comes before the start'})
        return attrs


class RenewIn(serializers.Serializer):
    """Renew: the new year's dates and premium; the rest is copied from the policy renewed unless given."""
    fiscalYearStart = serializers.IntegerField(min_value=2070, max_value=2200, required=False)
    policyNo = serializers.CharField(min_length=1, max_length=60, required=False)
    startDate = serializers.DateField()
    endDate = serializers.DateField()
    paymentDate = serializers.DateField(required=False, allow_null=True)
    annualPremium = serializers.DecimalField(**_money)
    sumAssured = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=Decimal('0'), coerce_to_string=False,
                                          required=False, allow_null=True)
    documentFileId = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs['endDate'] < attrs['startDate']:
            raise serializers.ValidationError({'endDate': 'the end comes before the start'})
        return attrs


class RequestIn(PolicyIn):
    """An employee's New Record, or Renew when renewedFromId names their own active policy."""
    renewedFromId = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class ListQuery(serializers.Serializer):
    fy = serializers.IntegerField(min_value=2070, max_value=2200, required=False)
    kind = serializers.ChoiceField(Kind.values, required=False)
    view = serializers.ChoiceField(('policies', 'no_renew'), required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), required=False)


def _payroll(user: AuthUser) -> str:
    from .services import require_payroll
    require_payroll(user)
    return company_id_of(user)


FIELDS = ('id', 'employee_id', 'fiscal_year_start', 'kind', 'insurer', 'policy_no', 'start_date', 'end_date',
          'payment_date', 'annual_premium', 'sum_assured', 'paid_by', 'document_file_id', 'status', 'renewed_from_id',
          'reason', 'created_at', 'decided_at')
COLUMNS = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'employee', 'header': 'Employee'},
           {'key': 'fiscalYearStart', 'header': 'Fiscal year'}, {'key': 'kindName', 'header': 'Kind'},
           {'key': 'insurer', 'header': 'Insurer'}, {'key': 'policyNo', 'header': 'Policy number'},
           {'key': 'startDate', 'header': 'Start date'}, {'key': 'endDate', 'header': 'End date'},
           {'key': 'paymentDate', 'header': 'Payment date'}, {'key': 'annualPremium', 'header': 'Annual premium'},
           {'key': 'sumAssured', 'header': 'Sum assured'}, {'key': 'paidBy', 'header': 'Paid by'},
           {'key': 'status', 'header': 'State'}]


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _out(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r.get('emp_code'),
            'employee': r.get('name_en'), 'fiscalYearStart': r['fiscal_year_start'], 'kind': r['kind'],
            'kindName': KIND_NAMES[r['kind']], 'insurer': r['insurer'], 'policyNo': r['policy_no'],
            'startDate': _iso(r['start_date']), 'endDate': _iso(r['end_date']), 'paymentDate': _iso(r['payment_date']),
            'annualPremium': fx(r['annual_premium']),
            'sumAssured': None if r['sum_assured'] is None else fx(r['sum_assured']), 'paidBy': r['paid_by'],
            'hasDocument': r['document_file_id'] is not None, 'status': r['status'],
            'renewedFromId': None if r['renewed_from_id'] is None else str(r['renewed_from_id']), 'reason': r['reason'],
            'createdAt': r['created_at'], 'decidedAt': r['decided_at']}


def _rows(qs) -> list[dict]:
    return [_out(r) for r in qs.order_by('employee__emp_code', 'kind', 'start_date')
            .values(*FIELDS, emp_code=F('employee__emp_code'), name_en=F('employee__name_en'))[:5000]]


def _has_renewal(company_id: str):
    return Exists(InsurancePolicy.objects.for_company(company_id)
                  .filter(renewed_from_id=OuterRef('pk'), status__in=(Status.PENDING, Status.ACTIVE)))


def list_policies(user: AuthUser, query: dict) -> dict:
    """GET /payroll/insurance-policies?fy=&kind=&branchId=&orgUnitId=: Rigo's Employee Insurance (Active and Pending);
    view=no_renew: last year's active policies with no renewal (Rigo's No Renew). ?format=csv: the same rows."""
    company_id = _payroll(user)
    q = validate(ListQuery, query)
    fy = q.get('fy') or current_fiscal_year_start()
    qs = InsurancePolicy.objects.for_company(company_id)
    if q.get('view') == 'no_renew':
        qs = qs.filter(fiscal_year_start=fy - 1, status=Status.ACTIVE).exclude(_has_renewal(company_id))
    else:
        qs = qs.filter(fiscal_year_start=fy, status__in=(Status.ACTIVE, Status.PENDING))
    if q.get('kind'):
        qs = qs.filter(kind=q['kind'])
    if q.get('branchId') or q.get('orgUnitId'):
        from empora.reports.service import placed_in
        from empora.workflow.service import npt_today
        qs = qs.filter(placed_in(company_id, {k: str(v) for k, v in q.items() if k in ('branchId', 'orgUnitId')},
                                 on=npt_today()))
    return {'fiscalYearStart': fy, 'view': q.get('view') or 'policies', 'policies': _rows(qs), 'columns': COLUMNS}


def get_policy(user: AuthUser, policy_id: str) -> dict:
    company_id = _payroll(user)
    rows = _rows(InsurancePolicy.objects.for_company(company_id).filter(pk=parse_uuid(policy_id)))
    if not rows:
        raise NotFoundError('policy not found')
    return rows[0]


def _attach(company_id: str, user: AuthUser, file_id, policy_id: str) -> None:
    if file_id:
        from empora.files.store import attach_file
        attach_file(company_id=company_id, file_id=str(file_id), user_id=user.id, purpose=['tax_proof', 'employee_document'],
                    attached_to=f'insurance_policy:{policy_id}')


def _values(b: dict) -> dict:
    return {'fiscal_year_start': b['fiscalYearStart'], 'kind': b['kind'], 'insurer': b['insurer'].strip(),
            'policy_no': b['policyNo'].strip(), 'start_date': b['startDate'], 'end_date': b['endDate'],
            'payment_date': b.get('paymentDate'), 'annual_premium': Decimal(str(b['annualPremium'])),
            'sum_assured': None if b.get('sumAssured') is None else Decimal(str(b['sumAssured'])),
            'paid_by': b.get('paidBy') or 'employee', 'reason': (b.get('reason') or '').strip() or None}


def _snapshot(v: dict) -> dict:
    return {k: (str(x) if isinstance(x, (Decimal, date)) else x) for k, x in v.items()}


def _employee(company_id: str, employee_id) -> str:
    if not employee_id or not Employee.objects.for_company(company_id).filter(pk=employee_id).exists():
        raise BadRequestError('choose an employee', {'fields': {'employeeId': 'unknown'}})
    return str(employee_id)


def create_policy(user: AuthUser, body: dict, action: str = 'create') -> dict:
    """POST /payroll/insurance-policies: HR adds a policy (Active)."""
    company_id = _payroll(user)
    b = plain(validate(PolicyIn, body))
    emp = _employee(company_id, b.get('employeeId'))
    assert_not_self(user, emp, 'another HR user must record your own insurance')
    v = _values(b)
    with transaction.atomic():
        p = InsurancePolicy.objects.create(employee_id=emp, status=Status.ACTIVE, created_by_id=user.id, **v)
        _attach(company_id, user, b.get('documentFileId'), str(p.pk))
        if b.get('documentFileId'):
            InsurancePolicy.objects.for_company(company_id).filter(pk=p.pk).update(document_file_id=b['documentFileId'])
        audit(action, 'insurance_policy', actor_id=user.id, row_id=str(p.pk), after={'employeeId': emp, **_snapshot(v)})
    return {'id': str(p.pk)}


def update_policy(user: AuthUser, policy_id: str, body: dict) -> dict:
    """PATCH /payroll/insurance-policies/<id>: HR edits an active policy (a pending one is decided through its flow)."""
    company_id = _payroll(user)
    b = plain(validate(PolicyIn, body))
    v = _values(b)
    with transaction.atomic():
        mine = InsurancePolicy.objects.for_company(company_id)
        p = mine.select_for_update(of=('self',)).filter(pk=parse_uuid(policy_id)).first()
        if not p:
            raise NotFoundError('policy not found')
        assert_not_self(user, p.employee_id, 'another HR user must record your own insurance')
        if p.status != Status.ACTIVE:
            raise ConflictError(f'only an active policy can be edited (it is {p.status})')
        before = _snapshot({k: getattr(p, k) for k in v})
        extra = {}
        if b.get('documentFileId') and str(b['documentFileId']) != str(p.document_file_id or ''):
            _attach(company_id, user, b['documentFileId'], str(p.pk))
            extra['document_file_id'] = b['documentFileId']
        mine.filter(pk=p.pk).update(**v, **extra, updated_at=Now())
        audit('update', 'insurance_policy', actor_id=user.id, row_id=str(p.pk), before=before, after=_snapshot(v))
    return {'id': str(p.pk)}


def _renewal_values(src: InsurancePolicy, b: dict) -> dict:
    return {'fiscal_year_start': b.get('fiscalYearStart') or src.fiscal_year_start + 1, 'kind': src.kind,
            'insurer': src.insurer, 'policy_no': (b.get('policyNo') or src.policy_no).strip(),
            'start_date': b['startDate'], 'end_date': b['endDate'], 'payment_date': b.get('paymentDate'),
            'annual_premium': Decimal(str(b['annualPremium'])),
            'sum_assured': src.sum_assured if b.get('sumAssured') is None else Decimal(str(b['sumAssured'])),
            'paid_by': src.paid_by, 'reason': (b.get('reason') or '').strip() or None}


def renew_policy(user: AuthUser, policy_id: str, body: dict) -> dict:
    """POST /payroll/insurance-policies/<id>/renew: HR renews an active policy into the next year (Active)."""
    company_id = _payroll(user)
    b = plain(validate(RenewIn, body))
    try:
        with transaction.atomic():
            src = (InsurancePolicy.objects.for_company(company_id).select_for_update(of=('self',))
                   .filter(pk=parse_uuid(policy_id)).first())
            if not src:
                raise NotFoundError('policy not found')
            assert_not_self(user, src.employee_id, 'another HR user must record your own insurance')
            if src.status != Status.ACTIVE:
                raise ConflictError(f'only an active policy can be renewed (it is {src.status})')
            v = _renewal_values(src, b)
            p = InsurancePolicy.objects.create(employee_id=src.employee_id, status=Status.ACTIVE, renewed_from_id=src.pk,
                                               created_by_id=user.id, **v)
            _attach(company_id, user, b.get('documentFileId'), str(p.pk))
            if b.get('documentFileId'):
                InsurancePolicy.objects.for_company(company_id).filter(pk=p.pk).update(document_file_id=b['documentFileId'])
            audit('renew', 'insurance_policy', actor_id=user.id, row_id=str(p.pk),
                  after={'renewedFromId': str(src.pk), **_snapshot(v)})
    except IntegrityError:
        raise ConflictError('this policy is already renewed') from None
    return {'id': str(p.pk)}


IMPORT_HEADERS = ('Employee code', 'Fiscal year', 'Kind', 'Insurer', 'Policy number', 'Start date', 'End date',
                  'Payment date', 'Annual premium', 'Sum assured', 'Paid by')


def import_policies(user: AuthUser, text: str) -> dict:
    """POST /payroll/insurance-policies/import (CSV): Employee code, Fiscal year, Kind (Life, Health or Housing),
    Insurer, Policy number, Start date, End date, Payment date (YYYY-MM-DD), Annual premium, Sum assured, Paid by
    (Employee or Company). All rows or none."""
    company_id = _payroll(user)
    rows = list(csv.DictReader(io.StringIO(text.lstrip('﻿'))))
    if not rows:
        raise BadRequestError('the file has no rows')
    codes = dict(Employee.objects.for_company(company_id).values_list('emp_code', 'id'))
    errors, bodies = [], []
    for n, r in enumerate(rows, start=2):
        code = (r.get('Employee code') or '').strip()
        if code not in codes:
            errors.append({'row': n, 'error': f'unknown employee code {code!r}'})
            continue
        if str(codes[code]) == str(user.employee_id or ''):
            errors.append({'row': n, 'error': 'another HR user must record your own insurance'})
            continue
        cell = lambda k: (r.get(k) or '').strip() or None  # noqa: E731
        body = {'employeeId': str(codes[code]), 'fiscalYearStart': cell('Fiscal year'),
                'kind': (cell('Kind') or '').lower(), 'insurer': cell('Insurer'), 'policyNo': cell('Policy number'),
                'startDate': cell('Start date'), 'endDate': cell('End date'), 'paymentDate': cell('Payment date'),
                'annualPremium': cell('Annual premium'), 'sumAssured': cell('Sum assured'),
                'paidBy': (cell('Paid by') or 'employee').lower()}
        try:
            bodies.append(plain(validate(PolicyIn, body)))
        except BadRequestError as e:
            errors.append({'row': n, 'error': str(e)})
    if errors:
        raise BadRequestError('fix the rows and import again', {'rows': errors})
    with transaction.atomic():
        made = InsurancePolicy.objects.bulk_create(
            [InsurancePolicy(employee_id=b['employeeId'], status=Status.ACTIVE, created_by_id=user.id, **_values(b))
             for b in bodies])
        audit('import', 'insurance_policy', actor_id=user.id, row_id=company_id,
              after={'imported': len(made), 'ids': [str(p.pk) for p in made]})
    return {'imported': len(made)}


# ---------------------------------------------------------------- the employee's own

def _me(user: AuthUser) -> tuple[str, str]:
    if not user.employee_id:
        raise ForbiddenError('no employee linked to this user')
    return company_id_of(user), str(user.employee_id)


def my_policies(user: AuthUser) -> dict:
    """GET /me/insurance-policies: this and last year's policies, with the requests still waiting."""
    company_id, emp = _me(user)
    fy = current_fiscal_year_start()
    qs = (InsurancePolicy.objects.for_company(company_id)
          .filter(employee_id=emp, fiscal_year_start__in=(fy - 1, fy))
          .exclude(status=Status.CANCELLED).annotate(renewed=_has_renewal(company_id)))
    rows = [{**_out(r), 'renewed': r['renewed']} for r in qs.order_by('-fiscal_year_start', 'kind', 'start_date')
            .values(*FIELDS, 'renewed')[:200]]
    return {'fiscalYearStart': fy, 'policies': rows, 'premiums': premiums(company_id, emp, fy)}


def request_policy(user: AuthUser, body: dict) -> dict:
    """POST /me/insurance-policies: Rigo's Insurance Record Request, a New Record or a Renew; Pending until approved."""
    company_id, emp = _me(user)
    b = plain(validate(RequestIn, body))
    v = _values(b)
    if b.get('renewedFromId'):
        src = (InsurancePolicy.objects.for_company(company_id)
               .filter(pk=b['renewedFromId'], employee_id=emp, status=Status.ACTIVE).first())
        if not src:
            raise BadRequestError('renew one of your active policies', {'fields': {'renewedFromId': 'unknown'}})
        if src.kind != v['kind']:
            raise BadRequestError('a renewal keeps the kind of the policy', {'fields': {'kind': 'differs'}})
    try:
        with transaction.atomic():
            p = InsurancePolicy.objects.create(employee_id=emp, status=Status.PENDING, created_by_id=user.id,
                                               renewed_from_id=b.get('renewedFromId'), **v)
            _attach(company_id, user, b.get('documentFileId'), str(p.pk))
            mine = InsurancePolicy.objects.for_company(company_id).filter(pk=p.pk)
            if b.get('documentFileId'):
                mine.update(document_file_id=b['documentFileId'])
            what = 'Renewal' if b.get('renewedFromId') else 'New record'
            inst = start_workflow(company_id=company_id, object_type=OBJECT_TYPE, object_id=str(p.pk), employee_id=emp,
                                  title=f'Insurance record request: {what.lower()}',
                                  body=f"{KIND_NAMES[v['kind']]} insurance, {v['insurer']}, NPR {fx(v['annual_premium'])} a year")
            mine.update(workflow_instance_id=inst['id'])
            audit('request', 'insurance_policy', actor_id=user.id, row_id=str(p.pk),
                  after={'renewedFromId': b.get('renewedFromId') and str(b['renewedFromId']), **_snapshot(v)})
    except IntegrityError:
        raise ConflictError('this policy already has a renewal') from None
    return {'id': str(p.pk)}


def cancel_request(user: AuthUser, policy_id: str) -> dict:
    company_id, emp = _me(user)
    with transaction.atomic():
        mine = InsurancePolicy.objects.for_company(company_id)
        p = mine.select_for_update(of=('self',)).filter(pk=parse_uuid(policy_id), employee_id=emp).first()
        if not p:
            raise NotFoundError('request not found')
        if p.status != Status.PENDING:
            raise ConflictError(f'only a pending request can be cancelled (it is {p.status})')
        mine.filter(pk=p.pk).update(status=Status.CANCELLED, updated_at=Now())
        cancel_workflow(OBJECT_TYPE, str(p.pk))
    return {'ok': True}


def document(user: AuthUser, policy_id: str) -> dict:
    """The policy's document: the employee it belongs to and payroll staff (whose views are audited)."""
    from empora.files.store import read_file
    company_id = company_id_of(user)
    p = (InsurancePolicy.objects.for_company(company_id).filter(pk=parse_uuid(policy_id))
         .values('id', 'employee_id', 'document_file_id').first())
    own = bool(p) and str(p['employee_id']) == str(user.employee_id or '')
    if not p or not p['document_file_id'] or (not own and not has_module(user, 'payroll')):
        raise NotFoundError('file not found')
    f = read_file(company_id, str(p['document_file_id']))
    if not own:
        audit('view_file', 'insurance_policy', actor_id=user.id, row_id=str(p['id']),
              after={'fileId': str(p['document_file_id'])})
    return f


# ---------------------------------------------------------------- decisions

def apply_decision(policy_id: str, state: str, ctx: DecisionContext) -> None:
    inst = instance_for_object(OBJECT_TYPE, str(policy_id))
    if not inst:
        raise NotFoundError('request not found')
    cid = inst['company_id']
    mine = InsurancePolicy.objects.for_company(cid)
    p = mine.select_for_update(of=('self',)).filter(pk=policy_id).first()
    if not p or p.status != Status.PENDING:
        raise ConflictError('request already decided')
    new = Status.ACTIVE if state == 'approved' else Status.REJECTED
    mine.filter(pk=p.pk).update(status=new, decided_at=Now(), updated_at=Now())
    audit(f'request_{state}', 'insurance_policy', actor_id=ctx.actor_id, row_id=str(p.pk), after={'status': new})
    uid = user_id_for_employee(str(p.employee_id))
    if uid:
        notify(company_id=cid, user_id=uid, employee_id=str(p.employee_id), template=f'insurance_policy.{state}',
               title=f'Insurance record {state}',
               body=f'Your {KIND_NAMES[p.kind].lower()} insurance record ({p.insurer}, {p.policy_no}) was {state}.',
               payload={'policyId': str(p.pk)}, channels=('push',))


def _summary(inst: dict) -> dict:
    r = (InsurancePolicy.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .values('kind', 'insurer', 'policy_no', 'annual_premium', 'start_date', 'end_date', 'paid_by',
                 'renewed_from_id', 'fiscal_year_start').first())
    if not r:
        return {}
    what = 'Renew' if r['renewed_from_id'] else 'New record'
    return {'headline': f"{what}: {KIND_NAMES[r['kind']].lower()} insurance, {r['insurer']}",
            'detail': f"NPR {fx(r['annual_premium'])} a year, {_iso(r['start_date'])} to {_iso(r['end_date'])}, "
                      f"paid by the {r['paid_by']}, policy {r['policy_no']}",
            'kind': KIND_NAMES[r['kind']], 'insurer': r['insurer'], 'policyNo': r['policy_no'],
            'annualPremium': fx(r['annual_premium']), 'from': _iso(r['start_date']), 'to': _iso(r['end_date']),
            'paidBy': r['paid_by'], 'fiscalYearStart': r['fiscal_year_start'],
            'request': 'Renew' if r['renewed_from_id'] else 'New record'}


def _makers(inst: dict) -> set:
    return set(InsurancePolicy.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
               .values_list('created_by_id', flat=True))


def register() -> None:
    register_handler(OBJECT_TYPE, apply_decision)
    register_summariser(OBJECT_TYPE, _summary)
    register_makers(OBJECT_TYPE, _makers)


# ---------------------------------------------------------------- tax

PREMIUM_KEYS = {Kind.LIFE: 'lifePremium', Kind.HEALTH: 'healthPremium', Kind.HOUSING: 'housingPremium'}


def premiums(company_id: str, employee_id: str, fy: int) -> dict:
    """{kind: total} of the year's active policies paid by the employee; only kinds that have such policies."""
    rows = (InsurancePolicy.objects.for_company(company_id)
            .filter(employee_id=employee_id, fiscal_year_start=fy, status=Status.ACTIVE, paid_by='employee')
            .values('kind').annotate(total=Sum('annual_premium')).values_list('kind', 'total'))
    return {k: fx(t) for k, t in rows}


def with_policies(company_id: str, employee_id: str, fy: int, declaration: dict) -> dict:
    """The engine's declaration with each kind's premium taken from the year's policies, where there are any."""
    got = premiums(company_id, employee_id, fy)
    if not got:
        return declaration
    return {**declaration, **{PREMIUM_KEYS[k]: v for k, v in got.items()}}


__all__ = ['list_policies', 'get_policy', 'create_policy', 'update_policy', 'renew_policy', 'import_policies',
           'my_policies', 'request_policy', 'cancel_request', 'document', 'premiums', 'with_policies', 'register',
           'PolicyIn', 'RenewIn', 'RequestIn', 'ListQuery']
