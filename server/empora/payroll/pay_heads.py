"""
Per-head pay on the employee record (docs/rigo-parity/08-payroll-setup.md PS-8), as Rigo's Pay & Benefits.

* Incomes and Deductions, each Active or Disabled. A head of the person's salary structure is paid from the salary
  assignment (its amount in base_amounts); a head given to the person alone (Rigo's Assign Income and Assign
  Deduction) is a salary_assignment_line, from a BS month and optionally until one.
* Add Pay (Rigo's Pay Review, or Initial Pay for a head with no amount yet) changes one head from a date, with Rigo's
  event reason and a note. A structure head is changed by writing the assignment in force on that date again with
  only that head changed, and every later assignment likewise, so later changes of other heads stay; percent heads
  follow from their formulas. It goes through the same rules as any salary: with four-eyes on (people.policy
  .makerChecker) or when it changes pay already locked, it waits for another HR user, who sees the head, before,
  after, reason and note; a backdated change is paid or recovered by an arrears run.
* Disable stops a head from a BS month (Basic cannot be disabled; computed heads have no actions, as in Rigo).
* History lists each change of one head: date, event reason, before and after.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import localcontext

from django.db import connection, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds
from engines.payroll.compute import BUILTIN, ONE_OFF
from engines.payroll.numeric import ENGINE_CONTEXT, D

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (Employee, PayChangeReason, SalaryAssignment, SalaryAssignmentLine, SalaryComponent,
                              SalaryStructureVersion)

from . import salary_history
from .numbers import fx
from .serializers import amount, bs_month, text

# Rigo's event reasons of a Salary Change at HKU, in Rigo's order (migration 0112 seeds the same).
REASONS = (('CONFIRMATION', 'Confirmation'), ('RENEWAL', 'Renewal'), ('PROMOTION', 'Promotion'), ('OTHER', 'Other'),
           ('RE_APPOINTMENT', 'Re-Appointment'), ('SALARY_REVISED', 'Salary Revised'), ('REMANAGED', 'Remanaged'),
           ('CONTRACT_RENEWAL', 'Contract renewal'), ('APPOINTMENT', 'Appointment'), ('TRANSFER', 'Transfer'),
           ('ASSIGNMENT', 'Assignment'), ('ANNUAL_INCREMENT', 'Annual Increment'), ('INCREMENT', 'Increment'),
           ('INTER_DEPT_TRANSFER', 'Inter Dept Transfer'), ('EXTENSION', 'Extension'))
Type = SalaryComponent.Type
INCOME = (Type.EARNING, Type.EMPLOYER_CONTRIBUTION)
LINE_TYPES = (Type.EARNING, Type.EMPLOYER_CONTRIBUTION, Type.DEDUCTION)
# Lines a pay run works out on its own and that the record does not list (tax, totals, loans have their own page).
HIDDEN = frozenset({'GROSS', 'TAXABLE', 'TDS', 'LOAN', 'ROUNDING'})
VARIABLE_BUILTIN = frozenset({'OT'})
# Paid by a run, an input or a settlement month by month, never a standing amount: listed with no actions.
ONE_TIME = (ONE_OFF | {'NOTICE_DEDUCTION'}) - VARIABLE_BUILTIN
_PERCENT = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*\*\s*(\d+(?:\.\d+)?)\s*$')


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def seed_pay_change_reasons(company_id: str) -> dict[str, int]:
    have = set(PayChangeReason.objects.for_company(company_id).values_list('code', flat=True))
    new = [PayChangeReason(company_id=company_id, code=c, name=n, sort_order=i) for i, (c, n) in enumerate(REASONS, 1) if c not in have]
    PayChangeReason.objects.bulk_create(new, ignore_conflicts=True)
    return {'reasons': len(new)}


def ensure_pay_change_defaults(company_id: str, actor_id: str | None = None) -> dict[str, int]:
    """A company with no pay change reason yet (one created before PS-8) gets Rigo's 15 on first use, as a new company
    gets them when it is created (payroll/seeds.py). Idempotent and audited; a company with any reason keeps its list."""
    cid = str(company_id)
    if PayChangeReason.objects.for_company(cid).exists():
        return {'reasons': 0}
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', [f'pay-change-defaults:{cid}'])
        if PayChangeReason.objects.for_company(cid).exists():
            return {'reasons': 0}
        out = seed_pay_change_reasons(cid)
        if out['reasons']:
            audit('seed_defaults', 'pay_change_reason', actor_id=actor_id, row_id=cid,
                  after={'reasons': [code for code, _ in REASONS], 'added': out['reasons']})
    return out


# ---------------------------------------------------------------- months and the timeline

def _month(d: date) -> tuple[int, int]:
    b = ad_to_bs(d)
    return b.year, b.month


def _month_start(y: int, m: int) -> date:
    return date.fromisoformat(str(bs_month_bounds(y, m)['startAd']))


def _prev(y: int, m: int) -> tuple[int, int]:
    return (y - 1, 12) if m == 1 else (y, m - 1)


def _label(y: int | None, m: int | None) -> str | None:
    return bs_month_name(y, m) if y and m else None


def _rows(company_id: str, employee_id: str) -> list[SalaryAssignment]:
    """The person's salary assignments in force, oldest first."""
    return sorted(SalaryAssignment.objects.for_company(company_id).filter(employee_id=employee_id), key=lambda r: r.valid.lower or date.min)


