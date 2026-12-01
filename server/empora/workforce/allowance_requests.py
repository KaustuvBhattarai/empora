"""
Allowance types and allowance requests (PS-23), as Rigo's Allowance Types and Allowance Request. Nothing ships: no type
exists until HR adds one, so nobody can ask for an allowance before that.

A type: a name, a code, the earning it is paid on (Rigo's "Pay posting income head": an active earning with no formula,
not pro-rated and not statutory, or a line of its own), what a unit is (Days or Units), its Calculation (an amount per
unit, or a rate of the day's wage per unit; the day's wage as overtime and the shift allowance use it), the most units
one request may ask for, and Eligibility (levels, positions, worker categories; empty = everyone). Active and
Archived; a type no request uses can be deleted.

A request (Rigo's form): the type, the dates (from, to), the units and a reason. The employee asks for themself; their
manager or HR may ask for them (Rigo's "Assign request"; `assigned`), and the request then follows the employee's
approval chain like any other, the person who raised it never deciding it. The chain is the company's flow for
'allowance_request'; with none, HR decides (the default chain). Days as units are at most the days of the dates; a type
and dates that overlap an open request of the same type are refused.

Pay: an approved request is paid on its type's earning by the next regular pay run (or final settlement) of a period
that its dates have begun in; one HR posted to a payroll month (Posted, PP-17) only by that month's run. The run records
exactly what it pays (payslip inputs_snapshot['allowanceRequests']); its lock marks those requests Paid with the
payslip and amount, and refuses the lock when one of them changed since the calculation.

Public interface: list_types, create_type, update_type, archive_type, delete_type, create_request(user, body),
my_requests(user, query), cancel_request(user, id), apply_decision (the workflow handler), register(),
for_payslip(company_id, employee_id, pp, *, day, components), settle_run(company_id, run_id),
assert_unchanged(company_id, run_id)
"""
from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.bsdate import bs_month_name
from empora.core.settings_store import get_setting
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (AllowanceRequest, AllowanceType, Designation, Employee, PayrollRun, Payslip, SalaryComponent,
                              WorkerCategory)
from empora.notifications.service import notify, user_id_for_employee
from empora.ot.types import eligible, person_on
from empora.workflow.service import (DecisionContext, assert_manages, cancel_workflow, instance_for_object, register_handler,
                                     register_makers, register_summariser, start_workflow)

from .allowances import RESERVED, SORT_ORDER

OBJECT_TYPE = 'allowance_request'
CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,29}$')
FIELDS = ('id', 'code', 'name', 'component_code', 'unit', 'calc', 'amount', 'rate', 'max_units', 'eligible_levels',
          'eligible_designation_ids', 'eligible_category_ids', 'active')
Status = AllowanceRequest.Status
OPEN = (Status.PENDING, Status.APPROVED, Status.POSTED, Status.PAID)
CENT = Decimal('0.01')


class TypeIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    code = serializers.CharField(max_length=30, required=False, allow_blank=True)
    componentCode = serializers.CharField(max_length=40)
    unit = serializers.ChoiceField(tuple(AllowanceType.Unit.values), default='day')
    calc = serializers.ChoiceField(tuple(AllowanceType.Calc.values), default='amount')
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), required=False,
                                      allow_null=True, coerce_to_string=False)
    rate = serializers.DecimalField(max_digits=8, decimal_places=4, min_value=Decimal('0.0001'), max_value=Decimal('10'),
                                    required=False, allow_null=True, coerce_to_string=False)
    maxUnits = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0.01'), required=False,
                                        allow_null=True, coerce_to_string=False)
    eligibleLevels = serializers.ListField(child=serializers.CharField(max_length=80), max_length=100, default=list)
    eligibleDesignationIds = serializers.ListField(child=serializers.UUIDField(), max_length=500, default=list)
    eligibleCategoryIds = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)

    def validate(self, attrs):
        if attrs['calc'] == 'amount' and attrs.get('amount') is None:
            raise serializers.ValidationError({'amount': ['Required']})
        if attrs['calc'] == 'rate' and attrs.get('rate') is None:
            raise serializers.ValidationError({'rate': ['Required']})
        return attrs


