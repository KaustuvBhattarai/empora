"""
Pay changes for many employees under one approval (docs/rigo-parity/08-payroll-setup.md PS-9 and
07-payroll-processing.md PP-14), stored as pay_change_batch (migration 0115).

PS-9, Rigo's "Assign this income to similar other employees, too": the heads go to every active employee of the
chosen worker categories (Rigo's Status) and levels who does not have them yet. Without an amount nothing is paid, so
the heads are given at once, as PS-8's Assign. With an amount, the batch is applied at once, or waits for one approval
when the company has four-eyes on or the month is inside locked pay.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (
    Employee, EmployeeAssignment, PayChangeBatch, PayChangeBatchRow, PayChangeReason, SalaryAssignmentLine, SalaryComponent,
    WorkerCategory,
)

from . import pay_heads, salary_history
from .numbers import fx
from .serializers import amount, bs_month, text

OBJECT_TYPE = 'pay_change_batch'
Status = PayChangeBatch.Status
Kind = PayChangeBatch.Kind


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def _batches(cid: str):
    return PayChangeBatch.objects.for_company(cid)


# ---------------------------------------------------------------- who is similar

def similar_options(user: AuthUser) -> dict:
    """GET /payroll/pay/assign-bulk: the worker categories (Rigo's Status) and levels to choose from."""
    _require(user)
    cid = company_id_of(user)
    cats = list(WorkerCategory.objects.for_company(cid).filter(active=True).order_by('name_en').values('id', 'code', 'name_en'))
    levels = sorted({lv for lv in Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
                     .exclude(job_level__isnull=True).exclude(job_level='').values_list('job_level', flat=True)})
    return {'categories': [{'id': str(c['id']), 'code': c['code'], 'name': c['name_en']} for c in cats], 'levels': levels}


def similar_people(cid: str, category_ids: list[str], levels: list[str], include: list[str] | None = None) -> list[dict]:
    """Active employees in the categories and levels (an empty list means all), with their category and level today;
    `include` (the employee whose record the sheet was opened from) is always in."""
    today = npt_today()
    placed = {str(a['employee_id']): a for a in EmployeeAssignment.objects.for_company(cid).filter(valid__contains=today)
              .values('employee_id', 'worker_category_id', category=F('worker_category__name_en'))}
    qs = Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
    if levels:
        qs = qs.filter(job_level__in=levels)
    want = {str(c) for c in category_ids}
    always = {str(i) for i in include or []}
    if always:
        qs = Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE).filter(
            Q(pk__in=list(always)) | Q(pk__in=qs.values('pk')))
    out = []
    for e in qs.order_by('emp_code').values('id', 'emp_code', 'name_en', 'job_level'):
        at = placed.get(str(e['id'])) or {}
        if want and str(at.get('worker_category_id')) not in want and str(e['id']) not in always:
            continue
        out.append({'employeeId': str(e['id']), 'empCode': e['emp_code'], 'name': e['name_en'], 'level': e['job_level'],
                    'category': at.get('category')})
    return out


def _has(cid: str, eids: list[str], on: date) -> dict[str, set[str]]:
    """Heads each employee already has: in the salary structure in force, or given to them alone."""
    out: dict[str, set[str]] = {e: set() for e in eids}
    for eid in eids:
        at = pay_heads._in_force(pay_heads._rows(cid, eid), on)
        if at:
            out[eid] |= set(pay_heads._structure_codes(cid, at.structure_version_id))
    for eid, code in SalaryAssignmentLine.objects.for_company(cid).filter(employee_id__in=eids).values_list('employee_id', 'code'):
        out[str(eid)].add(code)
    return out


# ---------------------------------------------------------------- PS-9 assign to similar employees

class AssignBulkIn(serializers.Serializer):
    codes = serializers.ListField(child=text(min=1, max=60), min_length=1, max_length=20)
    categoryIds = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=50)
    levels = serializers.ListField(child=text(min=1, max=60), required=False, default=list, max_length=50)
    include = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=10)
    amount = amount(required=False, allow_null=True)
    fromBsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    fromBsMonth = bs_month(required=False)
    reasonCode = text(max=60, required=False, null=True)
    note = text(max=1000, trim=True, required=False, null=True)
    dryRun = serializers.BooleanField(default=False)