def _in_force(rows: list[SalaryAssignment], on: date) -> SalaryAssignment | None:
    for r in rows:
        if (r.valid.lower is None or r.valid.lower <= on) and (r.valid.upper is None or r.valid.upper > on):
            return r
    return None


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return D(a) == D(b)


def _components(company_id: str) -> dict[str, dict]:
    return {c['code']: c for c in SalaryComponent.objects.for_company(company_id)
            .values('code', 'name_en', 'type', 'formula', 'active', 'sort_order')}


def _structure_codes(company_id: str, version_id) -> list[str]:
    v = (SalaryStructureVersion.objects.for_company(company_id).filter(pk=version_id).values_list('components', flat=True).first())
    return [c['code'] for c in v or []]


def _method(c: dict, amount_) -> tuple[str, str | None]:
    """Rigo's type of a head (Fixed, Percentage, Variable; computed lines are Computed) and its rate."""
    if c['code'] in VARIABLE_BUILTIN:
        return 'Variable', None
    if c['code'] in ONE_TIME:
        return 'One Time Pay', None
    if c['code'] in BUILTIN:
        return 'Computed', None
    if c['formula']:
        m = _PERCENT.match(c['formula'])
        if m:
            with localcontext(ENGINE_CONTEXT):
                pct = (D(m.group(2)) * 100).normalize()
            return 'Percentage', f'{pct:f}% of {m.group(1)}'
        return 'Percentage', c['formula']
    return ('Fixed', None) if amount_ is not None else ('Variable', None)


def _editable(c: dict) -> bool:
    """A head HR sets an amount for: no formula, not worked out by the pay run."""
    return not c['formula'] and c['code'] not in BUILTIN and c['code'] not in ONE_TIME


# ---------------------------------------------------------------- the record

def _since(rows: list[SalaryAssignment], cur: SalaryAssignment, code: str) -> date | None:
    """The date the head's present amount (or state) took effect."""
    i = rows.index(cur)
    amt, off = cur.base_amounts.get(code), code in (cur.disabled_codes or [])
    since = cur.valid.lower
    for r in reversed(rows[:i]):
        if _same(r.base_amounts.get(code), amt) and (code in (r.disabled_codes or [])) == off:
            since = r.valid.lower
        else:
            break
    return since


def _lines(company_id: str, employee_id: str, code: str | None = None) -> list[SalaryAssignmentLine]:
    qs = SalaryAssignmentLine.objects.for_company(company_id).filter(employee_id=employee_id)
    if code:
        qs = qs.filter(code=code)
    return list(qs.order_by('code', 'from_bs_year', 'from_bs_month'))


def _covers(ln: SalaryAssignmentLine, ym: tuple[int, int]) -> bool:
    return (ln.from_bs_year, ln.from_bs_month) <= ym and (ln.to_bs_year is None or (ln.to_bs_year, ln.to_bs_month) >= ym)


