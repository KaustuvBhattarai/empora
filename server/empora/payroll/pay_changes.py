"""
Pay change register (docs/rigo-parity/07-payroll-processing.md PP-13), as Rigo's Pay Changes: every change of pay, one
row per changed head, with the amount before and after, the reason, the posting month (the period whose window holds
the effective date) and the months of arrears it causes.

Approved changes come from the salary assignments in force (each row against the one before it, so a head appears
once per change) and from the heads given to one person alone (PS-8 lines); waiting and rejected ones from the salary
change requests.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import F
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.errors import ConflictError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (
    AppUser, PayChangeReason, PayrollRun, ProfileChangeRequest, SalaryAssignment, SalaryAssignmentLine, SalaryComponent,
)

from .serializers import text

SOURCE_STRUCTURE, SOURCE_OWN = 'Salary structure', 'Individual Assignment'


def _amt(v) -> Decimal | None:
    return None if v in (None, '') else Decimal(str(v)).quantize(Decimal('0.01'))


def _s(v: Decimal | None) -> str | None:
    return None if v is None else f'{v:.2f}'


def posting_month(effective: str) -> dict:
    bs = ad_to_bs(effective)
    return {'bsYear': bs.year, 'bsMonth': bs.month, 'label': bs_month_name(bs.year, bs.month)}


def locked_periods(company_id: str) -> list[tuple[date, date, date | None]]:
    """(start, end, locked at) of the locked regular runs."""
    return list(PayrollRun.objects.for_company(company_id)
                .filter(run_type=PayrollRun.RunType.REGULAR, locked_at__isnull=False)
                .values_list('period__start_ad', 'period__end_ad', 'locked_at'))


def arrears_months(locked, effective: str, made_at) -> int:
    """Locked regular months the change reaches back into: they paid the old amount, so the change is owed as arrears."""
    eff = date.fromisoformat(effective)
    return sum(1 for start, end, at in locked if end >= eff and (made_at is None or at is None or at < made_at))


def approved_rows(company_id: str, *, from_: str | None = None, to: str | None = None, employee_ids=None,
                  code: str | None = None) -> list[dict]:
    """The approved changes effective inside [from_, to] (both optional), one per changed head."""
    names = dict(SalaryComponent.objects.for_company(company_id).values_list('code', 'name_en'))
    reasons = dict(PayChangeReason.objects.for_company(company_id).values_list('code', 'name'))
    locked = locked_periods(company_id)
    qs = SalaryAssignment.objects.for_company(company_id)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    chains: dict[str, list] = {}
    for a in (qs.order_by('employee_id', 'valid')
              .values('employee_id', 'valid', 'base_amounts', 'disabled_codes', 'reason_code', 'note', 'created_at', 'created_by',
                      'wage_basis', 'wage_rate', emp_code=F('employee__emp_code'),
                      name_en=F('employee__name_en'))):
        chains.setdefault(str(a['employee_id']), []).append(a)
    out: list[dict] = []

    def add(emp, eff, head, before, after, reason, note, made_at, source, row_id):
        if from_ and eff < from_ or to and eff > to or code and head != code:
            return
        out.append({'id': row_id, 'employeeId': emp['employee_id'] if isinstance(emp['employee_id'], str) else str(emp['employee_id']),
                    'empCode': emp['emp_code'], 'name': emp['name_en'], 'effective': eff, 'effectiveBs': posting_month(eff)['label'],
                    'code': head, 'head': names.get(head, head), 'before': _s(before), 'after': _s(after),
                    'difference': _s((after or Decimal(0)) - (before or Decimal(0))),
                    'reasonCode': reason, 'reason': reasons.get(reason, reason) if reason else ('Initial Pay' if before is None else None),
                    'note': note, 'postingMonth': posting_month(eff), 'arrearsMonths': arrears_months(locked, eff, made_at),
                    'source': source, 'state': 'approved', 'createdAt': made_at.isoformat() if made_at else None})

    for eid, chain in chains.items():
        prev = None
        for a in chain:
            eff = a['valid'].lower.isoformat()
            off = set(a['disabled_codes'] or [])
            cur = {k: (None if k in off else _amt(v)) for k, v in (a['base_amounts'] or {}).items()}
            old = {} if prev is None else {k: (None if k in set(prev['disabled_codes'] or []) else _amt(v))
                                           for k, v in (prev['base_amounts'] or {}).items()}
            for head in sorted(set(cur) | set(old)):
                b, n = old.get(head), cur.get(head)
                if prev is not None and b == n:
                    continue
                if prev is None and n is None:
                    continue
                add(a, eff, head, b if prev is not None else None, n if n is not None else Decimal(0), a['reason_code'], a['note'],
                    a['created_at'], SOURCE_STRUCTURE, f'a:{eid}:{eff}:{head}')
            if prev is not None and (a['wage_basis'] != prev['wage_basis'] or _amt(a['wage_rate']) != _amt(prev['wage_rate'])):
                add(a, eff, 'WAGE_RATE', _amt(prev['wage_rate']), _amt(a['wage_rate']), a['reason_code'], a['note'], a['created_at'],
                    SOURCE_STRUCTURE, f'a:{eid}:{eff}:WAGE_RATE')
            prev = a

    lines = SalaryAssignmentLine.objects.for_company(company_id)
    if employee_ids is not None:
        lines = lines.filter(employee_id__in=list(employee_ids))
    last: dict[tuple[str, str], Decimal | None] = {}
    for ln in (lines.order_by('employee_id', 'code', 'from_bs_year', 'from_bs_month', 'created_at')
               .values('id', 'employee_id', 'code', 'amount', 'from_bs_year', 'from_bs_month', 'reason_code', 'note', 'created_at',
                       emp_code=F('employee__emp_code'), name_en=F('employee__name_en'))):
        key = (str(ln['employee_id']), ln['code'])
        eff = bs_month_bounds(ln['from_bs_year'], ln['from_bs_month'])['startAd']
        before = last.get(key)
        after = _amt(ln['amount'])
        last[key] = after
        if after is None and before is None:
            continue  # assigned with no amount yet (PS-8 Assign): nothing is paid, so it is not a change of pay
        add(ln, eff, ln['code'], before, after if after is not None else Decimal(0), ln['reason_code'], ln['note'], ln['created_at'],
            SOURCE_OWN, f"l:{ln['id']}")
    out.sort(key=lambda r: (r['effective'], r['empCode'] or '', r['code']), reverse=True)
    return out


def count_changes(company_id: str, from_: str, to: str) -> int:
    """The Overview's "Pay changes" count: approved changes effective in the period (the register's rows for it)."""
    return len(approved_rows(company_id, from_=from_, to=to))


# ---------------------------------------------------------------- waiting and rejected changes (salary change requests)

def _before_on(company_id: str, employee_id: str, code: str, on: str) -> Decimal | None:
    from . import pay_heads
    at = pay_heads._in_force(pay_heads._rows(company_id, employee_id), date.fromisoformat(on))
    if not at or code in (at.disabled_codes or []):
        return None
    return _amt((at.base_amounts or {}).get(code))


def _request_heads(company_id: str, employee_id: str, value: dict) -> list[tuple[str, str, Decimal | None, Decimal | None]]:
    """(effective, head, before, after) of one salary change request's value."""
    op = value.get('op')
    if op == 'head':
        eff = value['from']
        return [(eff, value['code'], _before_on(company_id, employee_id, value['code'], eff),
                 Decimal(0) if value.get('disable') else _amt(value.get('amount')))]
    if op == 'line':
        eff = bs_month_bounds(int(value['fromBsYear']), int(value['fromBsMonth']))['startAd']
        prev = (SalaryAssignmentLine.objects.for_company(company_id).filter(employee_id=employee_id, code=value['code'])
                .order_by('-from_bs_year', '-from_bs_month').values_list('amount', flat=True).first())
        return [(eff, value['code'], _amt(prev), Decimal(0) if value.get('end') else _amt(value.get('amount')))]
    eff = value.get('from')
    if not eff:
        return []
    out = []
    for code, v in sorted((value.get('baseAmounts') or {}).items()):
        b, n = _before_on(company_id, employee_id, code, eff), _amt(v)
        if b != n:
            out.append((eff, code, b, n))
    return out