def _assignable_codes(cid: str) -> dict[str, dict]:
    comps = pay_heads._components(cid)
    return {c['code']: c for c in comps.values()
            if c['active'] and c['type'] in pay_heads.LINE_TYPES and c['code'] not in pay_heads.BUILTIN
            and c['code'] not in pay_heads.ONE_TIME and c['code'] not in pay_heads.HIDDEN}


def assign_bulk(user: AuthUser, body: dict) -> dict:
    """POST /payroll/pay/assign-bulk {codes, categoryIds, levels, amount?, fromBsYear?, fromBsMonth?, dryRun}.
    dryRun is Rigo's Check: the people the heads will go to (those who already have a head are skipped for it)."""
    _require(user)
    b = plain(validate(AssignBulkIn, body))
    cid = company_id_of(user)
    ok = _assignable_codes(cid)
    codes = list(dict.fromkeys(b['codes']))
    bad = [c for c in codes if c not in ok]
    if bad:
        raise BadRequestError(f"cannot be assigned: {', '.join(bad)}")
    if b.get('amount') is not None and len(codes) > 1:
        raise BadRequestError('give one head at a time when it has an amount')
    if b.get('amount') is not None and ok[codes[0]]['formula']:
        raise BadRequestError(f"{ok[codes[0]]['name_en']} is worked out by its formula; it takes no amount")
    ym = (b['fromBsYear'], b['fromBsMonth']) if b.get('fromBsYear') and b.get('fromBsMonth') else pay_heads._month(npt_today())
    start = date.fromisoformat(bs_month_bounds(*ym)['startAd'])
    people = similar_people(cid, b['categoryIds'], b['levels'], [str(i) for i in b['include']])
    has = _has(cid, [p['employeeId'] for p in people], start)
    plan = []
    for p in people:
        give = [c for c in codes if c not in has[p['employeeId']]]
        if give:
            plan.append({**p, 'codes': give})
    skipped = len(people) - len(plan)
    if b['dryRun']:
        return {'people': plan, 'count': len(plan), 'skipped': skipped, 'from': bs_month_name(*ym)}
    if not plan:
        raise ConflictError('nobody in this group is without the head')
    if b.get('amount') is not None and user.employee_id and any(p['employeeId'] == str(user.employee_id) for p in plan):
        raise ForbiddenError('you are in this group: another HR or payroll user must set an amount on your own pay')
    if b.get('amount') is None:
        with transaction.atomic():
            SalaryAssignmentLine.objects.bulk_create([
                SalaryAssignmentLine(employee_id=p['employeeId'], code=c, amount=None, from_bs_year=ym[0], from_bs_month=ym[1],
                                     created_by_id=user.id) for p in plan for c in p['codes']])
            audit('create', 'salary_assignment_line', actor_id=user.id, row_id=None,
                  after={'codes': codes, 'from': bs_month_name(*ym), 'employees': len(plan), 'similar': True})
        return {'ok': True, 'pending': False, 'assigned': len(plan), 'skipped': skipped}
    with transaction.atomic():
        batch = PayChangeBatch.objects.create(
            company_id=cid, kind=Kind.ASSIGN, codes=codes, effective=start, reason_code=b.get('reasonCode'), note=b.get('note'),
            filters={'categoryIds': [str(c) for c in b['categoryIds']], 'levels': b['levels']}, step=4, created_by_id=user.id)
        PayChangeBatchRow.objects.bulk_create([PayChangeBatchRow(batch_id=batch.pk, employee_id=p['employeeId'], before=None,
                                                                 after=Decimal(str(b['amount']))) for p in plan])
        out = _submit(user, cid, batch)
    return {**out, 'assigned': 0 if out['pending'] else len(plan), 'skipped': skipped}


# ---------------------------------------------------------------- submit, approve, apply

def _needs_approval(cid: str, batch: PayChangeBatch, eids: list[str]) -> bool:
    from empora.people.service import people_policy
    if people_policy(cid)['makerChecker']:
        return True
    for eid in eids:
        through = salary_history.locked_pay_through(cid, eid)
        if through is not None and batch.effective and batch.effective <= through:
            return True
    return False


