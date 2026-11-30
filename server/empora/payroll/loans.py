"""
Loans and advances (docs/rigo-parity/08-payroll-setup.md PS-10), as Rigo runs them at HKU.

* Schemes are Rigo's loan and advance deduction heads (Advance, Loan Repayment, General Advance). Each is recovered on
  its own payslip and salary-sheet line, the deduction component of the scheme's code, so a vehicle loan and a salary
  advance are two lines named after their heads. A loan recorded before schemes stays on the shared LOAN line.
* A loan is repaid by a fixed monthly amount (from the number of instalments, or as entered) or month-wise: exactly the
  listed amount in each listed BS month. Repayment starts in the chosen month.
* The schedule shows each month with its starting balance, what was paid and what remains, and Rigo's states: Paid,
  Skip (a month payroll ran without an instalment, e.g. while recovery was paused: the end moves one month later) and
  Pending (still to come).
* The opening-balance load takes Rigo's Loan and Advances register as it is: amount, terms, start month, monthly
  deduction and remaining balance, including a zero-amount placeholder. What Rigo already recovered is the loan's
  opening_repaid, so Empora recovers exactly Rigo's remaining balance.

Tenancy: the reads here without for_company() (instalments, schedule months, payslips) follow a loan found with
for_company() just before, or an employee the caller has already scoped (a pay run's employees, a settlement case).
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from decimal import ROUND_CEILING, localcontext

from django.db import connection, transaction
from django.db.models import F, OuterRef, Subquery
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN, BsRangeError, parse_bs
from engines.payroll.numeric import ENGINE_CONTEXT, D

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, is_self
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (Employee, Loan, LoanInstallment, LoanSchedule, LoanScheme, PayrollRun, Payslip, SalaryComponent)

from .numbers import fx
from .queries import sum_of, tuple_at_most
from .serializers import CODE_RE, amount, bs_month, text

Kind = LoanScheme.Kind
Mode = Loan.ScheduleMode
# Rigo's heads at HKU (Payroll › Options › Incomes and Deductions), in the order of its Add Loan or Advance wizard. The
# code is Rigo's short name in capitals; it is also the deduction component the instalments are recovered on.
RIGO_SCHEMES = (('SALA', 'Salary Advance Deduction', Kind.ADVANCE, 281),
                ('OYVS', 'Own Your Vehicle Scheme', Kind.LOAN, 282),
                ('ADVAN', 'Advance', Kind.GENERAL_ADVANCE, 283))
STATE_LABEL = {'paid': 'Paid', 'skip': 'Skip', 'pending': 'Pending'}
MAX_MONTHS = 600
RECOVERING_RUNS = (PayrollRun.RunType.REGULAR, PayrollRun.RunType.FINAL_SETTLEMENT)


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def _next(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _label(y: int, m: int) -> str:
    return bs_month_name(y, m)


# ---------------------------------------------------------------- schemes

def _component(c: dict | None, scheme: dict) -> dict:
    """The engine component of a scheme head (the company's salary component, or one made from the scheme)."""
    if c:
        return {'code': c['code'], 'type': 'deduction', 'nameEn': c['name_en'], 'nameNe': c['name_ne'], 'formula': None,
                'condition': None, 'dependsOnPaymentDays': False, 'taxable': False, 'statutory': False,
                'rounding': c['rounding'], 'sortOrder': c['sort_order']}
    return {'code': scheme['code'], 'type': 'deduction', 'nameEn': scheme['name'], 'nameNe': None, 'formula': None, 'condition': None,
            'dependsOnPaymentDays': False, 'taxable': False, 'statutory': False, 'rounding': 'paisa',
            'sortOrder': 280 + int(scheme['sort_order'] or 0) % 20}


@transaction.atomic
def seed_loan_schemes(company_id: str) -> dict[str, int]:
    """Rigo's three heads with their deduction components; a company that has a component of that code keeps it, and
    gets the scheme only when that component is a deduction. Idempotent."""
    have = dict(SalaryComponent.objects.for_company(company_id).values_list('code', 'type'))
    added = 0
    for code, name, kind, order in RIGO_SCHEMES:
        if code not in have:
            SalaryComponent.objects.create(company_id=company_id, code=code, name_en=name, type=SalaryComponent.Type.DEDUCTION,
                                           depends_on_payment_days=False, taxable=False, statutory=False, rounding='paisa',
                                           sort_order=order)
            have[code] = SalaryComponent.Type.DEDUCTION
        if have[code] != SalaryComponent.Type.DEDUCTION:
            continue
        _, created = LoanScheme.objects.for_company(company_id).get_or_create(company_id=company_id, code=code,
                                                      defaults={'name': name, 'kind': kind, 'sort_order': order})
        added += created
    return {'schemes': added}


def _lock(key: str) -> None:
    """Serialise two first uses of the same company (inside the caller's transaction)."""
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', [key])


def ensure_loan_defaults(company_id: str, actor_id: str | None = None) -> dict[str, int]:
    """A company with no loan or advance head yet (one created before PS-10) gets Rigo's three on first use, as a new
    company gets them when it is created (payroll/seeds.py). Idempotent and audited; a company that has any head keeps
    what it has, so a head HR removed or renamed is never put back. One indexed read when there is nothing to do."""
    cid = str(company_id)
    if LoanScheme.objects.for_company(cid).exists():
        return {'schemes': 0}
    with transaction.atomic():
        _lock(f'loan-defaults:{cid}')
        if LoanScheme.objects.for_company(cid).exists():
            return {'schemes': 0}
        out = seed_loan_schemes(cid)
        if out['schemes']:
            audit('seed_defaults', 'loan_scheme', actor_id=actor_id, row_id=cid,
                  after={'schemes': [code for code, *_ in RIGO_SCHEMES], 'added': out['schemes']})
    return out


SCHEME_FIELDS = ('id', 'code', 'name', 'kind', 'active', 'sort_order')


def _scheme_row(s: dict) -> dict:
    return {'id': str(s['id']), 'code': s['code'], 'name': s['name'], 'kind': s['kind'], 'kindLabel': Kind(s['kind']).label,
            'active': s['active'], 'sortOrder': s['sort_order'], **({'loans': s['n']} if 'n' in s else {})}


def list_schemes(user: AuthUser, query: dict) -> dict:
    _require(user)
    ensure_loan_defaults(company_id_of(user), user.id)
    from django.db.models import Count
    r = (LoanScheme.objects.for_company(company_id_of(user)).annotate(n=Count('loans'))
         .order_by('sort_order', 'name').values(*SCHEME_FIELDS, 'n'))
    return {'schemes': [_scheme_row(s) for s in r], 'kinds': [{'value': k.value, 'label': k.label} for k in Kind]}


class SchemeIn(serializers.Serializer):
    code = text(regex=CODE_RE, regex_message='capital letters, digits and _ (2 to 31), starting with a letter')
    name = text(min=1, max=100, trim=True)
    kind = serializers.ChoiceField(tuple(Kind.values))
    sortOrder = serializers.IntegerField(min_value=0, max_value=9999, required=False)


class SchemePatchIn(serializers.Serializer):
    name = text(min=1, max=100, trim=True, required=False)
    active = serializers.BooleanField(required=False)
    sortOrder = serializers.IntegerField(min_value=0, max_value=9999, required=False)


@transaction.atomic
def create_scheme(user: AuthUser, body: dict) -> dict:
    """A new head: its deduction component is added with it (or an existing deduction component of that code is
    used). The calculation method cannot change afterwards, as in Rigo."""
    _require(user)
    b = plain(validate(SchemeIn, body))
    cid = company_id_of(user)
    if LoanScheme.objects.for_company(cid).filter(code=b['code']).exists():
        raise ConflictError(f"a loan or advance head with code {b['code']} already exists")
    comp = SalaryComponent.objects.for_company(cid).filter(code=b['code']).values('type').first()
    if comp and comp['type'] != SalaryComponent.Type.DEDUCTION:
        raise ConflictError(f"{b['code']} is already a pay component that is not a deduction; choose another code")
    order = b.get('sortOrder', 284)
    if not comp:
        SalaryComponent.objects.create(company_id=cid, code=b['code'], name_en=b['name'], type=SalaryComponent.Type.DEDUCTION,
                                       depends_on_payment_days=False, taxable=False, statutory=False, rounding='paisa',
                                       sort_order=order)
    s = LoanScheme.objects.create(company_id=cid, code=b['code'], name=b['name'], kind=b['kind'], sort_order=order)
    audit('create', 'loan_scheme', actor_id=user.id, row_id=str(s.pk), after=b)
    return {'id': str(s.pk)}


@transaction.atomic
def update_scheme(user: AuthUser, id_: str, body: dict) -> dict:
    """Rename (the payslip line takes the new name from the next calculation), switch off or reorder a head."""
    _require(user)
    b = plain(validate(SchemePatchIn, body))
    cid = company_id_of(user)
    s = LoanScheme.objects.for_company(cid).select_for_update().filter(pk=parse_uuid(id_)).values(*SCHEME_FIELDS).first()
    if not s:
        raise NotFoundError('loan or advance head not found')
    changes = {k: v for k, v in (('name', b.get('name')), ('active', b.get('active')), ('sort_order', b.get('sortOrder')))
               if v is not None and v != s[k]}
    if not changes:
        raise BadRequestError('nothing to change')
    LoanScheme.objects.for_company(cid).filter(pk=s['id']).update(**changes)
    if 'name' in changes:
        SalaryComponent.objects.for_company(cid).filter(code=s['code']).update(name_en=changes['name'])
    audit('update', 'loan_scheme', actor_id=user.id, row_id=str(s['id']), before={k: s[k] for k in changes}, after=changes)
    return {'id': str(s['id']), **changes}


def scheme_codes(company_id: str) -> set[str]:
    return set(LoanScheme.objects.for_company(company_id).values_list('code', flat=True))


# ---------------------------------------------------------------- the plan (before saving) and the schedule

def _emi_for(remaining, installments: int):
    """The monthly amount that recovers `remaining` in `installments` months: rounded up to the paisa, so the last
    instalment is the smaller one and there are never more instalments than asked for."""
    with localcontext(ENGINE_CONTEXT):
        if installments <= 0:
            return D(0)
        return (D(remaining) / D(installments)).quantize(D('0.01'), rounding=ROUND_CEILING)


def _installments_for(remaining, emi) -> int:
    with localcontext(ENGINE_CONTEXT):
        if not D(emi) > 0:
            return 1
        return max(1, int((D(remaining) / D(emi)).to_integral_value(rounding=ROUND_CEILING)))


def build_schedule(*, principal, opening_repaid, emi, start: tuple[int, int], mode: str, plan: dict[tuple[int, int], object] | None = None,
                   paid: dict[tuple[int, int], object] | None = None, processed: set[tuple[int, int]] | None = None,
                   upto: tuple[int, int] | None = None) -> list[dict]:
    """Rows of Rigo's payment schedule: SN, period, starting balance, paid, remaining and state.

    The opening balance (recovered before Empora) is laid on the first months of the plan, one instalment a month.
    `paid` holds what Empora recovered in each month (locked payslips); `processed` the months a recovering pay run was
    locked for the employee; `upto` the last such month. A processed month with nothing paid is a Skip (the end moves
    one month later). Months after it are Pending, at the monthly amount (fixed) or the listed amount (month-wise),
    until the balance is recovered."""
    with localcontext(ENGINE_CONTEXT):
        plan = {k: D(v) for k, v in (plan or {}).items()}
        paid_in = defaultdict(lambda: D(0), {k: D(v) for k, v in (paid or {}).items()})
        processed = set(processed or ())
        before: dict[tuple[int, int], object] = {}
        left = D(opening_repaid)
        if left > 0:
            months = sorted(plan) if mode == Mode.MONTH_WISE else None
            m, i = start, 0
            while left > 0 and i < MAX_MONTHS:
                if months is not None:
                    if i >= len(months):
                        key = months[-1] if months else start
                        before[key] = D(before.get(key, 0)) + left
                        break
                    m = months[i]
                    step = plan[m]
                else:
                    step = D(emi)
                take = left if not step > 0 else min(step, left)
                before[m] = D(before.get(m, 0)) + take
                left -= take
                i += 1
                if months is None:
                    m = _next(*m)
        known = set(before) | {k for k, v in paid_in.items() if v > 0} | {k for k in processed if k >= start}
        last = max(known) if known else None
        if upto and (last is None or upto > last) and upto >= start:
            last = upto
        rows: list[dict] = []
        balance = D(principal)

        def row(m, paid_amount, state, is_before=False):
            nonlocal balance
            starting = balance
            balance = balance - paid_amount
            rows.append({'sn': len(rows) + 1, 'bsYear': m[0], 'bsMonth': m[1], 'period': _label(*m), 'starting': fx(starting),
                         'paid': fx(paid_amount), 'remaining': fx(balance), 'state': state, 'stateLabel': STATE_LABEL[state],
                         **({'beforeEmpora': True} if is_before else {})})

        if last is not None:
            if mode == Mode.MONTH_WISE:
                # The plan's months and any month something was paid in; other months were never due.
                paid_months = set(before) | {k for k, v in paid_in.items() if v > 0}
                past = sorted(k for k in set(plan) | paid_months if k <= last)
            else:
                past, m = [], start
                while m <= last and len(past) < MAX_MONTHS:
                    past.append(m)
                    m = _next(*m)
            for m in past:
                b = D(before.get(m, 0))
                e = paid_in[m]
                if not balance > 0 and not b + e > 0:
                    break  # repaid: later pay runs are no months of this loan
                if b + e > 0:
                    row(m, b + e, 'paid', is_before=b > 0 and e == 0)
                else:
                    row(m, D(0), 'skip')
        # Still to come.
        if mode == Mode.MONTH_WISE:
            for m in sorted(k for k in plan if last is None or k > last):
                if not balance > 0:
                    break
                row(m, min(plan[m], balance), 'pending')
        else:
            m = _next(*last) if last is not None else start
            n = 0
            if not D(emi) > 0 and balance > 0:
                return rows
            while balance > 0 and n < MAX_MONTHS:
                row(m, min(D(emi), balance), 'pending')
                m = _next(*m)
                n += 1
            if not rows:
                row(start, D(0), 'pending')
        return rows


class MonthIn(serializers.Serializer):
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = bs_month()
    amount = amount()


class LoanPlanIn(serializers.Serializer):
    """A new loan or advance (also the Calculate preview, which needs no employee)."""
    employeeId = serializers.UUIDField(required=False)
    schemeId = serializers.UUIDField(required=False)
    kind = serializers.ChoiceField(('loan', 'advance'), required=False)
    principal = amount()
    emi = amount(required=False)
    installments = serializers.IntegerField(min_value=1, max_value=MAX_MONTHS, required=False)
    startBsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    startBsMonth = bs_month(required=False)
    takenOn = IsoDateField(required=False, allow_null=True)
    scheduleMode = serializers.ChoiceField(tuple(Mode.values), default=Mode.FIXED)
    schedule = serializers.ListField(child=MonthIn(), required=False, max_length=MAX_MONTHS)
    openingRepaid = amount(required=False)
    accountRef = text(max=100, required=False, null=True)
    note = text(max=500, required=False)


def _plan(b: dict) -> dict:
    """Validated plan figures: emi, installments, start, the month-wise rows, and the schedule they make."""
    with localcontext(ENGINE_CONTEXT):
        principal = D(b['principal'])
        opening = D(b.get('openingRepaid') or 0)
        if not principal > 0 or (b.get('emi') is not None and not D(b['emi']) > 0):
            # (the message of the API before schemes, which always sent the monthly amount)
            raise BadRequestError('principal and emi must be positive' if b.get('emi') is not None else 'the amount must be more than 0')
        if opening > principal:
            raise BadRequestError('what was already recovered cannot be more than the amount')
        remaining = principal - opening
        plan: dict[tuple[int, int], object] = {}
        if b.get('scheduleMode') == Mode.MONTH_WISE:
            for r in b.get('schedule') or []:
                key = (int(r['bsYear']), int(r['bsMonth']))
                if key in plan:
                    raise BadRequestError(f'{_label(*key)} is listed twice')
                if not D(r['amount']) > 0:
                    raise BadRequestError(f'{_label(*key)}: the amount must be more than 0')
                plan[key] = D(r['amount'])
            if not plan:
                raise BadRequestError('a month-wise plan needs at least one month')
            total = sum(plan.values(), D(0))
            if total != principal:
                raise BadRequestError(f'the months add up to {fx(total)}, not the amount {fx(principal)}')
            start = min(plan)
            emi = max(plan.values())
            installments = len(plan)
        else:
            if b.get('startBsYear') is None or b.get('startBsMonth') is None:
                raise BadRequestError('choose the month repayment starts from')
            start = (int(b['startBsYear']), int(b['startBsMonth']))
            if b.get('emi') is not None and D(b['emi']) > 0:
                emi = D(b['emi'])
                installments = int(b['installments']) if b.get('installments') else _installments_for(remaining, emi)
            elif b.get('installments'):
                installments = int(b['installments'])
                emi = _emi_for(remaining, installments)
            else:
                raise BadRequestError('give the number of instalments or the monthly amount')
        rows = build_schedule(principal=principal, opening_repaid=opening, emi=emi, start=start, mode=b.get('scheduleMode') or Mode.FIXED,
                              plan=plan)
        return {'principal': principal, 'opening': opening, 'emi': emi, 'installments': installments, 'start': start,
                'plan': plan, 'rows': rows}


def preview_loan(user: AuthUser, body: dict) -> dict:
    """Calculate: the monthly amount and the schedule, before anything is saved."""
    _require(user)
    b = plain(validate(LoanPlanIn, body))
    p = _plan(b)
    end = p['rows'][-1] if p['rows'] else None
    return {'emi': fx(p['emi']), 'installments': p['installments'], 'startBsYear': p['start'][0], 'startBsMonth': p['start'][1],
            'endBsYear': end and end['bsYear'], 'endBsMonth': end and end['bsMonth'], 'schedule': p['rows']}


def _scheme_for(company_id: str, scheme_id) -> dict:
    s = (LoanScheme.objects.for_company(company_id).filter(pk=as_uuid(scheme_id)).values('id', 'code', 'name', 'kind', 'active')
         .first()) if scheme_id else None
    if not s:
        raise NotFoundError('loan or advance head not found')
    if not s['active']:
        raise ConflictError(f"{s['name']} is switched off; switch it on to give new loans or advances")
    return s


def _kind_of(scheme_kind: str) -> str:
    return Loan.Kind.LOAN if scheme_kind == Kind.LOAN else Loan.Kind.ADVANCE


@transaction.atomic
def create_loan(user: AuthUser, body: dict) -> dict:
    """POST /payroll/loans: Rigo's Add Loan or Advance. With a head (schemeId) the instalments are recovered on its own
    line; without one (the API before schemes) on the shared LOAN line with the kind given."""
    _require(user)
    b = plain(validate(LoanPlanIn, body))
    if not b.get('employeeId'):
        raise BadRequestError('choose the employee')
    cid = company_id_of(user)
    if not Employee.objects.for_company(cid).filter(pk=as_uuid(b['employeeId'])).exists():
        raise NotFoundError('employee not found')
    assert_not_self(user, b['employeeId'], 'another HR or payroll user must record a loan or advance to you')
    scheme = _scheme_for(cid, b['schemeId']) if b.get('schemeId') else None
    p = _plan(b)
    loan = _save_loan(user, b['employeeId'], scheme, p, kind=b.get('kind') or Loan.Kind.LOAN, taken_on=b.get('takenOn'),
                      mode=b.get('scheduleMode') or Mode.FIXED, account_ref=b.get('accountRef'), note=b.get('note'))
    audit('create', 'loan', actor_id=user.id, row_id=str(loan.pk),
          after={**b, 'emi': fx(p['emi']), 'installments': p['installments']})
    return {'id': str(loan.pk), 'installments': p['installments'], 'emi': fx(p['emi'])}


def _save_loan(user: AuthUser, employee_id: str, scheme: dict | None, p: dict, *, kind: str, taken_on, mode: str, account_ref, note,
               status: str = Loan.Status.ACTIVE) -> Loan:
    loan = Loan.objects.create(employee_id=employee_id, scheme_id=scheme['id'] if scheme else None,
                               kind=_kind_of(scheme['kind']) if scheme else kind, principal=p['principal'], emi=p['emi'],
                               start_bs_year=p['start'][0], start_bs_month=p['start'][1], installments=p['installments'],
                               taken_on=taken_on, schedule_mode=mode, opening_repaid=p['opening'],
                               account_ref=(account_ref or '').strip() or None, note=(note or '').strip() or None, status=status,
                               created_by_id=user.id)
    if mode == Mode.MONTH_WISE:
        LoanSchedule.objects.bulk_create([LoanSchedule(loan=loan, bs_year=y, bs_month=m, amount=a) for (y, m), a in sorted(p['plan'].items())])
    return loan


LOAN_FIELDS = ('id', 'employee_id', 'kind', 'principal', 'emi', 'start_bs_year', 'start_bs_month', 'installments', 'status', 'note',
               'created_by_id', 'created_at', 'scheme_id', 'taken_on', 'schedule_mode', 'opening_repaid', 'account_ref')


def _loan_row(ln: dict) -> dict:
    """A loan as the list shows it: the columns (TS names kept), plus its head, what remains and Rigo's state."""
    with localcontext(ENGINE_CONTEXT):
        repaid = D(ln['repaid'])
        remaining = D(ln['principal']) - D(ln['opening_repaid']) - repaid
        out = {k: (str(ln[k]) if ln[k] is not None else None) if k in ('id', 'employee_id', 'scheme_id') else ln[k]
               for k in LOAN_FIELDS if k != 'created_by_id'}
        out['created_by'] = str(ln['created_by_id']) if ln['created_by_id'] else None
        out['taken_on'] = ln['taken_on'].isoformat() if ln['taken_on'] else None
        for k in ('principal', 'emi', 'opening_repaid'):
            out[k] = fx(ln[k])
        out.update({'repaid': str(ln['repaid']), 'remaining': fx(max(remaining, D(0))), 'emp_code': ln['emp_code'], 'name': ln['emp_name'],
                    'scheme_code': ln['scheme_code'], 'scheme_name': ln['scheme_name'], 'scheme_kind': ln['scheme_kind'],
                    'start_label': _label(ln['start_bs_year'], ln['start_bs_month'])})
        if ln['schedule_mode'] == Mode.FIXED:
            out['remaining_months'] = 0 if not remaining > 0 else _installments_for(remaining, ln['emi'])
        else:
            out['remaining_months'] = ln.get('planned_left') or 0
        # Rigo calls a fully repaid loan Completed; one closed with money owed was written off or repaid outside payroll.
        out['state'] = ('completed' if ln['status'] == Loan.Status.CLOSED and not remaining > 0
                        else ln['status'])
        return out


def _loans_qs(company_id: str):
    repaid = sum_of(LoanInstallment.objects.filter(loan_id=OuterRef('pk')), 'amount', group='loan_id')
    return (Loan.objects.for_company(company_id).annotate(repaid=repaid)
            .values(*LOAN_FIELDS, 'repaid', emp_code=F('employee__emp_code'), emp_name=F('employee__name_en'),
                    scheme_code=F('scheme__code'), scheme_name=F('scheme__name'), scheme_kind=F('scheme__kind')))


class LoansQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)
    schemeKind = serializers.ChoiceField(tuple(Kind.values), required=False)
    status = serializers.ChoiceField(('running', 'history', 'all'), required=False)