def request_rows(company_id: str, statuses, *, requested_by: str | None = None) -> list[dict]:
    from empora.people.change_requests import decrypt_payload, instance_id_of
    from empora.workflow.service import approvers_for, get_instance
    names = dict(SalaryComponent.objects.for_company(company_id).values_list('code', 'name_en'))
    reasons = dict(PayChangeReason.objects.for_company(company_id).values_list('code', 'name'))
    locked = locked_periods(company_id)
    qs = ProfileChangeRequest.objects.for_company(company_id).filter(section='salary', status__in=list(statuses))
    if requested_by:
        qs = qs.filter(requested_by_id=requested_by)
    users: dict[str, str] = {}
    cache: dict = {}
    out = []
    for r in qs.order_by('-created_at').values('id', 'company_id', 'employee_id', 'status', 'summary', 'payload_enc', 'created_at',
                                               'decision_reason', emp_code=F('employee__emp_code'), name_en=F('employee__name_en')):
        value = decrypt_payload(r)
        waiting_on: list[str] = []
        if r['status'] == ProfileChangeRequest.Status.PENDING:
            inst_id = instance_id_of(r)
            inst = get_instance(inst_id) if inst_id else None
            if inst and 0 <= inst['current_step'] < len(inst['steps'] or []):
                step = inst['steps'][inst['current_step']]
                ids = approvers_for(company_id, str(r['employee_id']), step, cache)
                missing = [i for i in ids if i not in users]
                if missing:
                    users.update({str(u['id']): u['name'] for u in AppUser.objects.filter(pk__in=missing).values('id', 'name')})
                waiting_on = [users.get(i, 'Approver') for i in ids]
        state = 'pending' if r['status'] == ProfileChangeRequest.Status.PENDING else str(r['status'])
        for eff, head, before, after in _request_heads(company_id, str(r['employee_id']), value):
            out.append({'id': f"r:{r['id']}:{head}", 'requestId': str(r['id']), 'employeeId': str(r['employee_id']),
                        'empCode': r['emp_code'], 'name': r['name_en'], 'effective': eff, 'effectiveBs': posting_month(eff)['label'],
                        'code': head, 'head': names.get(head, head), 'before': _s(before), 'after': _s(after),
                        'difference': _s((after or Decimal(0)) - (before or Decimal(0))), 'reasonCode': value.get('reasonCode'),
                        'reason': reasons.get(value.get('reasonCode')) if value.get('reasonCode') else None,
                        'note': value.get('note'), 'postingMonth': posting_month(eff),
                        'arrearsMonths': arrears_months(locked, eff, None),
                        'source': SOURCE_OWN if value.get('op') == 'line' else SOURCE_STRUCTURE, 'state': state,
                        'waitingOn': waiting_on, 'decisionReason': r['decision_reason'],
                        'createdAt': r['created_at'].isoformat()})
    return out