def _submit(user: AuthUser, cid: str, batch: PayChangeBatch) -> dict:
    """One approval for the whole batch when one is needed; otherwise applied now."""
    from empora.workflow.service import start_workflow
    eids = [str(e) for e in PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).values_list('employee_id', flat=True)]
    if _needs_approval(cid, batch, eids):
        inst = start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=str(batch.pk), employee_id=None,
                              title=f'{batch.get_kind_display()} to approve', body=f'{_head_names(cid, batch.codes)}: {len(eids)} employees')
        _batches(cid).filter(pk=batch.pk).update(status=Status.PENDING, workflow_instance_id=inst['id'], updated_at=Now())
        audit('submit', 'pay_change_batch', actor_id=user.id, row_id=str(batch.pk), after={'kind': batch.kind, 'rows': len(eids)})
        return {'ok': True, 'pending': True, 'batchId': str(batch.pk)}
    written = apply_batch(cid, batch, str(user.id))
    _batches(cid).filter(pk=batch.pk).update(status=Status.APPROVED, decided_by_id=user.id, decided_at=Now(), updated_at=Now())
    audit('apply', 'pay_change_batch', actor_id=user.id, row_id=str(batch.pk), after={'kind': batch.kind, 'rows': written})
    return {'ok': True, 'pending': False, 'batchId': str(batch.pk), 'written': written}


def _head_names(cid: str, codes: list[str]) -> str:
    names = dict(SalaryComponent.objects.for_company(cid).filter(code__in=codes).values_list('code', 'name_en'))
    return ', '.join(names.get(c, c) for c in codes)


def apply_batch(cid: str, batch: PayChangeBatch, actor_id: str) -> int:
    """Write every row (now, or as the approver). Assign: the head from the month, skipping anyone who has it by now."""
    rows = list(PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).values('employee_id', 'before', 'after'))
    extra = {'batch': str(batch.pk)}
    if batch.kind == Kind.ASSIGN:
        bs = pay_heads._month(batch.effective)
        has = _has(cid, [str(r['employee_id']) for r in rows], batch.effective)
        new = [SalaryAssignmentLine(employee_id=r['employee_id'], code=c, amount=r['after'], from_bs_year=bs[0], from_bs_month=bs[1],
                                    reason_code=batch.reason_code, note=batch.note, created_by_id=actor_id)
               for r in rows for c in batch.codes if c not in has[str(r['employee_id'])]]
        SalaryAssignmentLine.objects.bulk_create(new)
        audit('create', 'salary_assignment_line', actor_id=actor_id, row_id=None,
              after={'codes': batch.codes, 'from': bs_month_name(*bs), 'employees': len(new), **extra})
        return len(new)
    return apply_increment(cid, batch, rows, actor_id, extra)


def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision (inside the decision's transaction): approved writes every row."""
    batch = PayChangeBatch.objects.select_for_update().filter(pk=object_id).first()
    if batch is None or batch.status != Status.PENDING:
        raise ConflictError('this batch was already decided')
    actor = str(ctx.actor_id)
    cid = str(batch.company_id)
    if state == 'approved' and actor == str(batch.created_by_id):
        raise ForbiddenError('a different person must approve this: you made it')
    if state == 'approved':
        written = apply_batch(cid, batch, actor)
        _batches(cid).filter(pk=batch.pk).update(status=Status.APPROVED, decided_by_id=actor, decided_at=Now(), updated_at=Now())
        audit('approve', 'pay_change_batch', actor_id=actor, row_id=str(batch.pk), after={'rows': written})
    else:
        _batches(cid).filter(pk=batch.pk).update(status=Status.REJECTED, decided_by_id=actor, decided_at=Now(), updated_at=Now(),
                                                 decision_reason=ctx.reason or None)
        audit('reject', 'pay_change_batch', actor_id=actor, row_id=str(batch.pk), after={'reason': ctx.reason})


def summarise(inst: dict) -> dict:
    cid = str(inst['company_id'])
    batch = _batches(cid).filter(pk=inst['object_id']).first()
    if not batch:
        return {}
    rows = list(PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).order_by('employee__emp_code')
                .values('before', 'after', empCode=F('employee__emp_code'), name=F('employee__name_en')))
    return {'kind': batch.kind, 'kindLabel': batch.get_kind_display(), 'heads': _head_names(cid, batch.codes),
            'effective': batch.effective.isoformat() if batch.effective else None, 'note': batch.note,
            'rows': [{'empCode': r['empCode'], 'name': r['name'], 'before': fx(r['before']) if r['before'] is not None else None,
                      'after': fx(r['after']) if r['after'] is not None else None} for r in rows[:200]],
            'count': len(rows)}


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    extra = [f"{s.get('heads')} for {s.get('count')} employees", f"From {s.get('effective')}"]
    extra += [f"{r['empCode']} {r['name']}: {r['before'] or '—'} → {r['after'] or '—'}" for r in (s.get('rows') or [])[:10]]
    return {'main': s.get('kindLabel') or 'Mass increment', 'extra': extra}