class ArchiveIn(serializers.Serializer):
    archived = serializers.BooleanField()


class TypesQuery(serializers.Serializer):
    archived = serializers.BooleanField(required=False, default=False)
    employeeId = serializers.UUIDField(required=False)


RequestIn = type('AllowanceRequestIn', (serializers.Serializer,), {
    'employeeId': serializers.UUIDField(required=False, allow_null=True),
    'allowanceTypeId': serializers.UUIDField(),
    'fromDate': IsoDateField(),
    'toDate': IsoDateField(),
    'units': serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0.01'), coerce_to_string=False),
    'reason': serializers.CharField(min_length=1, max_length=1000),
})


class MineQuery(serializers.Serializer):
    status = serializers.ChoiceField(tuple(Status.values), required=False)


def _payroll(user: AuthUser) -> str:
    from empora.payroll.services import _cid, require_payroll
    require_payroll(user)
    return _cid(user)


def _is_payroll(user: AuthUser) -> bool:
    return has_module(user, 'payroll')


# ---------------------------------------------------------------- types

def _components(company_id: str) -> dict[str, str]:
    """The earnings an allowance may be paid on: active, with no formula, not pro-rated by paid days, not statutory, and
    not a line the engine works out itself."""
    return {c: n for c, n in SalaryComponent.objects.for_company(company_id)
            .filter(Q(formula__isnull=True) | Q(formula=''), type=SalaryComponent.Type.EARNING, active=True,
                    depends_on_payment_days=False, statutory=False)
            .values_list('code', 'name_en') if c not in RESERVED}


def _num(x):
    return None if x is None else float(x)


def _type_out(r: dict, components: dict) -> dict:
    return {'id': str(r['id']), 'code': r['code'], 'name': r['name'], 'componentCode': r['component_code'],
            'componentName': components.get(r['component_code']), 'unit': r['unit'], 'calc': r['calc'],
            'amount': _num(r['amount']), 'rate': _num(r['rate']), 'maxUnits': _num(r['max_units']),
            'eligibleLevels': list(r['eligible_levels']),
            'eligibleDesignationIds': [str(x) for x in r['eligible_designation_ids']],
            'eligibleCategoryIds': [str(x) for x in r['eligible_category_ids']], 'active': r['active'],
            'requests': r.get('n_requests', 0)}


def list_types(user: AuthUser, query: dict) -> dict:
    """GET /workforce/allowance-types: the active types the person (yourself, or with employeeId the person you ask for)
    may ask for; payroll staff see every type, the archived ones too, with the earnings and the Eligibility choices."""
    company_id = company_id_of(user)
    q = validate(TypesQuery, query)
    staff = _is_payroll(user)
    if q['archived'] and not staff:
        raise ForbiddenError('requires role hr or payroll_admin')
    components = _components(company_id) if staff else {}
    rows = list(AllowanceType.objects.for_company(company_id).filter(active=not q['archived'])
                .annotate(n_requests=Count('requests')).order_by('name').values(*FIELDS, 'n_requests'))
    who = str(q['employeeId']) if q.get('employeeId') else (None if staff else user.employee_id)
    if who:
        if who != str(user.employee_id) and not staff:
            assert_manages(user, who, 'payroll')
        from empora.core.clock import npt_today
        p = person_on(company_id, who, npt_today())
        rows = [r for r in rows if eligible(r, p)]
    out = {'types': [_type_out(r, components) for r in rows]}
    if staff:
        out['components'] = [{'code': c, 'name': n} for c, n in sorted(components.items(), key=lambda x: x[1])]
        out['levels'] = sorted({lv for lv in Employee.objects.for_company(company_id).exclude(job_level__isnull=True)
                               .exclude(job_level='').values_list('job_level', flat=True)})
        out['positions'] = [{'id': str(i), 'name': n} for i, n in Designation.objects.for_company(company_id)
                            .filter(active=True).order_by('name_en').values_list('id', 'name_en')]
        out['categories'] = [{'id': str(i), 'name': n} for i, n in WorkerCategory.objects.for_company(company_id)
                             .filter(active=True).order_by('name_en').values_list('id', 'name_en')]
    return out