# ---------------------------------------------------------------- the register (API)

STATES = ('requested', 'pending', 'approved', 'rejected', 'mass')
COLUMNS = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'name', 'header': 'Employee'},
           {'key': 'effective', 'header': 'Effective (AD)'}, {'key': 'effectiveBs', 'header': 'Effective (BS month)'},
           {'key': 'head', 'header': 'Head'}, {'key': 'before', 'header': 'Before'}, {'key': 'after', 'header': 'After'},
           {'key': 'difference', 'header': 'Difference'}, {'key': 'reason', 'header': 'Reason'},
           {'key': 'posting', 'header': 'Posting month'}, {'key': 'arrearsMonths', 'header': 'Arrears months'},
           {'key': 'state', 'header': 'State'}]


class PayChangesQueryIn(serializers.Serializer):
    state = serializers.ChoiceField(STATES, default='approved')
    period = serializers.RegexField(r'^\d{4}-\d{2}$', required=False)
    branch = serializers.UUIDField(required=False)
    department = serializers.UUIDField(required=False)
    code = serializers.CharField(max_length=40, required=False)
    source = serializers.ChoiceField(('structure', 'individual'), required=False)
    format = serializers.ChoiceField(('json', 'csv'), default='json')

    def get_fields(self):
        return {**super().get_fields(), 'from': IsoDateField(required=False), 'to': IsoDateField(required=False)}


class CancelIn(serializers.Serializer):
    reason = text(trim=True, min=3, max=300)


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def _placed(company_id: str, branch: str | None, department: str | None) -> set[str] | None:
    if not branch and not department:
        return None
    from empora.db.models import EmployeeAssignment
    from empora.core.clock import npt_today
    at = EmployeeAssignment.objects.for_company(company_id).filter(valid__contains=npt_today())
    if branch:
        at = at.filter(branch_id=branch)
    if department:
        at = at.filter(org_unit_id=department)
    return {str(i) for i in at.values_list('employee_id', flat=True)}


def list_changes(user: AuthUser, query: dict) -> dict:
    """GET /payroll/pay-changes: the register, by state, with Rigo's filters; format=csv downloads the same rows."""
    _require(user)
    q = plain(validate(PayChangesQueryIn, query))
    cid = company_id_of(user)
    from_, to = q.get('from'), q.get('to')
    if q.get('period'):
        y, m = (int(x) for x in q['period'].split('-'))
        b = bs_month_bounds(y, m)
        from_, to = max(from_ or b['startAd'], b['startAd']), min(to or b['endAd'], b['endAd'])
    who = _placed(cid, q.get('branch'), q.get('department'))
    batches: list[dict] = []
    if q['state'] == 'approved':
        rows = approved_rows(cid, from_=from_, to=to, employee_ids=who, code=q.get('code'))
    elif q['state'] == 'mass':
        from .pay_batches import batch_list
        batches = batch_list(cid)
        rows = []
    else:
        statuses = {'requested': ['pending'], 'pending': ['pending'], 'rejected': ['rejected']}[q['state']]
        rows = request_rows(cid, statuses, requested_by=user.id if q['state'] == 'requested' else None)
        rows = [r for r in rows if (not from_ or r['effective'] >= from_) and (not to or r['effective'] <= to)
                and (who is None or r['employeeId'] in who) and (not q.get('code') or r['code'] == q['code'])]
    if q.get('source'):
        want = SOURCE_STRUCTURE if q['source'] == 'structure' else SOURCE_OWN
        rows = [r for r in rows if r['source'] == want]
    if q['format'] == 'csv':
        return {'format': 'csv', 'filename': f"pay-changes-{q['state']}", 'columns': COLUMNS,
                'rows': [{**r, 'posting': r['postingMonth']['label']} for r in rows]}
    return {'format': 'json', 'state': q['state'], 'rows': rows, 'batches': batches}