def employee_pay(user: AuthUser, employee_id: str) -> dict:
    """GET /payroll/employees/<id>/pay: Rigo's Pay & Benefits: the incomes and deductions with type, source, rate,
    amount and state; the heads that can be assigned; the event reasons."""
    _require(user)
    cid = company_id_of(user)
    emp = (Employee.objects.for_company(cid).filter(pk=parse_uuid(employee_id))
           .values('id', 'emp_code', 'name_en', 'join_date', 'exit_date').first())
    if not emp:
        raise NotFoundError('employee not found')
    eid = str(emp['id'])
    comps = _components(cid)
    today = npt_today()
    rows = _rows(cid, eid)
    cur = _in_force(rows, today) or (rows[-1] if rows else None)
    heads: list[dict] = []
    in_structure: list[str] = []
    structure = None
    if cur:
        in_structure = _structure_codes(cid, cur.structure_version_id)
        structure = (SalaryStructureVersion.objects.for_company(cid).filter(pk=cur.structure_version_id)
                     .values('structure__name_en', 'version').first())
        for code in in_structure:
            c = comps.get(code)
            if not c or c['type'] not in LINE_TYPES or code in HIDDEN or not c['active']:
                continue
            amt = cur.base_amounts.get(code)
            off = code in (cur.disabled_codes or [])
            method, rate = _method(c, amt)
            ok = _editable(c) and not off and not (code == 'BASIC' and cur.wage_basis != 'monthly')
            since = _since(rows, cur, code)
            heads.append({'code': code, 'name': c['name_en'], 'kind': 'income' if c['type'] in INCOME else 'deduction',
                          'type': method, 'rate': rate, 'source': 'Salary structure', 'line': False,
                          'amount': fx(amt) if amt is not None else None, 'state': 'disabled' if off else 'enabled',
                          'from': since.isoformat() if since else None, 'fromLabel': _label(*_month(since)) if since else None,
                          'to': None, 'toLabel': None, 'canRevise': ok, 'canDisable': ok and code != 'BASIC', 'canRemove': False,
                          'sortOrder': c['sort_order']})
    now = _month(today)
    by_code: dict[str, list[SalaryAssignmentLine]] = {}
    for ln in _lines(cid, eid):
        by_code.setdefault(ln.code, []).append(ln)
    for code, lns in by_code.items():
        c = comps.get(code)
        if not c:
            continue
        running = [ln for ln in lns if ln.to_bs_year is None or (ln.to_bs_year, ln.to_bs_month) >= now]
        ln = next((x for x in running if _covers(x, now)), running[0] if running else lns[-1])
        off = not running
        method, rate = _method(c, ln.amount)
        never_paid = all(x.amount is None for x in lns)
        heads.append({'code': code, 'name': c['name_en'], 'kind': 'income' if c['type'] in INCOME else 'deduction',
                      'type': method, 'rate': rate, 'source': 'Individual Assignment', 'line': True,
                      'amount': fx(ln.amount) if ln.amount is not None else None, 'state': 'disabled' if off else 'enabled',
                      'from': _month_start(ln.from_bs_year, ln.from_bs_month).isoformat(),
                      'fromLabel': _label(ln.from_bs_year, ln.from_bs_month), 'to': None if ln.to_bs_year is None else
                      (_month_start(*_next(ln.to_bs_year, ln.to_bs_month)) - timedelta(days=1)).isoformat(),
                      'toLabel': _label(ln.to_bs_year, ln.to_bs_month),
                      'canRevise': not off and not c['formula'], 'canDisable': not off, 'canRemove': never_paid,
                      'sortOrder': c['sort_order']})
    heads.sort(key=lambda h: (h['sortOrder'], h['code']))
    taken = set(in_structure) | set(by_code)
    assignable = [{'code': c['code'], 'name': c['name_en'], 'kind': 'income' if c['type'] in INCOME else 'deduction',
                   'method': 'Percent Amount' if c['formula'] else 'Fixed Amount'}
                  for c in sorted(comps.values(), key=lambda c: (c['sort_order'], c['code']))
                  if c['active'] and c['type'] in LINE_TYPES and c['code'] not in taken and c['code'] not in BUILTIN and c['code'] not in ONE_TIME
                  and c['code'] not in HIDDEN]
    ensure_pay_change_defaults(cid, user.id)
    reasons = list(PayChangeReason.objects.for_company(cid).filter(active=True).order_by('sort_order', 'name').values('code', 'name'))
    return {'employee': {'id': eid, 'empCode': emp['emp_code'], 'name': emp['name_en']},
            'assignment': None if not cur else {
                'from': cur.valid.lower.isoformat() if cur.valid.lower else None, 'structure': structure and structure['structure__name_en'],
                'version': structure and structure['version'], 'wageBasis': cur.wage_basis},
            'incomes': [h for h in heads if h['kind'] == 'income'], 'deductions': [h for h in heads if h['kind'] == 'deduction'],
            'assignable': assignable, 'reasons': reasons, 'month': {'bsYear': now[0], 'bsMonth': now[1], 'label': _label(*now)}}