def _clean(company_id: str, b: dict) -> dict:
    code = (b.get('code') or re.sub(r'[^A-Z0-9]+', '_', b['name'].upper()).strip('_') or 'ALLOWANCE')[:30]
    if not code[0].isalpha():
        code = f'A_{code}'[:30]
    if not CODE.match(code):
        raise BadRequestError('code: capital letters, digits and _ only, starting with a letter',
                              {'fields': {'code': 'capital letters, digits and _'}})
    if b['componentCode'] not in _components(company_id):
        raise BadRequestError('pay it on an active earning with no formula that is not pro-rated by paid days',
                              {'fields': {'componentCode': 'not an earning an allowance can be paid on'}})
    positions = set(Designation.objects.for_company(company_id).filter(pk__in=b['eligibleDesignationIds'])
                    .values_list('pk', flat=True))
    categories = set(WorkerCategory.objects.for_company(company_id).filter(pk__in=b['eligibleCategoryIds'])
                     .values_list('pk', flat=True))
    if len(positions) != len(set(b['eligibleDesignationIds'])) or len(categories) != len(set(b['eligibleCategoryIds'])):
        raise BadRequestError('unknown position or worker category', {'fields': {'eligibleDesignationIds': 'unknown'}})
    rate = b['calc'] == 'rate'
    return {'code': code, 'name': b['name'].strip(), 'component_code': b['componentCode'], 'unit': b['unit'],
            'calc': b['calc'], 'amount': None if rate else b['amount'], 'rate': b['rate'] if rate else None,
            'max_units': b.get('maxUnits'), 'eligible_levels': sorted({x.strip() for x in b['eligibleLevels'] if x.strip()}),
            'eligible_designation_ids': sorted(positions, key=str), 'eligible_category_ids': sorted(categories, key=str)}


def _snapshot(t) -> dict:
    s = lambda x: None if x is None else str(x)  # noqa: E731
    return {'code': t.code, 'name': t.name, 'componentCode': t.component_code, 'unit': t.unit, 'calc': t.calc,
            'amount': s(t.amount), 'rate': s(t.rate), 'maxUnits': s(t.max_units), 'eligibleLevels': list(t.eligible_levels),
            'eligibleDesignationIds': [str(x) for x in t.eligible_designation_ids],
            'eligibleCategoryIds': [str(x) for x in t.eligible_category_ids], 'active': t.active}


def _get_type(company_id: str, type_id: str):
    t = AllowanceType.objects.for_company(company_id).select_for_update().filter(pk=parse_uuid(type_id)).first()
    if not t:
        raise NotFoundError('allowance type not found')
    return t


def create_type(user: AuthUser, body: dict) -> dict:
    company_id = _payroll(user)
    v = _clean(company_id, validate(TypeIn, body))
    try:
        with transaction.atomic():
            t = AllowanceType.objects.create(company_id=company_id, created_by_id=user.id, **v)
            audit('create', 'allowance_type', actor_id=user.id, row_id=str(t.pk), after=_snapshot(t))
    except IntegrityError:
        raise ConflictError(f"an allowance type with code {v['code']} exists already") from None
    return {'id': str(t.pk)}


def update_type(user: AuthUser, type_id: str, body: dict) -> dict:
    """A changed amount or rate applies to requests paid from then on."""
    company_id = _payroll(user)
    v = _clean(company_id, validate(TypeIn, body))
    try:
        with transaction.atomic():
            t = _get_type(company_id, type_id)
            before = _snapshot(t)
            AllowanceType.objects.for_company(company_id).filter(pk=t.pk).update(**v, updated_at=Now())
            t.refresh_from_db()
            audit('update', 'allowance_type', actor_id=user.id, row_id=str(t.pk), before=before, after=_snapshot(t))
    except IntegrityError:
        raise ConflictError(f"an allowance type with code {v['code']} exists already") from None
    return {'ok': True}