def list_loans(user: AuthUser, query: dict) -> dict:
    """The Loan and Advances register: every loan with its head, monthly deduction, deducted, remaining and remaining
    months. ?schemeKind= narrows to one kind of head (Rigo's Advance Deduction lists General Advance), ?status=running
    (active or paused) or history (closed)."""
    _require(user)
    ensure_loan_defaults(company_id_of(user), user.id)
    qy = plain(validate(LoansQueryIn, query))
    qs = _loans_qs(company_id_of(user))
    if qy.get('employeeId'):
        qs = qs.filter(employee_id=qy['employeeId'])
    if qy.get('schemeKind'):
        qs = qs.filter(scheme__kind=qy['schemeKind'])
    if qy.get('status') == 'running':
        qs = qs.exclude(status=Loan.Status.CLOSED)
    elif qy.get('status') == 'history':
        qs = qs.filter(status=Loan.Status.CLOSED)
    rows = list(qs.order_by('-created_at'))
    month_wise = [r['id'] for r in rows if r['schedule_mode'] == Mode.MONTH_WISE]
    if month_wise:
        left = _planned_left(month_wise)
        for r in rows:
            r['planned_left'] = left.get(r['id'], 0)
    return {'loans': [_loan_row(r) for r in rows]}


def _planned_left(loan_ids) -> dict:
    """Month-wise plans: how many listed months come after the last month an instalment was taken."""
    last: dict = {}
    for lid, y, m in (LoanInstallment.objects.filter(loan_id__in=loan_ids)
                      .values_list('loan_id', 'payslip__run__period__bs_year', 'payslip__run__period__bs_month')):
        last[lid] = max(last.get(lid, (0, 0)), (y, m))
    out: dict = defaultdict(int)
    for lid, y, m in LoanSchedule.objects.filter(loan_id__in=loan_ids).values_list('loan_id', 'bs_year', 'bs_month'):
        if (y, m) > last.get(lid, (0, 0)):
            out[lid] += 1
    return out