def _next(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


# ---------------------------------------------------------------- changes

class ReviseIn(serializers.Serializer):
    code = text(min=1, max=60)
    amount = amount()
    reasonCode = text(max=60, required=False, null=True)
    note = text(max=1000, trim=True, required=False, null=True)
    # A head given to the person alone may also stop after a month (a deduction with an end month).
    untilBsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False, allow_null=True)
    untilBsMonth = bs_month(required=False, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


class DisableIn(serializers.Serializer):
    code = text(min=1, max=60)
    fromBsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    fromBsMonth = bs_month()
    reasonCode = text(max=60, required=False, null=True)
    note = text(max=1000, trim=True, required=False, null=True)


class AssignIn(serializers.Serializer):
    codes = serializers.ListField(child=text(min=1, max=60), min_length=1, max_length=100)
    fromBsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    fromBsMonth = bs_month(required=False)


class RemoveIn(serializers.Serializer):
    code = text(min=1, max=60)


def _employee(user: AuthUser, employee_id: str) -> tuple[str, dict]:
    cid = company_id_of(user)
    emp = Employee.objects.for_company(cid).filter(pk=parse_uuid(employee_id)).values('id', 'emp_code', 'name_en').first()
    if not emp:
        raise NotFoundError('employee not found')
    assert_not_self(user, emp['id'], 'another HR or payroll user must change your own pay')
    return cid, emp


def _reason(cid: str, code: str | None) -> str | None:
    if not code:
        return None
    name = PayChangeReason.objects.for_company(cid).filter(code=code).values_list('name', flat=True).first()
    if not name:
        raise BadRequestError(f'{code} is not an event reason of this company')
    return name


def revise_head(user: AuthUser, employee_id: str, body: dict) -> dict:
    """POST …/pay/revise: Rigo's Add Pay. Pay Review (the head has an amount: event reason and note needed) or Initial
    Pay (no amount yet)."""
    _require(user)
    b = plain(validate(ReviseIn, body))
    cid, emp = _employee(user, employee_id)
    eid = str(emp['id'])
    comps = _components(cid)
    c = comps.get(b['code'])
    if not c or not c['active']:
        raise NotFoundError(f"{b['code']} is not an active pay head")
    start = date.fromisoformat(str(b['from']))
    reason = _reason(cid, b.get('reasonCode'))
    rows = _rows(cid, eid)
    at = _in_force(rows, start)
    lines = _lines(cid, eid, b['code'])
    until = (b['untilBsYear'], b['untilBsMonth']) if b.get('untilBsYear') and b.get('untilBsMonth') else None
    if at and b['code'] in _structure_codes(cid, at.structure_version_id):
        if not _editable(c):
            raise BadRequestError(f"{c['name_en']} is worked out by the pay run; it has no amount to change")
        if b['code'] in (at.disabled_codes or []):
            raise ConflictError(f"{c['name_en']} is disabled from {at.valid.lower}; it cannot be changed")
        if b['code'] == 'BASIC' and at.wage_basis != 'monthly':
            raise BadRequestError('a daily or hourly wage pays Basic from its rate: change the rate in Employee salaries')
        if until:
            raise BadRequestError('a head of the salary structure has no end month: disable it from the month after instead')
        before = at.base_amounts.get(b['code'])
        _needs_reason(before, b)
        if before is not None and _same(before, b['amount']):
            raise ConflictError(f"{c['name_en']} is already {fx(before)} on {start.isoformat()}")
        value = {'op': 'head', 'employeeId': eid, 'code': b['code'], 'from': start.isoformat(), 'amount': fx(b['amount']),
                 'disable': False, 'reasonCode': b.get('reasonCode'), 'note': b.get('note')}
        changes = _changes(c, before, fx(b['amount']), start, reason, b.get('note'))
        return _submit(user, cid, eid, value, changes, start)
    if lines:
        ym = _month(start)
        cover = next((ln for ln in lines if _covers(ln, ym)), None)
        before = cover.amount if cover else None
        _needs_reason(before, b)
        if c['formula']:
            raise BadRequestError(f"{c['name_en']} is worked out from its formula; it has no amount to change")
        if until and until < ym:
            raise BadRequestError('the end month is before the month the change takes effect')
        month_start = _month_start(*ym)
        value = {'op': 'line', 'employeeId': eid, 'code': b['code'], 'fromBsYear': ym[0], 'fromBsMonth': ym[1],
                 'amount': fx(b['amount']), 'until': list(until) if until else None, 'end': False,
                 'reasonCode': b.get('reasonCode'), 'note': b.get('note')}
        changes = _changes(c, before, fx(b['amount']), month_start, reason, b.get('note'))
        if until:
            changes.append({'field': 'until', 'label': 'Until', 'from': None, 'to': _label(*until)})
        return _submit(user, cid, eid, value, changes, month_start)
    if not at and not rows:
        raise ConflictError('this employee has no salary yet: set one in Employee salaries first')
    raise BadRequestError(f"{c['name_en']} is not one of this employee's heads: assign it first")


def _needs_reason(before, b: dict) -> None:
    """Rigo's Pay Review needs an event reason and a note; Initial Pay (no amount yet) needs neither."""
    if before is not None and (not b.get('reasonCode') or not (b.get('note') or '').strip()):
        raise BadRequestError('a pay review needs its event reason and a note')


def _changes(c: dict, before, after, start: date, reason: str | None, note: str | None) -> list[dict]:
    out = [{'field': c['code'], 'label': c['name_en'], 'from': None if before is None else fx(before), 'to': after},
           {'field': 'from', 'label': 'Effective from', 'from': None, 'to': start.isoformat()}]
    if reason:
        out.append({'field': 'reason', 'label': 'Event reason', 'from': None, 'to': reason})
    if (note or '').strip():
        out.append({'field': 'note', 'label': 'Note', 'from': None, 'to': note.strip()})
    return out


def disable_head(user: AuthUser, employee_id: str, body: dict) -> dict:
    """POST …/pay/disable: the head is paid nothing from the month on. Basic cannot be disabled (Rigo)."""
    _require(user)
    b = plain(validate(DisableIn, body))
    cid, emp = _employee(user, employee_id)
    eid = str(emp['id'])
    value, changes, start = disable_value(cid, eid, b['code'], (b['fromBsYear'], b['fromBsMonth']), b.get('reasonCode'), b.get('note'))
    return _submit(user, cid, eid, value, changes, start)


def disable_value(cid: str, eid: str, code: str, ym: tuple[int, int], reason_code: str | None,
                  note: str | None) -> tuple[dict, list[dict], date]:
    """The change that stops one head from the month (also used by the reset income rule, PS-26), its readable lines
    and the date it starts; refused when the person is not paid the head then."""
    if code == 'BASIC':
        raise BadRequestError('Basic Salary cannot be disabled')
    c = _components(cid).get(code)
    if not c:
        raise NotFoundError(f'{code} is not a pay head')
    start = _month_start(*ym)
    reason = _reason(cid, reason_code)
    at = _in_force(_rows(cid, eid), start)
    if at and code in _structure_codes(cid, at.structure_version_id):
        if not _editable(c):
            raise BadRequestError(f"{c['name_en']} is worked out by the pay run; it cannot be disabled")
        if code in (at.disabled_codes or []):
            raise ConflictError(f"{c['name_en']} is already disabled")
        value = {'op': 'head', 'employeeId': eid, 'code': code, 'from': start.isoformat(), 'amount': None, 'disable': True,
                 'reasonCode': reason_code, 'note': note}
        before = at.base_amounts.get(code)
        return value, _changes(c, before, 'Disabled', start, reason, note), start
    lines = _lines(cid, eid, code)
    if not any(ln.to_bs_year is None or (ln.to_bs_year, ln.to_bs_month) >= ym for ln in lines):
        raise BadRequestError(f"{c['name_en']} is not paid from {_label(*ym)}")
    value = {'op': 'line', 'employeeId': eid, 'code': code, 'fromBsYear': ym[0], 'fromBsMonth': ym[1], 'amount': None,
             'until': None, 'end': True, 'reasonCode': reason_code, 'note': note}
    before = next((ln.amount for ln in lines if _covers(ln, ym)), None)
    return value, _changes(c, before, 'Disabled', start, reason, note), start


@transaction.atomic
def assign_heads(user: AuthUser, employee_id: str, body: dict) -> dict:
    """POST …/pay/assign: Rigo's Assign Income or Assign Deduction. The heads are given with no amount (set it with
    Add Pay), from the month given or this month. Nothing is paid until an amount is set, so no approval is needed."""
    _require(user)
    b = plain(validate(AssignIn, body))
    cid, emp = _employee(user, employee_id)
    eid = str(emp['id'])
    pay = employee_pay(user, eid)
    allowed = {h['code'] for h in pay['assignable']}
    bad = [c for c in b['codes'] if c not in allowed]
    if bad:
        raise BadRequestError(f"cannot be assigned to this employee: {', '.join(bad)}")
    ym = (b['fromBsYear'], b['fromBsMonth']) if b.get('fromBsYear') and b.get('fromBsMonth') else _month(npt_today())
    SalaryAssignmentLine.objects.bulk_create([SalaryAssignmentLine(employee_id=eid, code=c, amount=None, from_bs_year=ym[0],
                                                                   from_bs_month=ym[1], created_by_id=user.id)
                                              for c in dict.fromkeys(b['codes'])])
    audit('create', 'salary_assignment_line', actor_id=user.id, row_id=eid, after={'codes': b['codes'], 'from': _label(*ym)})
    return {'assigned': len(set(b['codes']))}


@transaction.atomic
def remove_head(user: AuthUser, employee_id: str, body: dict) -> dict:
    """POST …/pay/remove: Rigo's Delete, for a head assigned to the person alone that was never given an amount."""
    _require(user)
    b = plain(validate(RemoveIn, body))
    cid, emp = _employee(user, employee_id)
    eid = str(emp['id'])
    lines = SalaryAssignmentLine.objects.for_company(cid).filter(employee_id=eid, code=b['code'])
    if not lines.exists():
        raise NotFoundError(f"{b['code']} is not assigned to this employee alone")
    if lines.filter(amount__isnull=False).exists():
        raise ConflictError('this head has pay history: disable it instead')
    lines.delete()
    audit('delete', 'salary_assignment_line', actor_id=user.id, row_id=eid, before={'code': b['code']})
    return {'ok': True}


def _submit(user: AuthUser, cid: str, eid: str, value: dict, changes: list[dict], start: date) -> dict:
    """Applied now, or waiting for another HR user: with four-eyes on, or when it changes pay already locked (the same
    rules as services.create_assignment)."""
    from empora.people.change_requests import create_change_request, second_approvers
    from empora.people.service import people_policy
    through = salary_history.locked_pay_through(cid, eid)
    backdated = through is not None and start <= through
    maker_checker = people_policy(cid)['makerChecker']
    if maker_checker or backdated:
        if not maker_checker and not second_approvers(cid, user.id, eid):
            raise ConflictError(f'this change starts on or before {through.isoformat()}, inside pay already locked, so another HR '
                                'user or administrator must approve it and nobody else can: add one who can, or pay the '
                                'difference as a one-time input in an arrears or off-cycle run')
        if backdated:
            changes = [*changes, {'field': 'backdated', 'label': 'Backdated', 'from': None,
                                  'to': f'changes pay already locked (up to {through.isoformat()}); an arrears run pays or recovers the difference'}]
        with transaction.atomic():
            created = create_change_request(company_id=cid, employee_id=eid, requested_by=user.id, section='salary', value=value,
                                            reason='Backdated pay change set by HR' if backdated else 'Pay change set by HR',
                                            by_hr=True, changes=changes)
            audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'],
                  after={'section': 'salary', 'employeeId': eid, 'op': value['op'], 'code': value['code'], 'byHr': True,
                         'backdated': backdated})
        return {'ok': True, 'pending': True, 'requestId': created['id'], 'backdated': backdated}
    with transaction.atomic():
        r = apply_change(company_id=cid, employee_id=eid, value=value, actor_id=user.id)
    return {'ok': True, 'pending': False, **r}