def archive_type(user: AuthUser, type_id: str, body: dict) -> dict:
    company_id = _payroll(user)
    b = validate(ArchiveIn, body)
    with transaction.atomic():
        t = _get_type(company_id, type_id)
        if t.active != (not b['archived']):
            AllowanceType.objects.for_company(company_id).filter(pk=t.pk).update(active=not b['archived'], updated_at=Now())
            audit('archive' if b['archived'] else 'restore', 'allowance_type', actor_id=user.id, row_id=str(t.pk))
    return {'ok': True}


def delete_type(user: AuthUser, type_id: str) -> dict:
    company_id = _payroll(user)
    with transaction.atomic():
        t = _get_type(company_id, type_id)
        if AllowanceRequest.objects.for_company(company_id).filter(allowance_type_id=t.pk).exists():
            raise ConflictError('requests use this allowance type; archive it instead')
        before = _snapshot(t)
        AllowanceType.objects.for_company(company_id).filter(pk=t.pk).delete()
        audit('delete', 'allowance_type', actor_id=user.id, row_id=str(type_id), before=before)
    return {'ok': True}


# ---------------------------------------------------------------- requests

def past_window_days(company_id: str) -> int | None:
    """How many days back an employee may ask for an allowance (Rigo's "Allowance and overtime can be requested for
    the last N days"; attendance.policy allowancePastDatedDays). None: no limit, as before the setting existed."""
    policy = get_setting(company_id, 'attendance.policy') or {}
    w = policy.get('allowancePastDatedDays') if isinstance(policy, dict) else None
    return int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) and w >= 0 else None


def _unit_text(t: dict, units) -> str:
    n = Decimal(str(units)).normalize()
    return f"{n:f} {'day' if t['unit'] == 'day' else 'unit'}{'' if n == 1 else 's'}"