def makers(inst: dict) -> set:
    r = _batches(str(inst['company_id'])).filter(pk=inst['object_id']).values_list('created_by_id', flat=True).first()
    return {str(r)} if r else set()


def register() -> None:
    """Wire the decision handler, the inbox card, HR-only reading and who made it (PayrollConfig.ready)."""
    from empora.workflow.services import (register_card, register_handler, register_makers, register_restricted,
                                          register_summariser)
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_restricted(OBJECT_TYPE, lambda inst: True)
    register_makers(OBJECT_TYPE, makers)
    register_card(OBJECT_TYPE, _card)


# ---------------------------------------------------------------- PP-14 mass increment (drafts, rows, submit)

class RowIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    after = amount(required=False, allow_null=True)


class FiltersIn(serializers.Serializer):
    categoryIds = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=50)
    levels = serializers.ListField(child=text(min=1, max=60), required=False, default=list, max_length=50)
    designationIds = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=50)
    branchIds = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=50)


class BatchIn(serializers.Serializer):
    code = text(min=1, max=60, required=False)
    linkedMode = serializers.ChoiceField(('recalculate', 'keep'), required=False, allow_null=True)
    effective = IsoDateField(required=False, allow_null=True)
    reasonCode = text(max=60, required=False, null=True)
    note = text(max=1000, trim=True, required=False, null=True)
    filters = FiltersIn(required=False)
    step = serializers.IntegerField(min_value=1, max_value=4, required=False)
    rows = RowIn(many=True, required=False, max_length=5000)


_PCT = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*\*\s*(\d+(?:\.\d+)?)\s*$')


def _linked(cid: str, code: str) -> list[dict]:
    """Heads worked out from this head by formula (Rigo's linked incomes)."""
    from engines.payroll.formula import formula_references
    out = []
    for c in pay_heads._components(cid).values():
        if c['formula'] and c['active'] and code in set(formula_references(c['formula'])):
            m = _PCT.match(c['formula'])
            out.append({'code': c['code'], 'name': c['name_en'], 'formula': c['formula'],
                        'rate': m.group(2) if m and m.group(1) == code else None})
    return sorted(out, key=lambda x: x['code'])


def _amount_on(cid: str, eid: str, code: str, on: date) -> tuple[str | None, Decimal | None]:
    """Where the head comes from for the person on the date ('structure', 'line' or None) and its amount."""
    at = pay_heads._in_force(pay_heads._rows(cid, eid), on)
    if at and code in pay_heads._structure_codes(cid, at.structure_version_id) and code not in (at.disabled_codes or []):
        v = (at.base_amounts or {}).get(code)
        return 'structure', None if v is None else Decimal(str(v))
    ym = pay_heads._month(on)
    ln = next((x for x in pay_heads._lines(cid, eid, code) if pay_heads._covers(x, ym)), None)
    if ln:
        return 'line', ln.amount
    return None, None


def _get(cid: str, batch_id: str) -> PayChangeBatch:
    b = _batches(cid).filter(pk=parse_uuid(batch_id), kind=Kind.INCREMENT).first()
    if not b:
        raise NotFoundError('mass increment not found')
    return b


def _row_view(r: dict) -> dict:
    before, after = r['before'], r['after']
    diff = None if before is None or after is None else after - before
    pct = None if diff is None or not before else (diff * 100 / before).quantize(Decimal('0.01'))
    return {'employeeId': str(r['employee_id']), 'empCode': r['emp_code'], 'name': r['name'],
            'before': None if before is None else fx(before), 'after': None if after is None else fx(after),
            'difference': None if diff is None else fx(diff), 'percent': None if pct is None else f'{pct:.2f}'}