def apply_change(*, company_id: str, employee_id: str, value: dict, actor_id: str, extra_audit: dict | None = None) -> dict:
    """Write one head's change (now, or as the approver of the request)."""
    if str(value.get('employeeId')) != str(employee_id):
        raise ConflictError('this pay change does not match its employee')
    if value['op'] == 'reset':
        # The reset income rule (PS-26): several heads stopped under one approval.
        done = [apply_change(company_id=company_id, employee_id=employee_id, value=it, actor_id=actor_id,
                             extra_audit={**(extra_audit or {}), 'reset': value.get('event')}) for it in value['items']]
        return {'reset': len(done)}
    extra = {**(extra_audit or {}), 'head': value['code']}
    if value['op'] == 'head':
        return _apply_head(company_id, employee_id, value, actor_id, extra)
    return _apply_line(company_id, employee_id, value, actor_id, extra)


def _apply_head(company_id: str, employee_id: str, value: dict, actor_id: str, extra: dict) -> dict:
    """The assignment in force on the date is written again from it with only this head changed. Later assignments
    that carried the head's old amount forward carry the new one; from the first that changed the head itself, they
    stay as they were. write_assignment keeps every replaced row in salary_assignment_history."""
    start = date.fromisoformat(value['from'])
    rows = _rows(company_id, employee_id)
    first = _in_force(rows, start)
    if not first:
        raise ConflictError(f'no salary is in force on {start.isoformat()}: set the salary first')
    code = value['code']
    if code not in _structure_codes(company_id, first.structure_version_id):
        raise ConflictError(f'{code} is no longer a head of the salary structure in force on {start.isoformat()}')
    if not value['disable'] and code in (first.disabled_codes or []):
        raise ConflictError(f'{code} is disabled from {first.valid.lower}; it cannot be changed')
    old_amt, old_off = first.base_amounts.get(code), code in (first.disabled_codes or [])
    later = [r for r in rows if r.valid.lower and r.valid.lower > start]
    carry = True
    plans = []
    for i, r in enumerate([first, *later]):
        base = dict(r.base_amounts)
        off = list(r.disabled_codes or [])
        if i > 0 and not (_same(base.get(code), old_amt) and (code in off) == old_off):
            carry = False
        if carry and code in _structure_codes(company_id, r.structure_version_id):
            if value['disable']:
                base.pop(code, None)
                off = [*[c for c in off if c != code], code]
            else:
                base[code] = value['amount']
        plans.append({'employeeId': employee_id, 'structureVersionId': str(r.structure_version_id),
                      'from': (start if i == 0 else r.valid.lower).isoformat(), 'baseAmounts': base,
                      'wageBasis': r.wage_basis, 'wageRate': None if r.wage_rate is None else f'{r.wage_rate:.2f}',
                      'reasonCode': value.get('reasonCode') if i == 0 else r.reason_code,
                      'note': value.get('note') if i == 0 else r.note, 'disabledCodes': off})
    # The first write supersedes the later rows (kept in the history); they are put back as planned, each closing the
    # one before it.
    salary_history.write_assignment(plans[0], actor_id, extra)
    prev_start = start
    for b in plans[1:]:
        lo = date.fromisoformat(b['from'])
        SalaryAssignment.objects.for_company(company_id).filter(employee_id=employee_id, valid=DateRange(prev_start, None)).update(valid=DateRange(prev_start, lo, '[)'))
        SalaryAssignment.objects.create(employee_id=employee_id, structure_version_id=b['structureVersionId'], valid=DateRange(lo, None),
                                        base_amounts=b['baseAmounts'], created_by_id=actor_id, wage_basis=b['wageBasis'] or 'monthly',
                                        wage_rate=b['wageRate'] if (b['wageBasis'] or 'monthly') != 'monthly' else None,
                                        reason_code=b['reasonCode'], note=b['note'], disabled_codes=b['disabledCodes'])
        prev_start = lo
    if len(plans) > 1:
        audit('update', 'salary_assignment', actor_id=actor_id, row_id=str(employee_id),
              after={'restored': [{'from': b['from'], 'baseAmounts': salary_history.protect_amounts(employee_id, b['baseAmounts']),
                                   'disabledCodes': b['disabledCodes']} for b in plans[1:]], **extra})
    return {'written': len(plans)}