def create_request(user: AuthUser, body: dict) -> dict:
    """POST /me/allowance-requests (yourself) or /workforce/allowance-requests with employeeId (a manager for their
    team, HR for anyone: Rigo's Assign request). The request follows the employee's approval chain."""
    company_id = company_id_of(user)
    b = plain(validate(RequestIn, body))
    employee_id = str(b.get('employeeId') or user.employee_id or '')
    if not employee_id:
        raise BadRequestError('employeeId required', {'fields': {'employeeId': 'Required'}})
    assigned = employee_id != str(user.employee_id)
    if assigned:
        assert_manages(user, employee_id, 'payroll')
    emp = Employee.objects.for_company(company_id).filter(pk=employee_id).values('id', 'status').first()
    if not emp:
        raise NotFoundError('employee not found')
    t = AllowanceType.objects.for_company(company_id).filter(pk=b['allowanceTypeId'], active=True).values(*FIELDS).first()
    if not t:
        raise BadRequestError('choose an active allowance type', {'fields': {'allowanceTypeId': 'not an active type'}})
    start, end = date.fromisoformat(b['fromDate']), date.fromisoformat(b['toDate'])
    if end < start:
        raise BadRequestError('the end is before the start', {'fields': {'toDate': 'before the start'}})
    window = past_window_days(company_id)
    if window is not None and not _is_payroll(user):
        from empora.core.clock import npt_today
        if (npt_today() - start).days > window:
            raise BadRequestError(f"allowances can be requested for the last {window} day{'' if window == 1 else 's'} only",
                                  {'fields': {'fromDate': 'too far back'}})
    if not eligible(t, person_on(company_id, employee_id, start)):
        raise BadRequestError(f"not eligible for {t['name']} (its levels, positions or worker categories)",
                              {'fields': {'allowanceTypeId': 'not eligible'}})
    units = Decimal(str(b['units']))
    if t['unit'] == 'day' and units > (end - start).days + 1:
        raise BadRequestError(f'at most {(end - start).days + 1} days for these dates', {'fields': {'units': 'more than the days'}})
    if t['max_units'] is not None and units > t['max_units']:
        raise BadRequestError(f"at most {Decimal(t['max_units']).normalize():f} for {t['name']}",
                              {'fields': {'units': 'more than the most'}})
    with transaction.atomic():
        list(Employee.objects.for_company(company_id).select_for_update(no_key=True).filter(pk=employee_id).values_list('pk'))
        if AllowanceRequest.objects.for_company(company_id).filter(
                employee_id=employee_id, allowance_type_id=t['id'], status__in=OPEN, from_date__lte=end,
                to_date__gte=start).exists():
            raise ConflictError(f"{t['name']} is already asked for on some of these dates")
        r = AllowanceRequest.objects.create(employee_id=employee_id, allowance_type_id=t['id'], from_date=start, to_date=end,
                                            units=units, reason=b['reason'].strip(), assigned=assigned, created_by_id=user.id)
        inst = start_workflow(company_id=company_id, object_type=OBJECT_TYPE, object_id=str(r.pk), employee_id=employee_id,
                              title='Allowance request',
                              body=f"{t['name']}: {_unit_text(t, units)}, {start.isoformat()} to {end.isoformat()}")
        AllowanceRequest.objects.for_company(company_id).filter(pk=r.pk).update(workflow_instance_id=inst['id'])
        audit('create', 'allowance_request', actor_id=user.id, row_id=str(r.pk),
              after={'employeeId': employee_id, 'typeId': str(t['id']), 'from': b['fromDate'], 'to': b['toDate'],
                     'units': str(units), 'assigned': assigned})
    return {'id': str(r.pk)}


REQUEST_FIELDS = ('id', 'employee_id', 'allowance_type_id', 'from_date', 'to_date', 'units', 'reason', 'status', 'assigned',
                  'decided_at', 'decision_note', 'post_bs_year', 'post_bs_month', 'paid_amount', 'created_at',
                  'workflow_instance_id')


def request_rows(qs) -> list[dict]:
    return [{'id': str(r['id']), 'employeeId': str(r['employee_id']), 'typeId': str(r['allowance_type_id']),
             'typeName': r['type_name'], 'unit': r['unit'], 'fromDate': r['from_date'].isoformat(),
             'toDate': r['to_date'].isoformat(), 'units': float(r['units']), 'reason': r['reason'], 'status': r['status'],
             'assigned': r['assigned'], 'decidedAt': r['decided_at'], 'decisionNote': r['decision_note'],
             'postedTo': [r['post_bs_year'], r['post_bs_month']] if r['post_bs_year'] else None,
             'paidAmount': None if r['paid_amount'] is None else str(r['paid_amount']), 'createdAt': r['created_at']}
            for r in qs.annotate(type_name=F('allowance_type__name'), unit=F('allowance_type__unit'))
            .values(*REQUEST_FIELDS, 'type_name', 'unit')]


def my_requests(user: AuthUser, query: dict) -> dict:
    """GET /me/allowance-requests: your own requests, newest first."""
    if not user.employee_id:
        raise ForbiddenError('no employee linked to this user')
    q = validate(MineQuery, query)
    qs = AllowanceRequest.objects.for_company(company_id_of(user)).filter(employee_id=user.employee_id)
    if q.get('status'):
        qs = qs.filter(status=q['status'])
    return {'requests': request_rows(qs.order_by('-created_at')[:500]), 'pastDatedDays': past_window_days(company_id_of(user))}