def _rows(cid: str, batch: PayChangeBatch) -> list[dict]:
    return [_row_view(r) for r in PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).order_by('employee__emp_code')
            .values('employee_id', 'before', 'after', emp_code=F('employee__emp_code'), name=F('employee__name_en'))]


def batch_view(cid: str, batch: PayChangeBatch) -> dict:
    from .pay_changes import arrears_months, locked_periods
    rows = _rows(cid, batch)
    code = batch.codes[0]
    comps = pay_heads._components(cid)
    before = sum((Decimal(r['before']) for r in rows if r['before'] is not None), Decimal(0))
    after = sum((Decimal(r['after']) for r in rows if r['after'] is not None), Decimal(0))
    months = arrears_months(locked_periods(cid), batch.effective.isoformat(), None) if batch.effective else 0
    arrears = sum((Decimal(r['difference']) for r in rows if r['difference'] is not None), Decimal(0)) * months
    return {'id': str(batch.pk), 'kind': batch.kind, 'code': code, 'head': (comps.get(code) or {}).get('name_en', code),
            'linkedMode': batch.linked_mode, 'linked': _linked(cid, code),
            'effective': batch.effective.isoformat() if batch.effective else None, 'reasonCode': batch.reason_code,
            'note': batch.note, 'filters': batch.filters or {}, 'step': batch.step, 'status': batch.status,
            'statusLabel': batch.get_status_display(), 'rows': rows,
            'totals': {'count': len(rows), 'before': fx(before), 'after': fx(after), 'difference': fx(after - before),
                       'arrearsMonths': months, 'arrears': fx(arrears)},
            'createdAt': batch.created_at.isoformat() if batch.created_at else None}


def list_batches(user: AuthUser) -> dict:
    """GET /payroll/pay-change-batches."""
    _require(user)
    cid = company_id_of(user)
    heads = [{'code': c['code'], 'name': c['name_en'], 'kind': 'income' if c['type'] in pay_heads.INCOME else 'deduction'}
             for c in sorted(pay_heads._components(cid).values(), key=lambda c: (c['sort_order'], c['code']))
             if c['active'] and not c['formula'] and c['type'] in pay_heads.LINE_TYPES and c['code'] not in pay_heads.HIDDEN
             and c['code'] not in pay_heads.ONE_TIME]
    pay_heads.ensure_pay_change_defaults(cid, user.id)
    reasons = list(PayChangeReason.objects.for_company(cid).filter(active=True).order_by('sort_order', 'name').values('code', 'name'))
    return {'batches': batch_list(cid), 'heads': heads, 'reasons': reasons}


def batch_list(cid: str) -> list[dict]:
    """Rigo's Mass Increment In progress: drafts and batches waiting for approval."""
    comps = pay_heads._components(cid)
    out = []
    for b in (_batches(cid).filter(status__in=(Status.DRAFT, Status.PENDING)).order_by('-updated_at')
              .annotate(n=Count('rows')).values('id', 'kind', 'codes', 'effective', 'status', 'step', 'n', 'updated_at',
                                                by=F('created_by__name'))):
        out.append({'id': str(b['id']), 'kind': b['kind'], 'head': ', '.join((comps.get(c) or {}).get('name_en', c) for c in b['codes']),
                    'effective': b['effective'].isoformat() if b['effective'] else None, 'rows': b['n'], 'status': b['status'],
                    'statusLabel': Status(b['status']).label, 'step': b['step'], 'by': b['by'],
                    'updatedAt': b['updated_at'].isoformat()})
    return out


def _check_head(cid: str, code: str) -> dict:
    c = pay_heads._components(cid).get(code)
    if not c or not c['active'] or c['type'] not in pay_heads.LINE_TYPES or code in pay_heads.HIDDEN or code in pay_heads.ONE_TIME:
        raise BadRequestError(f'{code} cannot be changed for many employees')
    if c['formula']:
        raise BadRequestError(f"{c['name_en']} is worked out by its formula; change the head it is worked out from")
    return c