def _apply_line(company_id: str, employee_id: str, value: dict, actor_id: str, extra: dict) -> dict:
    code = value['code']
    ym = (int(value['fromBsYear']), int(value['fromBsMonth']))
    own = SalaryAssignmentLine.objects.for_company(company_id).filter(employee_id=employee_id, code=code)
    lines = list(own.select_for_update(of=('self',))
                 .order_by('from_bs_year', 'from_bs_month'))
    if not lines:
        raise ConflictError(f'{code} is no longer assigned to this employee')
    before = [{'from': _label(ln.from_bs_year, ln.from_bs_month), 'to': _label(ln.to_bs_year, ln.to_bs_month),
               'amount': None if ln.amount is None else fx(ln.amount)} for ln in lines]
    prev = _prev(*ym)
    cover = next((ln for ln in lines if _covers(ln, ym)), None)
    later = [ln for ln in lines if (ln.from_bs_year, ln.from_bs_month) > ym]
    if later:
        own.filter(pk__in=[ln.pk for ln in later]).delete()
    if value['end']:
        if cover and (cover.from_bs_year, cover.from_bs_month) == ym:
            own.filter(pk=cover.pk).delete()
        elif cover:
            own.filter(pk=cover.pk).update(to_bs_year=prev[0], to_bs_month=prev[1])
    else:
        until = value.get('until')
        to = (int(until[0]), int(until[1])) if until else ((cover.to_bs_year, cover.to_bs_month) if cover and cover.to_bs_year else None)
        fields = {'amount': value['amount'], 'to_bs_year': to[0] if to else None, 'to_bs_month': to[1] if to else None,
                  'reason_code': value.get('reasonCode'), 'note': (value.get('note') or '').strip() or None}
        if cover and (cover.from_bs_year, cover.from_bs_month) == ym:
            own.filter(pk=cover.pk).update(**fields)
        else:
            if cover:
                own.filter(pk=cover.pk).update(to_bs_year=prev[0], to_bs_month=prev[1])
            SalaryAssignmentLine.objects.create(employee_id=employee_id, code=code, from_bs_year=ym[0], from_bs_month=ym[1],
                                                created_by_id=actor_id, **fields)
    after = [{'from': _label(ln.from_bs_year, ln.from_bs_month), 'to': _label(ln.to_bs_year, ln.to_bs_month),
              'amount': None if ln.amount is None else fx(ln.amount)}
             for ln in own.order_by('from_bs_year', 'from_bs_month')]
    audit('update', 'salary_assignment_line', actor_id=actor_id, row_id=str(employee_id),
          before={'lines': salary_history.protect_amounts(employee_id, {'lines': before})},
          after={'code': code, 'from': _label(*ym), 'reasonCode': value.get('reasonCode'), 'end': bool(value['end']),
                 'lines': salary_history.protect_amounts(employee_id, {'lines': after}), **extra})
    return {'written': 1}