def cancel_request(user: AuthUser, request_id: str) -> dict:
    """POST /me/allowance-requests/<id>/cancel: the employee, whoever raised it, or payroll staff, while it waits."""
    company_id = company_id_of(user)
    with transaction.atomic():
        r = (AllowanceRequest.objects.for_company(company_id).select_for_update(of=('self',))
             .filter(pk=parse_uuid(request_id)).first())
        if not r:
            raise NotFoundError('request not found')
        if str(r.employee_id) != str(user.employee_id) and str(r.created_by_id) != str(user.id) and not _is_payroll(user):
            raise ForbiddenError('not your request')
        if r.status != Status.PENDING:
            raise ConflictError(f'only a pending request can be cancelled (it is {r.status})')
        AllowanceRequest.objects.for_company(company_id).filter(pk=r.pk).update(status=Status.CANCELLED, updated_at=Now())
        cancel_workflow(OBJECT_TYPE, str(r.pk))
        audit('cancel', 'allowance_request', actor_id=user.id, row_id=str(r.pk))
    return {'ok': True}


def apply_decision(request_id: str, state: str, ctx: DecisionContext) -> None:
    """The workflow's final decision: Approved (paid by the next run, or the month HR posts it to) or Rejected."""
    inst = instance_for_object(OBJECT_TYPE, str(request_id))
    if not inst:
        raise NotFoundError('request not found')
    mine = AllowanceRequest.objects.for_company(inst['company_id'])
    r = mine.select_for_update(of=('self',)).filter(pk=request_id).select_related('allowance_type').first()
    if not r:
        raise NotFoundError('request not found')
    if r.status != Status.PENDING:
        raise ConflictError(f'request already {r.status}')
    approved = state == 'approved'
    mine.filter(pk=r.pk).update(status=Status.APPROVED if approved else Status.REJECTED, decided_at=Now(),
                                decision_note=ctx.reason, updated_at=Now())
    uid = user_id_for_employee(str(r.employee_id))
    if uid:
        name = r.allowance_type.name
        why = f': {ctx.reason}' if ctx.reason else ''
        notify(company_id=str(r.allowance_type.company_id), user_id=uid, employee_id=str(r.employee_id),
               template=f'allowance_request.{state}', title=f'Allowance request {state}',
               body=f'{name} from {r.from_date.isoformat()} to {r.to_date.isoformat()} was {state}{why}.',
               payload={'requestId': str(r.pk)}, channels=('push',))


def _summary(inst: dict) -> dict:
    r = (AllowanceRequest.objects.for_company(inst['company_id']).filter(pk=inst['object_id'])
         .values('from_date', 'to_date', 'units', 'reason', 'allowance_type__name', 'allowance_type__unit').first())
    if not r:
        return {}
    return {'allowance': r['allowance_type__name'], 'from': r['from_date'].isoformat(), 'to': r['to_date'].isoformat(),
            'units': float(r['units']), 'unit': r['allowance_type__unit'], 'reason': r['reason']}


def _makers(inst: dict) -> set:
    return set(AllowanceRequest.objects.for_company(inst['company_id']).filter(pk=inst['object_id'], assigned=True)
               .values_list('created_by_id', flat=True))


def register() -> None:
    register_handler(OBJECT_TYPE, apply_decision)
    register_summariser(OBJECT_TYPE, _summary)
    register_makers(OBJECT_TYPE, _makers)


# ---------------------------------------------------------------- pay (payroll/runs.py)

def _line(company_id: str, code: str, name: str) -> dict:
    c = (SalaryComponent.objects.for_company(company_id).filter(code=code)
         .values('name_en', 'name_ne', 'taxable', 'rounding').first()) or {}
    return {'code': code, 'type': 'earning', 'nameEn': c.get('name_en') or name, 'nameNe': c.get('name_ne'),
            'formula': None, 'condition': None, 'dependsOnPaymentDays': False, 'taxable': c.get('taxable', True),
            'statutory': False, 'rounding': c.get('rounding') or 'paisa', 'sortOrder': SORT_ORDER}