def _history(loan: dict) -> tuple[dict, set, tuple[int, int] | None]:
    """What Empora recovered in each month, and the months a recovering run was locked for the employee."""
    paid: dict[tuple[int, int], object] = defaultdict(lambda: D(0))
    with localcontext(ENGINE_CONTEXT):
        for y, m, a in (LoanInstallment.objects.filter(loan_id=loan['id'])
                        .values_list('payslip__run__period__bs_year', 'payslip__run__period__bs_month', 'amount')):
            paid[(y, m)] = paid[(y, m)] + D(a)
    processed = set(Payslip.objects.filter(employee_id=loan['employee_id'], run__locked_at__isnull=False,
                                           run__run_type__in=RECOVERING_RUNS)
                    .filter(tuple_at_least('run__period__', loan['start_bs_year'], loan['start_bs_month']))
                    .values_list('run__period__bs_year', 'run__period__bs_month'))
    upto = max(processed) if processed else None
    return dict(paid), processed, upto


def tuple_at_least(prefix: str, year: int, month: int):
    from django.db.models import Q
    return Q(**{f'{prefix}bs_year__gt': year}) | Q(**{f'{prefix}bs_year': year, f'{prefix}bs_month__gte': month})


def loan_schedule(user: AuthUser, id_: str) -> dict:
    """GET /payroll/loans/<id>/schedule: Rigo's View: the summary (amount, remaining, taken on, to be paid over, payment
    starts from) and the payment schedule with each month Paid, Skip or Pending."""
    _require(user)
    cid = company_id_of(user)
    ln = _loans_qs(cid).filter(pk=parse_uuid(id_)).first()
    if not ln:
        raise NotFoundError('loan not found')
    plan = {(y, m): a for y, m, a in LoanSchedule.objects.filter(loan_id=ln['id']).values_list('bs_year', 'bs_month', 'amount')}
    paid, processed, upto = _history(ln)
    rows = build_schedule(principal=ln['principal'], opening_repaid=ln['opening_repaid'], emi=ln['emi'],
                          start=(ln['start_bs_year'], ln['start_bs_month']), mode=ln['schedule_mode'], plan=plan, paid=paid,
                          processed=processed, upto=upto)
    if ln['schedule_mode'] == Mode.MONTH_WISE:
        ln['planned_left'] = sum(1 for k in plan if upto is None or k > upto)
    row = _loan_row(ln)
    end = rows[-1] if rows else None
    # A month-wise plan recovers only its listed amounts: what a skipped month left over needs a month of its own.
    unplanned = D(rows[-1]['remaining']) if rows and ln['schedule_mode'] == Mode.MONTH_WISE else D(0)
    return {'loan': row, 'schedule': rows, 'unplanned': fx(max(unplanned, D(0))),
            'plan': [{'bsYear': y, 'bsMonth': m, 'amount': fx(a)} for (y, m), a in sorted(plan.items())],
            'endBsYear': end and end['bsYear'], 'endBsMonth': end and end['bsMonth'], 'endLabel': end and end['period'],
            'paused': ln['status'] == Loan.Status.PAUSED}