def _write(cid: str, batch: PayChangeBatch, b: dict) -> None:
    fields: dict = {}
    if 'code' in b:
        _check_head(cid, b['code'])
        fields['codes'] = [b['code']]
    for k, col in (('linkedMode', 'linked_mode'), ('effective', 'effective'), ('reasonCode', 'reason_code'), ('note', 'note'),
                   ('step', 'step')):
        if k in b:
            fields[col] = b[k]
    if 'filters' in b:
        fields['filters'] = {k: [str(x) for x in v] for k, v in b['filters'].items()}
    if fields:
        _batches(cid).filter(pk=batch.pk).update(**fields, updated_at=Now())
    if b.get('rows'):
        have = {str(e) for e in PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).values_list('employee_id', flat=True)}
        for r in b['rows']:
            if str(r['employeeId']) in have:
                PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk, employee_id=r['employeeId']).update(
                    after=r.get('after'))


def create_batch(user: AuthUser, body: dict) -> dict:
    """POST /payroll/pay-change-batches: a new mass increment draft (step 1)."""
    _require(user)
    b = plain(validate(BatchIn, body))
    cid = company_id_of(user)
    if not b.get('code'):
        raise BadRequestError('choose the head to change')
    _check_head(cid, b['code'])
    batch = PayChangeBatch.objects.create(company_id=cid, kind=Kind.INCREMENT, codes=[b['code']], created_by_id=user.id)
    _write(cid, batch, {k: v for k, v in b.items() if k != 'code'})
    audit('create', 'pay_change_batch', actor_id=user.id, row_id=str(batch.pk), after={'code': b['code']})
    return batch_view(cid, _get(cid, str(batch.pk)))


def get_batch(user: AuthUser, batch_id: str) -> dict:
    _require(user)
    cid = company_id_of(user)
    return batch_view(cid, _get(cid, batch_id))


def _draft(cid: str, batch_id: str) -> PayChangeBatch:
    batch = _get(cid, batch_id)
    if batch.status != Status.DRAFT:
        raise ConflictError(f'this mass increment is {batch.get_status_display().lower()}; only a draft can be changed')
    return batch


@transaction.atomic
def update_batch(user: AuthUser, batch_id: str, body: dict) -> dict:
    """PATCH …/<id>: Save draft on any step (head, linked heads, filters, the After column, date, reason, note, step)."""
    _require(user)
    b = plain(validate(BatchIn, body))
    cid = company_id_of(user)
    batch = _draft(cid, batch_id)
    if 'code' in b and [b['code']] != batch.codes:
        PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).delete()
    _write(cid, batch, b)
    return batch_view(cid, _get(cid, batch_id))


def _find(cid: str, f: dict, on: date) -> list[dict]:
    people = similar_people(cid, f.get('categoryIds') or [], f.get('levels') or [])
    want_d = {str(x) for x in f.get('designationIds') or []}
    want_b = {str(x) for x in f.get('branchIds') or []}
    if want_d or want_b:
        placed = {str(a['employee_id']): a for a in EmployeeAssignment.objects.for_company(cid).filter(valid__contains=on)
                  .values('employee_id', 'branch_id')}
        des = dict(Employee.objects.for_company(cid).values_list('id', 'designation_ref_id'))
        people = [p for p in people
                  if (not want_b or str((placed.get(p['employeeId']) or {}).get('branch_id')) in want_b)
                  and (not want_d or str(des.get(parse_uuid(p['employeeId']))) in want_d)]
    return people


@transaction.atomic
def find_rows(user: AuthUser, batch_id: str, body: dict) -> dict:
    """POST …/<id>/find {filters?}: Rigo's Find: everyone matching the filters who has the head on the effective date
    (today if none yet), with the amount before; After starts as before (kept for people already in the draft)."""
    _require(user)
    b = plain(validate(BatchIn, body))
    cid = company_id_of(user)
    batch = _draft(cid, batch_id)
    if 'filters' in b:
        _write(cid, batch, {'filters': b['filters']})
        batch.refresh_from_db()
    on = batch.effective or npt_today()
    code = batch.codes[0]
    kept = {str(r['employee_id']): r['after'] for r in PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk)
            .values('employee_id', 'after')}
    PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).delete()
    new = []
    for p in _find(cid, batch.filters or {}, on):
        src, amt = _amount_on(cid, p['employeeId'], code, on)
        if src is None:
            continue
        new.append(PayChangeBatchRow(batch_id=batch.pk, employee_id=p['employeeId'], before=amt,
                                     after=kept.get(p['employeeId'], amt)))
    PayChangeBatchRow.objects.bulk_create(new)
    _batches(cid).filter(pk=batch.pk).update(updated_at=Now())
    return batch_view(cid, _get(cid, batch_id))