def posting_on(company_id: str) -> bool:
    """Payroll policy 'postRequests' (PP-17, off by default): approved requests wait until HR posts them to a payroll
    month, instead of being paid by the next run."""
    v = get_setting(company_id, 'payroll.policy', {}) or {}
    return OBJECT_TYPE in (v.get('postRequests') or [])


def payable(company_id: str, employee_id: str, pp: dict):
    """The requests a run of the period pays the person: those posted to this month and, unless posting is switched
    on, approved ones whose dates have begun by the period's end and that nobody posted to a month."""
    which = Q(status=Status.POSTED, post_bs_year=pp['bs_year'], post_bs_month=pp['bs_month'])
    if not posting_on(company_id):
        which |= Q(status=Status.APPROVED, post_bs_year__isnull=True, from_date__lte=pp['end_ad'])
    return AllowanceRequest.objects.for_company(company_id).filter(employee_id=employee_id).filter(which)


def _month_open(company_id: str, bs_year: int, bs_month: int) -> None:
    if PayrollRun.objects.for_company(company_id).filter(
            period__bs_year=bs_year, period__bs_month=bs_month, run_type=PayrollRun.RunType.REGULAR,
            status__in=(PayrollRun.Status.LOCKED, PayrollRun.Status.DISBURSED, PayrollRun.Status.FILED)).exists():
        raise ConflictError(f'{bs_month_name(bs_year, bs_month)} is locked; post to a later month')


def post(user: AuthUser, ids: list[str], bs_year: int, bs_month: int) -> int:
    """Post approved requests to a payroll month (Rigo's Post Selected Records to Pay): only that month's run pays
    them. A posted one may be moved to another open month."""
    company_id = _payroll(user)
    _month_open(company_id, bs_year, bs_month)
    with transaction.atomic():
        rows = list(AllowanceRequest.objects.for_company(company_id).select_for_update(of=('self',)).filter(pk__in=ids)
                    .values('id', 'status', 'post_bs_year', 'post_bs_month'))
        if len(rows) != len(set(ids)):
            raise NotFoundError('request not found')
        if any(r['status'] not in (Status.APPROVED, Status.POSTED) for r in rows):
            raise ConflictError('only approved requests that are not paid yet can be posted')
        AllowanceRequest.objects.for_company(company_id).filter(pk__in=ids).update(
            status=Status.POSTED, post_bs_year=bs_year, post_bs_month=bs_month, posted_by_id=user.id, posted_at=Now(),
            updated_at=Now())
        for r in rows:
            audit('post', 'allowance_request', actor_id=user.id, row_id=str(r['id']),
                  before={'status': r['status'], 'month': [r['post_bs_year'], r['post_bs_month']]},
                  after={'status': 'posted', 'month': [bs_year, bs_month]})
    return len(rows)


def unpost(user: AuthUser, request_id: str) -> None:
    """Back to Approved (Rigo's Unpost), while the month it was posted to has not paid it."""
    company_id = _payroll(user)
    with transaction.atomic():
        r = (AllowanceRequest.objects.for_company(company_id).select_for_update(of=('self',))
             .filter(pk=parse_uuid(request_id)).values('id', 'status', 'post_bs_year', 'post_bs_month').first())
        if not r:
            raise NotFoundError('request not found')
        if r['status'] != Status.POSTED:
            raise ConflictError(f"only a posted request can be unposted (it is {r['status']})")
        AllowanceRequest.objects.for_company(company_id).filter(pk=r['id']).update(
            status=Status.APPROVED, post_bs_year=None, post_bs_month=None, posted_by_id=None, posted_at=None,
            updated_at=Now())
        audit('unpost', 'allowance_request', actor_id=user.id, row_id=str(r['id']),
              before={'month': [r['post_bs_year'], r['post_bs_month']]})


def records(company_id: str, ids: list[str]) -> dict[str, dict]:
    """For the request list (PP-17): each request's own status and the month it is posted to."""
    return {str(i): {'status': s, 'postedTo': [y, m] if y else None, 'paidAmount': None if a is None else str(a)}
            for i, s, y, m, a in AllowanceRequest.objects.for_company(company_id).filter(pk__in=ids)
            .values_list('id', 'status', 'post_bs_year', 'post_bs_month', 'paid_amount')}