class LoanPatchIn(serializers.Serializer):
    """Change the instalment or the month-wise plan, pause or resume recovery, close a loan (with a reason when money
    is still owed), or move a loan recorded before schemes onto a head."""
    emi = amount(required=False)
    schedule = serializers.ListField(child=MonthIn(), required=False, max_length=MAX_MONTHS)
    status = serializers.ChoiceField(('active', 'paused', 'closed'), required=False)
    schemeId = serializers.UUIDField(required=False)
    note = text(max=500, required=False, null=True)
    reason = text(trim=True, max=500, required=False)


@transaction.atomic
def update_loan(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /payroll/loans/:id. Instalments already recovered are never changed. Refused while a run that is
    calculated but not locked recovers this loan (calculate it again after the change); closing a loan with money
    still owed needs a reason (written off, or repaid outside payroll), which is audited."""
    _require(user)
    lid = parse_uuid(id_)
    b = plain(validate(LoanPatchIn, body))
    cid = company_id_of(user)
    loan = Loan.objects.for_company(cid).select_for_update().filter(pk=lid).first()
    if not loan:
        raise NotFoundError('loan not found')
    assert_not_self(user, loan.employee_id, 'another HR or payroll user must change a loan or advance of yours')
    if loan.status == Loan.Status.CLOSED:
        raise ConflictError('this loan is closed')
    open_run = (Payslip.objects.filter(employee_id=loan.employee_id, run__locked_at__isnull=True,
                                       inputs_snapshot__result__loanInstallments__contains=[{'loanId': str(lid)}])
                .exclude(run__status=PayrollRun.Status.CANCELLED).values_list('run_id', flat=True).first())
    if open_run:
        raise ConflictError('a pay run that is calculated but not locked recovers this loan; reopen or cancel that run, change the '
                            'loan, then calculate the run again')
    paid = LoanInstallment.objects.filter(loan_id=lid)
    changes: dict = {}
    after_extra: dict = {}
    with localcontext(ENGINE_CONTEXT):
        repaid = sum((D(a) for a in paid.values_list('amount', flat=True)), D(0))
        remaining = D(loan.principal) - D(loan.opening_repaid) - repaid
        if 'emi' in b:
            if loan.schedule_mode == Mode.MONTH_WISE:
                raise BadRequestError('this loan is repaid month-wise: change its months instead')
            if not D(b['emi']) > 0:
                raise BadRequestError('the instalment must be positive')
            changes['emi'] = b['emi']
            changes['installments'] = paid.count() + (_installments_for(remaining, b['emi']) if remaining > 0 else 0)
        if 'schedule' in b:
            if loan.schedule_mode != Mode.MONTH_WISE:
                raise BadRequestError('this loan is repaid by a fixed monthly amount: change the instalment instead')
            changes.update(_replan(loan, b['schedule'], remaining))
            after_extra['schedule'] = b['schedule']
        if b.get('schemeId'):
            if loan.scheme_id:
                raise ConflictError('this loan already has its head')
            if paid.exists():
                raise ConflictError('instalments were already recovered on the shared loan line; keep it there')
            s = _scheme_for(cid, b['schemeId'])
            changes['scheme_id'] = s['id']
            changes['kind'] = _kind_of(s['kind'])
    if b.get('status') and b['status'] != loan.status:
        if b['status'] == Loan.Status.CLOSED and remaining > 0 and not b.get('reason'):
            raise BadRequestError(f'Rs {remaining:.2f} is still owed: give a reason to close the loan (written off, or repaid outside payroll)')
        changes['status'] = b['status']
    if 'note' in b:
        changes['note'] = (b.get('note') or '').strip() or None
    if not changes:
        raise BadRequestError('nothing to change')
    before = {k: str(getattr(loan, k)) if getattr(loan, k) is not None else None for k in changes}
    Loan.objects.for_company(cid).filter(pk=lid).update(**changes)
    shown = {k: str(v) if v is not None else None for k, v in changes.items()}
    audit('update', 'loan', actor_id=user.id, row_id=str(lid), before=before,
          after={**shown, **after_extra, 'reason': b.get('reason'), 'remaining': f'{remaining:.2f}'})
    return {'id': str(lid), **shown, 'remaining': f'{remaining:.2f}'}


def _replan(loan: Loan, months: list[dict], remaining) -> dict:
    """A month-wise plan's months after the last one an instalment was taken in are replaced; they must add up to what
    is still owed."""
    taken = [(y, m) for y, m in LoanInstallment.objects.filter(loan_id=loan.pk)
             .values_list('payslip__run__period__bs_year', 'payslip__run__period__bs_month')]
    last = max(taken) if taken else None
    new: dict[tuple[int, int], object] = {}
    for r in months:
        key = (int(r['bsYear']), int(r['bsMonth']))
        if last and key <= last:
            raise BadRequestError(f'{_label(*key)} is already recovered; list only later months')
        if key in new:
            raise BadRequestError(f'{_label(*key)} is listed twice')
        if not D(r['amount']) > 0:
            raise BadRequestError(f'{_label(*key)}: the amount must be more than 0')
        new[key] = D(r['amount'])
    total = sum(new.values(), D(0))
    if total != remaining:
        raise BadRequestError(f'the months add up to {fx(total)}, but {fx(remaining)} is still owed')
    keep = LoanSchedule.objects.filter(loan_id=loan.pk)
    if last:
        keep = keep.filter(tuple_at_least('', *_next(*last)))
    keep.delete()
    LoanSchedule.objects.bulk_create([LoanSchedule(loan_id=loan.pk, bs_year=y, bs_month=m, amount=a) for (y, m), a in sorted(new.items())])
    all_months = list(LoanSchedule.objects.filter(loan_id=loan.pk).values_list('bs_year', 'bs_month', 'amount'))
    first = min((y, m) for y, m, _ in all_months)
    return {'installments': len(all_months), 'emi': fx(max(a for _, _, a in all_months)),
            'start_bs_year': first[0], 'start_bs_month': first[1]}


# ---------------------------------------------------------------- what a pay run recovers

def loan_inputs(employee_id: str, bs_year: int, bs_month: int) -> list[dict]:
    """The engine's loans for one employee and BS month: active loans that have started, with what is still owed (after
    the opening balance and Empora's instalments) and this month's instalment: the monthly amount, or the month-wise
    plan's amount for this month (none when the month is not in the plan). A loan with a head carries its code."""
    paid = sum_of(LoanInstallment.objects.filter(loan_id=OuterRef('pk')), 'amount', group='loan_id')
    planned = LoanSchedule.objects.filter(loan_id=OuterRef('pk'), bs_year=bs_year, bs_month=bs_month).values('amount')[:1]
    loans = (Loan.objects.filter(tuple_at_most('start_', bs_year, bs_month), employee_id=employee_id, status=Loan.Status.ACTIVE)
             .annotate(paid=paid, planned=Subquery(planned)).order_by('created_at', 'id')
             .values('id', 'emi', 'principal', 'opening_repaid', 'kind', 'paid', 'schedule_mode', 'planned', code=F('scheme__code')))
    out = []
    with localcontext(ENGINE_CONTEXT):
        for ln in loans:
            remaining = D(ln['principal']) - D(ln['opening_repaid']) - D(ln['paid'])
            if not remaining > 0:
                continue
            emi = ln['emi'] if ln['schedule_mode'] == Mode.FIXED else (ln['planned'] if ln['planned'] is not None else D(0))
            item = {'id': str(ln['id']), 'emi': str(emi) if ln['schedule_mode'] == Mode.FIXED else fx(emi), 'remaining': fx(remaining),
                    'kind': ln['kind']}
            if ln['code']:
                item['code'] = ln['code']
            out.append(item)
    return out


def with_loan_components(company_id: str, components: list[dict], loans: list[dict]) -> list[dict]:
    """The employee's structure plus the head of every scheme their loans are recovered on (the company may rename
    it); the structure need not list them."""
    needed = [c for c in dict.fromkeys(ln['code'] for ln in loans if ln.get('code')) if not any(x['code'] == c for x in components)]
    if not needed:
        return components
    comps = {c['code']: c for c in SalaryComponent.objects.for_company(company_id).filter(code__in=needed, active=True)
             .values('code', 'name_en', 'name_ne', 'rounding', 'sort_order', 'type')
             if c['type'] == SalaryComponent.Type.DEDUCTION}
    schemes = {s['code']: s for s in LoanScheme.objects.for_company(company_id).filter(code__in=needed).values('code', 'name', 'sort_order')}
    return [*components, *(_component(comps.get(c), schemes.get(c) or {'code': c, 'name': c, 'sort_order': 0}) for c in needed)]


def outstanding(employee_id: str) -> list[dict]:
    """What is still owed on each running loan or advance, by head: what a final settlement recovers in full."""
    repaid = sum_of(LoanInstallment.objects.filter(loan_id=OuterRef('pk')), 'amount', group='loan_id')
    rows = (Loan.objects.filter(employee_id=employee_id, status=Loan.Status.ACTIVE).annotate(repaid=repaid)
            .values('principal', 'opening_repaid', 'repaid', 'kind', code=F('scheme__code'), name=F('scheme__name')))
    by: dict[str, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for r in rows:
            left = D(r['principal']) - D(r['opening_repaid']) - D(r['repaid'])
            if not left > 0:
                continue
            code = r['code'] or 'LOAN'
            cur = by.setdefault(code, {'code': code, 'name': r['name'] or 'Loan instalment', 'loans': 0, 'outstanding': D(0)})
            cur['loans'] += 1
            cur['outstanding'] = cur['outstanding'] + left
        return [{**v, 'outstanding': fx(v['outstanding'])} for v in by.values()]


# ---------------------------------------------------------------- the opening balance load (Rigo's register)

_ALIASES = {
    'employee': ('employee code', 'emp_code', 'eid', 'employee id', 'ein', 'code'),
    'scheme': ('head', 'scheme', 'deduction', 'deduction name', 'type', 'loan or advance'),
    'amount': ('amount', 'advance amount', 'loan amount', 'principal'),
    'terms': ('terms', 'installments', 'instalments', 'to be paid over', 'no of repayments'),
    'start': ('start', 'start month', 'start date', 'payment starts from', 'starts'),
    'monthly': ('monthly deduction', 'monthly', 'monthly repayment amount', 'emi', 'instalment'),
    'deducted': ('deducted', 'paid', 'recovered'),
    'remaining': ('remaining', 'remaining amount', 'remaining advance amount', 'balance'),
    'taken_on': ('taken on', 'taken_on'),
    'note': ('note', 'reason'),
}
_MONTH_NAMES = {n.lower(): i + 1 for i, n in enumerate(BS_MONTH_NAMES_EN)}


def _bs_month(v: str) -> tuple[int, int]:
    """'2083-01', '2083/01', '2083-01-15' or 'Baishakh 2083' / 'Baishakh - 2083' / 'Baishakh/2083'."""
    s = v.strip()
    m = re.match(r'^(\d{4})[-/.](\d{1,2})(?:[-/.]\d{1,2})?$', s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.match(r'^([A-Za-z]+)\s*[-/ ]\s*(\d{4})$', s)
        if not m or m.group(1).lower() not in _MONTH_NAMES:
            raise ValueError(f'"{v}" is not a BS month (write 2083-01 or Baishakh 2083)')
        y, mo = int(m.group(2)), _MONTH_NAMES[m.group(1).lower()]
    if not 1 <= mo <= 12 or not 2000 <= y <= 2200:
        raise ValueError(f'"{v}" is not a BS month')
    return y, mo


def _money(v: str, what: str):
    s = (v or '').replace(',', '').strip()
    if s in ('', '-'):
        return None
    if not re.match(r'^\d+(\.\d{1,2})?$', s):
        raise ValueError(f'{what} "{v}" is not an amount')
    return D(s)


def import_loans(user: AuthUser, text_: str | None, *, dry_run: bool = False) -> dict:
    """POST /payroll/loans/import: Rigo's Loan and Advances register as CSV, one running loan or advance a row:
    employee code (Rigo's employee ID), head (name or code), amount, terms, start month, monthly deduction, deducted,
    remaining, and optionally taken on (BS date) and note. Empora recovers exactly the remaining balance, at the
    monthly deduction, from the start month on; a row of zero (Rigo's placeholder) is kept as it is. All rows or none;
    a row already loaded (same employee, head, amount and start) is skipped. dryRun shows what would be loaded."""
    _require(user)
    if not text_:
        raise BadRequestError('send CSV as text/csv body or {"csv": "..."}')
    rws = list(csv.reader(io.StringIO(text_.lstrip('﻿'))))
    if len(rws) < 2:
        raise BadRequestError('CSV needs a header row and at least one data row')
    if len(rws) > 2001:
        raise BadRequestError('CSV has more than 2,000 data rows; split the file')
    header = [h.strip().lower() for h in rws[0]]
    col: dict[str, int] = {}
    for key, names in _ALIASES.items():
        for i, h in enumerate(header):
            if h in names and key not in col:
                col[key] = i
    for need in ('employee', 'scheme', 'amount', 'start', 'monthly', 'remaining'):
        if need not in col:
            raise BadRequestError(f"missing column {_ALIASES[need][0]}")
    cid = company_id_of(user)
    ensure_loan_defaults(cid, user.id)
    by_code = {c.lower(): str(i) for i, c in Employee.objects.for_company(cid).values_list('id', 'emp_code')}
    schemes = list(LoanScheme.objects.for_company(cid).values('id', 'code', 'name', 'kind', 'active'))
    scheme_by = {**{s['name'].lower(): s for s in schemes}, **{s['code'].lower(): s for s in schemes}}
    errors: list[dict] = []
    warnings: list[dict] = []
    rows: list[dict] = []
    with localcontext(ENGINE_CONTEXT):
        for n in range(1, len(rws)):
            raw = rws[n]
            get = lambda k: (raw[col[k]].strip() if k in col and col[k] < len(raw) else '')  # noqa: E731
            if not any(x.strip() for x in raw):
                continue
            line = n + 1
            try:
                code = get('employee')
                eid = by_code.get(code.lower())
                if not eid:
                    raise ValueError(f'no employee with code {code}')
                if is_self(user, eid):
                    raise ValueError('your own loans and advances are recorded by another HR or payroll user')
                s = scheme_by.get(get('scheme').lower())
                if not s:
                    raise ValueError(f'no loan or advance head called {get("scheme")}')
                amt = _money(get('amount'), 'amount')
                monthly = _money(get('monthly'), 'monthly deduction')
                left = _money(get('remaining'), 'remaining')
                deducted = _money(get('deducted'), 'deducted') if 'deducted' in col else None
                if amt is None or monthly is None or left is None:
                    raise ValueError('amount, monthly deduction and remaining are needed (0 where Rigo shows none)')
                if left > amt:
                    raise ValueError(f'remaining {fx(left)} is more than the amount {fx(amt)}')
                start = _bs_month(get('start'))
                terms_s = get('terms')
                if terms_s and not re.match(r'^\d+$', terms_s):
                    raise ValueError(f'terms "{terms_s}" is not a number')
                terms = int(terms_s) if terms_s else (_installments_for(amt, monthly) if monthly > 0 else 1)
                taken = None
                if get('taken_on'):
                    from engines.bs_calendar import bs_to_ad
                    try:
                        taken = bs_to_ad(parse_bs(get('taken_on')))
                    except (BsRangeError, ValueError) as e:
                        raise ValueError(f'taken on "{get("taken_on")}" is not a BS date (YYYY-MM-DD)') from e
                if deducted is not None and deducted + left != amt:
                    warnings.append({'row': line, 'message': f'deducted {fx(deducted)} and remaining {fx(left)} do not add up to '
                                                             f'{fx(amt)}; the remaining balance is used'})
            except ValueError as e:
                errors.append({'row': line, 'message': str(e)})
                continue
            rows.append({'row': line, 'employeeId': eid, 'empCode': code, 'scheme': s, 'principal': amt, 'opening': amt - left,
                         'emi': monthly, 'installments': max(1, terms), 'start': start, 'takenOn': taken, 'remaining': left,
                         'note': get('note') or None})
    if errors:
        raise BadRequestError('some rows have errors; nothing was loaded', {'errors': errors, 'warnings': warnings})
    have = {(str(e), str(s), fx(p), y, m) for e, s, p, y, m in Loan.objects.for_company(cid).filter(scheme_id__isnull=False)
            .values_list('employee_id', 'scheme_id', 'principal', 'start_bs_year', 'start_bs_month')}
    out = []
    for r in rows:
        key = (r['employeeId'], str(r['scheme']['id']), fx(r['principal']), *r['start'])
        out.append({'row': r['row'], 'empCode': r['empCode'], 'scheme': r['scheme']['name'], 'amount': fx(r['principal']),
                    'monthly': fx(r['emi']), 'remaining': fx(r['remaining']), 'terms': r['installments'],
                    'start': _label(*r['start']), 'state': 'already loaded' if key in have else 'new'})
        r['skip'] = key in have
        have.add(key)
    if dry_run:
        return {'dryRun': True, 'rows': out, 'warnings': warnings, 'new': sum(1 for r in rows if not r['skip'])}
    loaded = 0
    with transaction.atomic():
        for r in rows:
            if r['skip']:
                continue
            p = {'principal': r['principal'], 'opening': r['opening'], 'emi': r['emi'], 'installments': r['installments'],
                 'start': r['start'], 'plan': {}}
            loan = _save_loan(user, r['employeeId'], r['scheme'], p, kind=_kind_of(r['scheme']['kind']), taken_on=r['takenOn'],
                              mode=Mode.FIXED, account_ref=None, note=r['note'])
            audit('create', 'loan', actor_id=user.id, row_id=str(loan.pk),
                  after={'source': 'rigo_register', 'row': r['row'], 'employeeId': r['employeeId'], 'scheme': r['scheme']['code'],
                         'principal': fx(r['principal']), 'openingRepaid': fx(r['opening']), 'emi': fx(r['emi']),
                         'installments': r['installments'], 'start': list(r['start'])})
            loaded += 1
    return {'loaded': loaded, 'skipped': sum(1 for r in rows if r['skip']), 'rows': out, 'warnings': warnings}