# ---------------------------------------------------------------- history

def head_history(user: AuthUser, employee_id: str, query: dict) -> dict:
    """GET …/pay/history?code=: Rigo's Income Change History: date, event reason, before and after, newest first."""
    _require(user)
    code = (query.get('code') or '').strip()
    if not code:
        raise BadRequestError('code required')
    cid = company_id_of(user)
    emp = Employee.objects.for_company(cid).filter(pk=parse_uuid(employee_id)).values('id').first()
    if not emp:
        raise NotFoundError('employee not found')
    eid = str(emp['id'])
    reasons = dict(PayChangeReason.objects.for_company(cid).values_list('code', 'name'))
    out: list[dict] = []
    started, prev_amt, prev_off = False, None, False
    for r in _rows(cid, eid):
        amt, off = r.base_amounts.get(code), code in (r.disabled_codes or [])
        if not started and amt is None and not off:
            continue
        if not started or not _same(amt, prev_amt) or off != prev_off:
            out.append({'date': r.valid.lower.isoformat() if r.valid.lower else None,
                        'reason': reasons.get(r.reason_code) or ('Initial Pay' if not started else None),
                        'note': r.note, 'before': None if not started or prev_amt is None else fx(prev_amt),
                        'after': 'Disabled' if off else (None if amt is None else fx(amt))})
        started, prev_amt, prev_off = True, amt, off
    prev_line = None
    for ln in _lines(cid, eid, code):
        if ln.amount is None and prev_line is None:
            continue
        out.append({'date': _month_start(ln.from_bs_year, ln.from_bs_month).isoformat(), 'month': _label(ln.from_bs_year, ln.from_bs_month),
                    'reason': reasons.get(ln.reason_code) or ('Initial Pay' if prev_line is None else None), 'note': ln.note,
                    'before': None if prev_line is None or prev_line.amount is None else fx(prev_line.amount),
                    'after': None if ln.amount is None else fx(ln.amount), 'until': _label(ln.to_bs_year, ln.to_bs_month)})
        prev_line = ln
    out.sort(key=lambda x: x['date'] or '', reverse=True)
    return {'code': code, 'history': out}