ROW_COLUMNS = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'name', 'header': 'Employee'},
               {'key': 'before', 'header': 'Before'}, {'key': 'after', 'header': 'After'}]


def rows_csv(user: AuthUser, batch_id: str) -> dict:
    """GET …/<id>?format=csv: the rows to fill After in a spreadsheet (Rigo's Download)."""
    v = get_batch(user, batch_id)
    return {'format': 'csv', 'filename': f"mass-increment-{v['code'].lower()}", 'columns': ROW_COLUMNS, 'rows': v['rows']}


@transaction.atomic
def import_rows(user: AuthUser, batch_id: str, text_: str | None) -> dict:
    """POST …/<id>/rows/import: the downloaded file with After filled; matched by employee code."""
    _require(user)
    cid = company_id_of(user)
    batch = _draft(cid, batch_id)
    if not text_ or not text_.strip():
        raise BadRequestError('the file is empty')
    table = list(csv.reader(io.StringIO(text_.lstrip('﻿'))))
    head = [h.strip().lower() for h in table[0]]
    try:
        ci = next(i for i, h in enumerate(head) if h in ('employee code', 'empcode', 'emp code', 'code'))
        ai = next(i for i, h in enumerate(head) if h in ('after', 'new amount', 'amount'))
    except StopIteration:
        raise BadRequestError('the file needs the columns "Employee code" and "After"') from None
    ids = {r['employee__emp_code']: r['employee_id'] for r in PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk)
           .values('employee_id', 'employee__emp_code')}
    errors, filled = [], 0
    for n, row in enumerate(table[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        code_ = row[ci].strip() if ci < len(row) else ''
        raw = (row[ai].strip().replace(',', '') if ai < len(row) else '')
        if code_ not in ids:
            errors.append({'line': n, 'error': f'{code_ or "(blank)"} is not in this mass increment'})
            continue
        try:
            val = Decimal(raw).quantize(Decimal('0.01')) if raw else None
            if val is not None and val < 0:
                raise ValueError
        except (ArithmeticError, ValueError):
            errors.append({'line': n, 'error': f'{raw} is not an amount'})
            continue
        PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk, employee_id=ids[code_]).update(after=val)
        filled += 1
    if errors:
        transaction.set_rollback(True)
        return {'ok': False, 'filled': 0, 'errors': errors}
    _batches(cid).filter(pk=batch.pk).update(updated_at=Now())
    audit('import', 'pay_change_batch', actor_id=user.id, row_id=str(batch.pk), after={'filled': filled})
    return {'ok': True, 'filled': filled, 'errors': [], 'batch': batch_view(cid, _get(cid, batch_id))}


@transaction.atomic
def submit_batch(user: AuthUser, batch_id: str) -> dict:
    """POST …/<id>/submit: Rigo's Save and Approve: one approval for the whole batch (or applied now without four-eyes)."""
    _require(user)
    cid = company_id_of(user)
    batch = _draft(cid, batch_id)
    rows = list(PayChangeBatchRow.objects.for_company(cid).filter(batch_id=batch.pk).values('employee_id', 'before', 'after'))
    if not batch.effective:
        raise BadRequestError('set the effective date (step 2)')
    if not rows:
        raise BadRequestError('find the employees first (step 1)')
    if any(r['after'] is None for r in rows):
        raise BadRequestError('every employee needs an amount after')
    if not any(r['after'] != r['before'] for r in rows):
        raise BadRequestError('no amount changes')
    pay_heads._needs_reason(Decimal(0), {'reasonCode': batch.reason_code, 'note': batch.note})
    if user.employee_id and any(str(r['employee_id']) == str(user.employee_id) for r in rows):
        raise ForbiddenError('you are in this mass increment: another HR or payroll user must change your own pay')
    _batches(cid).filter(pk=batch.pk).update(step=4)
    return _submit(user, cid, _get(cid, batch_id))


@transaction.atomic
def cancel_batch(user: AuthUser, batch_id: str) -> dict:
    """POST …/<id>/cancel: drop a draft, or withdraw one waiting for approval."""
    from empora.workflow.service import cancel_workflow
    _require(user)
    cid = company_id_of(user)
    batch = _get(cid, batch_id)
    if batch.status not in (Status.DRAFT, Status.PENDING):
        raise ConflictError(f'this mass increment is {batch.get_status_display().lower()}')
    if batch.status == Status.PENDING:
        cancel_workflow(OBJECT_TYPE, str(batch.pk))
    _batches(cid).filter(pk=batch.pk).update(status=Status.CANCELLED, updated_at=Now())
    audit('cancel', 'pay_change_batch', actor_id=user.id, row_id=str(batch.pk), before={'status': batch.status})
    return {'ok': True}


def apply_increment(cid: str, batch: PayChangeBatch, rows: list[dict], actor_id: str, extra: dict) -> int:
    """Each changed row through PS-8's per-head change. Linked heads: recalculate (their formulas follow the new
    amount) or keep (each is held at its old amount as the person's own fixed amount from the effective month)."""
    code = batch.codes[0]
    on = batch.effective
    ym = pay_heads._month(on)
    linked = _linked(cid, code) if batch.linked_mode == 'keep' else []
    written = 0
    for r in rows:
        if r['after'] == r['before']:
            continue
        eid = str(r['employee_id'])
        src, _ = _amount_on(cid, eid, code, on)
        if src is None:
            raise ConflictError(f'{code} is no longer given to one of the employees on {on.isoformat()}: find the employees again')
        for ln in linked:
            lsrc, _ = _amount_on(cid, eid, ln['code'], on)
            if lsrc != 'structure' or r['before'] is None:
                continue
            if ln['rate'] is None:
                raise ConflictError(f"{ln['name']} ({ln['formula']}) cannot be kept at its old amount; choose Recalculate")
            old = (Decimal(r['before']) * Decimal(ln['rate'])).quantize(Decimal('0.01'))
            _keep_line(cid, eid, ln['code'], ym, old, batch, actor_id)
        after = f"{Decimal(r['after']):.2f}"
        if src == 'structure':
            value = {'op': 'head', 'employeeId': eid, 'code': code, 'from': on.isoformat(), 'amount': after, 'disable': False,
                     'reasonCode': batch.reason_code, 'note': batch.note}
        else:
            value = {'op': 'line', 'employeeId': eid, 'code': code, 'fromBsYear': ym[0], 'fromBsMonth': ym[1], 'amount': after,
                     'until': None, 'end': False, 'reasonCode': batch.reason_code, 'note': batch.note}
        pay_heads.apply_change(company_id=cid, employee_id=eid, value=value, actor_id=actor_id, extra_audit=extra)
        written += 1
    return written


def _keep_line(cid: str, eid: str, code: str, ym: tuple[int, int], amt: Decimal, batch: PayChangeBatch, actor_id: str) -> None:
    """A linked head held at a fixed amount from the month (pay_heads.with_lines pays it instead of the formula)."""
    own = SalaryAssignmentLine.objects.for_company(cid).filter(employee_id=eid, code=code)
    if own.exists():
        pay_heads.apply_change(company_id=cid, employee_id=eid, actor_id=actor_id, extra_audit={'batch': str(batch.pk), 'kept': True},
                               value={'op': 'line', 'employeeId': eid, 'code': code, 'fromBsYear': ym[0], 'fromBsMonth': ym[1],
                                      'amount': f'{amt:.2f}', 'until': None, 'end': False, 'reasonCode': batch.reason_code,
                                      'note': 'Kept at its amount before the mass increment'})
        return
    SalaryAssignmentLine.objects.create(employee_id=eid, code=code, amount=amt, from_bs_year=ym[0], from_bs_month=ym[1],
                                        reason_code=batch.reason_code, note='Kept at its amount before the mass increment',
                                        created_by_id=actor_id)