def _approved_one(cid: str, id_: str) -> dict:
    parts = id_.split(':')
    if parts[0] == 'a' and len(parts) == 4:
        rows = approved_rows(cid, from_=parts[2], to=parts[2], employee_ids=[parts[1]], code=parts[3])
    elif parts[0] == 'l' and len(parts) == 2:
        eid = SalaryAssignmentLine.objects.for_company(cid).filter(pk=parse_uuid(parts[1])).values_list('employee_id', flat=True).first()
        rows = approved_rows(cid, employee_ids=[eid]) if eid else []
    else:
        rows = []
    row = next((r for r in rows if r['id'] == id_), None)
    if not row:
        raise NotFoundError('pay change not found')
    return row


def change_detail(user: AuthUser, id_: str) -> dict:
    """GET /payroll/pay-changes/<id>: the change with every head changed on the same date (the view sheet)."""
    _require(user)
    cid = company_id_of(user)
    if id_.startswith('r:'):
        req = id_.split(':')[1]
        rows = [r for r in request_rows(cid, ['pending', 'rejected', 'approved']) if r['requestId'] == req]
        if not rows:
            raise NotFoundError('pay change not found')
        return {'change': rows[0], 'heads': rows, 'requestId': req}
    row = _approved_one(cid, id_)
    same = [r for r in approved_rows(cid, from_=row['effective'], to=row['effective'], employee_ids=[row['employeeId']])
            if r['source'] == row['source']]
    return {'change': row, 'heads': same, 'requestId': None}


def cancel_change(user: AuthUser, id_: str, body: dict) -> dict:
    """POST /payroll/pay-changes/<id>/cancel {reason}: Rigo's "Pay Change - Cancellation". An approved change whose month
    is not locked is withdrawn (a change back to the amount before it, through maker-checker); after lock it is refused:
    record a new change back instead, which is paid as arrears."""
    from empora.core.auth import assert_not_self
    from . import pay_heads, salary_history
    _require(user)
    b = plain(validate(CancelIn, body))
    cid = company_id_of(user)
    row = _approved_one(cid, id_)
    eid = row['employeeId']
    assert_not_self(user, eid, 'another HR or payroll user must change your own pay')
    through = salary_history.locked_pay_through(cid, eid)
    if through is not None and row['effective'] <= through.isoformat():
        raise ConflictError(f"pay for {row['postingMonth']['label']} is locked, so this change cannot be cancelled: record a new change "
                            f"back to {row['before'] or 'the amount before'} instead; the difference is paid as arrears")
    if row['before'] is None and row['source'] == SOURCE_STRUCTURE:
        raise ConflictError('this is the first salary of the head; set the salary again in Employee salaries instead')
    note = f"Pay Change - Cancellation: {b['reason']}"
    comps = pay_heads._components(cid)
    c = comps.get(row['code']) or {'code': row['code'], 'name_en': row['head']}
    start = date.fromisoformat(row['effective'])
    if row['source'] == SOURCE_STRUCTURE:
        value = {'op': 'head', 'employeeId': eid, 'code': row['code'], 'from': row['effective'], 'amount': row['before'],
                 'disable': False, 'reasonCode': None, 'note': note, 'cancels': id_}
    else:
        bs = ad_to_bs(row['effective'])
        value = {'op': 'line', 'employeeId': eid, 'code': row['code'], 'fromBsYear': bs.year, 'fromBsMonth': bs.month,
                 'amount': row['before'], 'until': None, 'end': row['before'] is None, 'reasonCode': None, 'note': note,
                 'cancels': id_}
    changes = pay_heads._changes(c, row['after'], row['before'] or '0.00', start, 'Pay Change - Cancellation', b['reason'])
    out = pay_heads._submit(user, cid, eid, value, changes, start)
    audit('cancel', 'pay_change', actor_id=user.id, row_id=eid, after={'change': id_, 'reason': b['reason'],
                                                                         'pending': bool(out.get('pending'))})
    return out