# ---------------------------------------------------------------- what a pay run pays

def month_lines(company_id: str, employee_id: str, bs_year: int, bs_month: int) -> list[dict]:
    """The heads given to the person alone that are in force in the BS month: {code, amount}. A head with a formula is
    paid from it; one with neither an amount nor a formula pays nothing yet."""
    ym = (bs_year, bs_month)
    return [{'code': ln.code, 'amount': ln.amount} for ln in _lines(company_id, employee_id) if _covers(ln, ym)]


def lines_for_month(company_id: str, bs_year: int, bs_month: int) -> dict[str, list[dict]]:
    """month_lines of everyone in the company, by employee id (one query for a pay run)."""
    ym = (bs_year, bs_month)
    out: dict[str, list[dict]] = {}
    qs = (SalaryAssignmentLine.objects.for_company(company_id)
          .filter(from_bs_year__lte=bs_year).order_by('employee_id', 'code', 'from_bs_year', 'from_bs_month'))
    for ln in qs:
        if _covers(ln, ym):
            out.setdefault(str(ln.employee_id), []).append({'code': ln.code, 'amount': ln.amount})
    return out


def with_lines(company_id: str, components: list[dict], base: dict, lines: list[dict]) -> tuple[list[dict], dict]:
    """The structure's components and amounts plus the person's own heads for the month (new lists: the components of
    a structure are shared between employees)."""
    from .runs import component_rows
    have = {c['code'] for c in components}
    extra = [ln['code'] for ln in lines if ln['code'] not in have]
    comps = [*components, *component_rows(company_id, extra)] if extra else components
    # A head worked out by formula that the person is given a fixed amount of (a mass increment's "Keep" for linked
    # heads, PP-14) is paid that amount instead of the formula.
    fixed = {ln['code'] for ln in lines if ln['amount'] is not None}
    if any(c['code'] in fixed and c.get('formula') for c in comps):
        comps = [{**c, 'formula': None} if c['code'] in fixed and c.get('formula') else c for c in comps]
    out = dict(base)
    for ln in lines:
        if ln['amount'] is not None:
            out[ln['code']] = fx(ln['amount'])
    return comps, out