def for_payslip(company_id: str, employee_id: str, pp: dict, *, day: Decimal, components: list[dict]) -> dict | None:
    """{'inputs', 'components', 'explain', 'detail'} for the person's payable requests, or None."""
    rows = list(payable(company_id, employee_id, pp).order_by('from_date', 'id')
                .values('id', 'units', 'from_date', 'to_date', 'allowance_type_id', 'allowance_type__name',
                        'allowance_type__component_code', 'allowance_type__calc', 'allowance_type__amount',
                        'allowance_type__rate', 'allowance_type__unit'))
    if not rows:
        return None
    totals: dict[str, Decimal] = {}
    names: dict[str, str] = {}
    explain, detail = [], []
    for r in rows:
        units = Decimal(r['units'])
        if r['allowance_type__calc'] == 'rate':
            each = (Decimal(r['allowance_type__rate']) * day).quantize(CENT, ROUND_HALF_UP)
            how = f"× {Decimal(r['allowance_type__rate']).normalize():f} of the day's wage {day.quantize(CENT)}"
        else:
            each = Decimal(r['allowance_type__amount'])
            how = f'× {each}'
        amount = (units * each).quantize(CENT, ROUND_HALF_UP)
        code = r['allowance_type__component_code']
        totals[code] = totals.get(code, Decimal(0)) + amount
        names.setdefault(code, r['allowance_type__name'])
        unit = 'day' if r['allowance_type__unit'] == 'day' else 'unit'
        explain.append({'code': code, 'text': f"{r['allowance_type__name']} ({r['from_date'].isoformat()} to "
                                              f"{r['to_date'].isoformat()}): {units.normalize():f} {unit}(s) {how} = {amount} "
                                              '(approved allowance request)'})
        detail.append({'requestId': str(r['id']), 'typeId': str(r['allowance_type_id']), 'code': code,
                       'units': str(units), 'amount': str(amount)})
    have = {c['code'] for c in components}
    added = [c for c in totals if c not in have]
    return {'inputs': [{'code': c, 'amount': str(v), 'note': 'allowance requests'} for c, v in totals.items()],
            'components': [*components, *(_line(company_id, c, names[c]) for c in added)], 'explain': explain,
            'detail': detail, 'codesAdded': added}


def _in_run(company_id: str, run_id: str) -> dict[str, tuple[str, str]]:
    out = {}
    for pid, snap in Payslip.objects.for_company(company_id).filter(run_id=run_id).values_list('id', 'inputs_snapshot'):
        for d in (snap or {}).get('allowanceRequests') or []:
            out[d['requestId']] = (str(pid), d['amount'])
    return out


def assert_unchanged(company_id: str, run_id: str) -> None:
    """Lock: every request a payslip pays must still be payable (not cancelled, unposted or paid elsewhere since)."""
    want = _in_run(company_id, run_id)
    if not want:
        return
    ok = set(str(i) for i in AllowanceRequest.objects.for_company(company_id).select_for_update(of=('self',)).filter(
        pk__in=list(want), status__in=(Status.APPROVED, Status.POSTED)).values_list('pk', flat=True))
    if ok != set(want):
        raise ConflictError('allowance requests included in this run changed since it was calculated; calculate the run '
                            'again')


def settle_run(company_id: str, run_id: str) -> int:
    """Lock: the requests the run's payslips paid become Paid, with the payslip and amount."""
    n = 0
    for rid, (pid, amount) in _in_run(company_id, run_id).items():
        n += AllowanceRequest.objects.for_company(company_id).filter(pk=rid, status__in=(Status.APPROVED, Status.POSTED)).update(
            status=Status.PAID, paid_payslip_id=pid, paid_amount=Decimal(amount), updated_at=Now())
    return n
