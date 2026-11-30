"""
The settlement review of an exit (EV-6), RigoHR's Separation Process steps Cashable Leaves, Loans & Advances, Pay
Calculation and Approval, on the exit:

- Leave: per encashable type, the days the leave rules allow on leaving (the default, split into RigoHR's regular and
  retirement encashment) and the days HR decides to pay, with a note.
- Loans and recoveries: each outstanding loan split between what the run deducts and what is recovered outside payroll
  (closing the loan at the lock); other recoveries through the run; items payable outside payroll.
- Pay: each head of the settlement payslip with its default (the monthly amount), calculated and final amount; a final
  amount set here is what the run pays for that head, with the note.
- Approval: the final-settlement pay run (calculated, reviewed, approved and locked by two HR users).

The final-settlement run reads the review (`for_run`), stores its revision and refuses to lock when the review changed
after the calculation (`assert_unchanged`); at the lock the review is frozen and outside recoveries close their loans
(`on_locked`). An exit "Without settlement" has no review. The statement prints it all, like the payslip.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import BS_MONTH_NAMES_EN
from engines.payroll import format_npr
from engines.payroll.encashment import encashment_amount

from empora.core.audit import audit
from empora.core.bsdate import bs_label
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import IsoDateField, MoneyField, plain, validate
from empora.db.models import (Company, Employee, EmployeeExit, ExitSettlement, ExitSettlementLine, PayrollRun, Payslip, PayslipLine,
                              SalaryAssignment)

Kind = ExitSettlementLine.Kind
ZERO = Decimal(0)
# Payslip lines that are not pay heads a review can set: totals, rounding, loans (split per loan) and the review's own
# recovery line.
RECOVERY_CODE = 'SETTLEMENT_RECOVERY'
NOT_HEADS = frozenset({'GROSS', 'TAXABLE', 'LOAN', 'ROUNDING', RECOVERY_CODE})
RECOVERY_COMPONENT = {'code': RECOVERY_CODE, 'type': 'deduction', 'nameEn': 'Other recovery (settlement)', 'nameNe': None,
                      'dependsOnPaymentDays': False, 'taxable': False, 'rounding': 'paisa', 'sortOrder': 97}
COUNTING = (EmployeeExit.Status.PENDING, EmployeeExit.Status.ACCEPTED, EmployeeExit.Status.COMPLETED)


# ---------------------------------------------------------------- request bodies

def _note():
    return serializers.CharField(max_length=500, required=False, allow_null=True, allow_blank=True)


class LeaveIn(serializers.Serializer):
    leaveTypeId = serializers.UUIDField()
    days = serializers.DecimalField(max_digits=9, decimal_places=3, min_value=Decimal(0), allow_null=True)
    note = _note()


class LoanIn(serializers.Serializer):
    loanId = serializers.UUIDField()
    payroll = MoneyField(allow_null=True)
    outside = MoneyField(allow_null=True, required=False)
    receivedOn = IsoDateField(required=False, allow_null=True)
    note = _note()


class HeadIn(serializers.Serializer):
    code = serializers.RegexField(r'^[A-Z][A-Z0-9_]{1,30}$')
    amount = MoneyField(allow_null=True)
    note = _note()


class LineIn(serializers.Serializer):
    kind = serializers.ChoiceField((Kind.RECOVERY.value, Kind.PAYABLE.value))
    description = serializers.CharField(min_length=1, max_length=200)
    amount = MoneyField()
    note = _note()


class ItemIn(serializers.Serializer):
    description = serializers.CharField(min_length=1, max_length=200)
    amount = MoneyField()
    note = _note()


class SettlementIn(serializers.Serializer):
    leave = LeaveIn(many=True, required=False)
    loans = LoanIn(many=True, required=False)
    heads = HeadIn(many=True, required=False)
    recoveries = ItemIn(many=True, required=False)
    payables = ItemIn(many=True, required=False)
    note = _note()


# ---------------------------------------------------------------- reading

def _s(v) -> str | None:
    return None if v is None else str(v)


def _money(v) -> str | None:
    return None if v is None else f'{Decimal(v):.2f}'


def _days(v) -> str | None:
    """Days as people write them: 12, 12.5, -3."""
    if v is None:
        return None
    d = Decimal(str(v))
    return f'{d.quantize(Decimal(1))}' if d == d.to_integral_value() else f'{d.normalize():f}'


def settlement_of(company_id: str, exit_id: str) -> ExitSettlement | None:
    return ExitSettlement.objects.for_company(company_id).filter(exit_id=exit_id).first()


def _lines(s: ExitSettlement | None) -> list[ExitSettlementLine]:
    return list(s.lines.order_by('created_at', 'id')) if s else []


def latest_payslip(company_id: str, employee_id: str) -> dict | None:
    """The employee's settlement payslip in the newest final-settlement run that is not cancelled."""
    p = (Payslip.objects.for_company(company_id).filter(employee_id=employee_id, run__run_type=PayrollRun.RunType.FINAL_SETTLEMENT)
         .exclude(run__status=PayrollRun.Status.CANCELLED).order_by('-run__created_at', '-created_at')
         .values('id', 'run_id', 'inputs_snapshot', 'gross', 'total_deductions', 'net', 'tds', run_status=F('run__status'),
                 locked_at=F('run__locked_at'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month')).first())
    if not p:
        return None
    p['lines'] = list(PayslipLine.objects.for_company(company_id).filter(payslip_id=p['id']).order_by('sort_order', 'component_code')
                      .values('component_code', 'type', 'name_en', 'amount', 'basis'))
    return p


def _base_amounts(company_id: str, employee_id: str, on) -> dict:
    """The monthly amounts of the salary on the last working day (or the latest salary that started before it)."""
    mine = SalaryAssignment.objects.for_company(company_id).filter(employee_id=employee_id)
    row = (mine.filter(valid__contains=on).values_list('base_amounts', flat=True).first()
           or mine.filter(valid__startswith__lte=on)
           .order_by('-valid__startswith').values_list('base_amounts', flat=True).first())
    return row or {}


def _basic_on(company_id: str, employee_id: str, on) -> Decimal | None:
    """The basic salary leave is encashed on (RigoHR at HKU: "based on Basic Salary")."""
    v = _base_amounts(company_id, employee_id, on).get('BASIC')
    return Decimal(str(v)) if v not in (None, '') else None


def build(company_id: str, x: dict) -> dict:
    """GET /lifecycle/exits/<id>/settlement: the four steps of the review for one exit (`x` from load_exit)."""
    from empora.payroll import loan_port
    from empora.payroll.leave_reports import divisor_on
    from empora.payroll.settlement import leave_balances
    from .service import settlement_status
    ex = (EmployeeExit.objects.for_company(company_id).filter(pk=x['id'])
          .values('without_settlement', 'do_not_process_pay', 'accepted_lwd', 'proposed_lwd', 'status').get())
    lwd = ex['accepted_lwd'] or ex['proposed_lwd']
    if ex['without_settlement']:
        return {'required': False, 'exitId': x['id'], 'status': 'none'}
    s = settlement_of(company_id, x['id'])
    lines = _lines(s)
    slip = latest_payslip(company_id, x['employee_id'])
    settled = bool(s and s.settled_at)
    snap = (slip or {}).get('inputs_snapshot') or {}

    # Leave: from the ledger while open; once paid, as the settlement payslip recorded it.
    by_type = {str(ln.leave_type_id): ln for ln in lines if ln.kind == Kind.LEAVE}
    if settled and snap.get('encashment') is not None:
        balances = snap['encashment']
    else:
        balances = leave_balances(x['employee_id'], {k: ln.final_days for k, ln in by_type.items()})
    basic = _basic_on(company_id, x['employee_id'], lwd)
    divisor = divisor_on(company_id, lwd.isoformat())
    leave = []
    for b in balances:
        ln = by_type.get(b['leaveTypeId'])
        default = Decimal(str(b.get('defaultDays', b['days'])))
        final = Decimal(str(b['days']))
        leave.append({'leaveTypeId': b['leaveTypeId'], 'code': b.get('code'), 'name': b.get('name') or b.get('code'),
                      'balance': _days(b.get('balance', b['days'])), 'defaultDays': _days(default), 'days': _days(final),
                      'regular': _days(b.get('regular', final)), 'retirement': _days(b.get('retirement', 0)),
                      'defaultAmount': _money(encashment_amount(default, basic, divisor)) if basic is not None else None,
                      'amount': _money(encashment_amount(final, basic, divisor)) if basic is not None else None,
                      'note': ln.note if ln else None, 'changed': bool(ln and ln.final_days is not None and ln.final_days != default)})

    # Loans: each active loan, or any the review already decided.
    by_loan = {str(ln.loan_id): ln for ln in lines if ln.kind == Kind.LOAN}
    loans = []
    for ln_ in loan_port.loans_of(company_id, x['employee_id'], include_ids=list(by_loan)):
        d = by_loan.get(ln_['id'])
        outstanding = ln_['outstanding'] if not settled else (d.default_amount if d and d.default_amount is not None else ln_['outstanding'])
        payroll = d.final_amount if d and d.final_amount is not None else outstanding
        outside = d.outside_amount if d and d.outside_amount is not None else ZERO
        loans.append({'loanId': ln_['id'], 'kind': ln_['kind'], 'scheme': ln_['schemeLabel'], 'note': d.note if d else None,
                      'description': ln_['note'] or f"{ln_['schemeLabel']} from {ln_['start']}", 'principal': _money(ln_['principal']),
                      'outstanding': _money(outstanding), 'payroll': _money(payroll), 'outside': _money(outside),
                      'left': _money(max(outstanding - payroll - outside, ZERO)), 'receivedOn': _s(d.received_on) if d else None,
                      'status': ln_['status']})
    item = lambda ln: {'id': str(ln.id), 'description': ln.description, 'amount': _money(ln.final_amount), 'note': ln.note}  # noqa: E731
    recoveries = [item(ln) for ln in lines if ln.kind == Kind.RECOVERY]
    payables = [item(ln) for ln in lines if ln.kind == Kind.PAYABLE]

    # Pay: the heads of the settlement payslip (or of the salary before the run is calculated).
    by_head = {ln.component_code: ln for ln in lines if ln.kind == Kind.HEAD}
    base = _base_amounts(company_id, x['employee_id'], lwd)
    heads, seen = [], set()
    for pl in (slip or {}).get('lines') or []:
        code = pl['component_code']
        if code in NOT_HEADS or pl['type'] not in ('earning', 'deduction'):
            continue
        seen.add(code)
        ov = (pl['basis'] or {}).get('override') or {}
        d = by_head.get(code)
        heads.append({'code': code, 'name': pl['name_en'], 'type': pl['type'],
                      'default': _money(base[code]) if base.get(code) not in (None, '') else None,
                      'calculated': ov.get('calculated') or _money(pl['amount']), 'final': _money(pl['amount']),
                      'set': _money(d.final_amount) if d else None, 'note': d.note if d else ov.get('note')})
    for code, d in by_head.items():
        if code not in seen:
            heads.append({'code': code, 'name': code, 'type': None, 'default': _money(base.get(code)) if base.get(code) else None,
                          'calculated': None, 'final': _money(d.final_amount), 'set': _money(d.final_amount), 'note': d.note})
    if not slip:
        for code, v in base.items():
            if code not in by_head and v not in (None, ''):
                heads.append({'code': code, 'name': code, 'type': None, 'default': _money(v), 'calculated': None, 'final': None,
                              'set': None, 'note': None})

    review_rev = (snap.get('settlementReview') or {}).get('revision')
    status = settlement_status(company_id, x['employee_id'], lwd)
    run = status['run']
    if slip:
        run = {'id': str(slip['run_id']), 'status': slip['run_status'], 'locked': bool(slip['locked_at']),
               'payslipId': str(slip['id']), 'bsYear': slip['bs_year'], 'bsMonth': slip['bs_month'],
               'gross': _money(slip['gross']), 'deductions': _money(slip['total_deductions']), 'net': _money(slip['net'])}
    return {
        'required': True, 'exitId': x['id'], 'status': 'paid' if settled else 'open', 'revision': s.revision if s else 0,
        'note': s.note if s else None, 'lastWorkingDay': str(lwd), 'salary': _money(basic), 'divisor': divisor,
        'leave': leave, 'loans': loans, 'recoveries': recoveries, 'payables': payables, 'heads': heads,
        'run': run, 'period': status['period'], 'duesDeadline': status['duesDeadline'],
        # The run was calculated before the latest change: calculate it again before approving.
        'stale': bool(slip and not slip['locked_at'] and s and s.revision and review_rev != s.revision),
        'totals': {'leave': _money(sum((Decimal(r['amount']) for r in leave if r['amount']), ZERO)),
                   'loansPayroll': _money(sum((Decimal(r['payroll']) for r in loans), ZERO)),
                   'loansOutside': _money(sum((Decimal(r['outside']) for r in loans), ZERO)),
                   'recoveries': _money(sum((Decimal(r['amount']) for r in recoveries), ZERO)),
                   'payables': _money(sum((Decimal(r['amount']) for r in payables), ZERO))},
    }


# ---------------------------------------------------------------- changing

def _open_settlement(company_id: str, x: dict, actor_id: str) -> ExitSettlement:
    ex = (EmployeeExit.objects.for_company(company_id).select_for_update().filter(pk=x['id'])
          .values('status', 'without_settlement').get())
    if ex['status'] not in COUNTING:
        raise ConflictError(f"exit is {ex['status']}")
    if ex['without_settlement']:
        raise ConflictError('this exit is "Without settlement": there is nothing to settle')
    s, _ = ExitSettlement.objects.for_company(company_id).get_or_create(
        exit_id=x['id'], defaults={'company_id': company_id, 'employee_id': x['employee_id'], 'updated_by_id': actor_id})
    s = ExitSettlement.objects.for_company(company_id).select_for_update().get(pk=s.pk)
    if s.settled_at:
        raise ConflictError('the settlement has been paid (its run is locked); it can no longer change')
    return s


def _bump(s: ExitSettlement, actor_id: str) -> None:
    (ExitSettlement.objects.for_company(s.company_id).filter(pk=s.pk)
     .update(revision=F('revision') + 1, updated_by_id=actor_id, updated_at=Now()))


def _snapshot(s: ExitSettlement) -> list[dict]:
    return [{k: _s(v) for k, v in ln.items()} for ln in s.lines.order_by('kind', 'created_at')
            .values('kind', 'leave_type_id', 'loan_id', 'component_code', 'description', 'final_days', 'final_amount', 'outside_amount',
                    'note')]


def save(company_id: str, x: dict, body: dict, actor_id: str) -> None:
    """PUT /lifecycle/exits/<id>/settlement: HR's decisions. Each leave type, loan or head sent replaces its decision
    (null goes back to the default); recoveries and payables, when sent, replace the whole list."""
    from empora.payroll import loan_port
    from empora.payroll.settlement import leave_balances
    b = plain(validate(SettlementIn, body if isinstance(body, dict) else {}))
    with transaction.atomic():
        s = _open_settlement(company_id, x, actor_id)
        before = _snapshot(s)
        if b.get('leave'):
            have = {r['leaveTypeId']: r for r in leave_balances(x['employee_id'])}
            for it in b['leave']:
                r = have.get(it['leaveTypeId'])
                if not r:
                    raise BadRequestError('no encashable balance of that leave type')
                s.lines.filter(kind=Kind.LEAVE, leave_type_id=it['leaveTypeId']).delete()
                if it['days'] is None:
                    continue
                days = Decimal(str(it['days']))
                if days > max(Decimal(r['balance']), ZERO):
                    raise BadRequestError(f"{r['name']}: {_days(days)} days is more than the balance of {_days(r['balance'])}")
                ExitSettlementLine.objects.create(settlement=s, kind=Kind.LEAVE, leave_type_id=it['leaveTypeId'],
                                                  default_days=Decimal(r['defaultDays']), final_days=days, note=it.get('note') or None)
        if b.get('loans'):
            have = {ln['id']: ln for ln in loan_port.loans_of(company_id, x['employee_id'])}
            for it in b['loans']:
                ln = have.get(it['loanId'])
                if not ln:
                    raise BadRequestError('no outstanding loan or advance with that id')
                s.lines.filter(kind=Kind.LOAN, loan_id=it['loanId']).delete()
                if it['payroll'] is None and not Decimal(it.get('outside') or 0):
                    continue
                payroll = Decimal(it['payroll']) if it['payroll'] is not None else ln['outstanding']
                outside = Decimal(it.get('outside') or 0)
                if payroll < 0 or outside < 0:
                    raise BadRequestError('loan amounts cannot be negative')
                if payroll + outside > ln['outstanding']:
                    raise BadRequestError(f"{ln['schemeLabel']}: {payroll + outside:.2f} is more than the {ln['outstanding']:.2f} outstanding")
                ExitSettlementLine.objects.create(settlement=s, kind=Kind.LOAN, loan_id=it['loanId'], default_amount=ln['outstanding'],
                                                  final_amount=payroll, outside_amount=outside, received_on=it.get('receivedOn'),
                                                  note=it.get('note') or None)
        for it in b.get('heads') or []:
            s.lines.filter(kind=Kind.HEAD, component_code=it['code']).delete()
            if it['amount'] is None:
                continue
            if it['code'] in NOT_HEADS:
                raise BadRequestError(f"{it['code']} cannot be set here")
            ExitSettlementLine.objects.create(settlement=s, kind=Kind.HEAD, component_code=it['code'], final_amount=Decimal(it['amount']),
                                              note=it.get('note') or None)
        for key, kind in (('recoveries', Kind.RECOVERY), ('payables', Kind.PAYABLE)):
            if key in b:
                s.lines.filter(kind=kind).delete()
                for it in b[key]:
                    _item(s, kind, it)
        if 'note' in b:
            ExitSettlement.objects.for_company(company_id).filter(pk=s.pk).update(note=b['note'] or None)
        _bump(s, actor_id)
        audit('update', 'exit_settlement', actor_id=actor_id, row_id=str(s.pk), before={'lines': before}, after={'lines': _snapshot(s)})


def _item(s: ExitSettlement, kind: str, it: dict) -> ExitSettlementLine:
    amount = Decimal(it['amount'])
    if amount < 0:
        raise BadRequestError('the amount cannot be negative')
    return ExitSettlementLine.objects.create(settlement=s, kind=kind, description=it['description'].strip(), final_amount=amount,
                                             note=it.get('note') or None)


def add_line(company_id: str, x: dict, body: dict, actor_id: str) -> str:
    """POST /lifecycle/exits/<id>/settlement/lines: another recovery or an item payable outside payroll."""
    b = plain(validate(LineIn, body if isinstance(body, dict) else {}))
    with transaction.atomic():
        s = _open_settlement(company_id, x, actor_id)
        ln = _item(s, b['kind'], b)
        _bump(s, actor_id)
        audit('create', 'exit_settlement_line', actor_id=actor_id, row_id=str(ln.pk), after=b)
    return str(ln.pk)


def delete_line(company_id: str, x: dict, line_id: str, actor_id: str) -> None:
    with transaction.atomic():
        s = _open_settlement(company_id, x, actor_id)
        ln = s.lines.filter(pk=line_id).values('id', 'kind', 'description', 'final_amount').first()
        if not ln:
            raise NotFoundError('settlement line not found')
        s.lines.filter(pk=line_id).delete()
        _bump(s, actor_id)
        audit('delete', 'exit_settlement_line', actor_id=actor_id, row_id=str(line_id), before={k: _s(v) for k, v in ln.items()})


# ---------------------------------------------------------------- the final-settlement run

def for_run(company_id: str, employee_id: str) -> dict | None:
    """The review the final-settlement run applies for this employee (the newest exit that counts), or None:
    {'id', 'revision', 'leave': {leave type id: days}, 'loans': {loan id: amount the run deducts},
    'recoveries': [{'code', 'amount', 'note'}], 'heads': {code: {'amount', 'note'}}}."""
    x = (EmployeeExit.objects.for_company(company_id).filter(employee_id=employee_id, status__in=COUNTING)
         .order_by('-created_at').values('id', 'without_settlement').first())
    if not x or x['without_settlement']:
        return None
    s = settlement_of(company_id, x['id'])
    if not s or s.settled_at:
        return None
    out: dict[str, Any] = {'id': str(s.pk), 'revision': s.revision, 'leave': {}, 'loans': {}, 'recoveries': [], 'heads': {}}
    for ln in _lines(s):
        if ln.kind == Kind.LEAVE and ln.final_days is not None:
            out['leave'][str(ln.leave_type_id)] = ln.final_days
        elif ln.kind == Kind.LOAN:
            out['loans'][str(ln.loan_id)] = ln.final_amount if ln.final_amount is not None else ln.default_amount
        elif ln.kind == Kind.RECOVERY and ln.final_amount:
            out['recoveries'].append({'code': RECOVERY_CODE, 'amount': f'{ln.final_amount:.2f}',
                                      'note': ln.description + (f' ({ln.note})' if ln.note else '')})
        elif ln.kind == Kind.HEAD and ln.final_amount is not None:
            out['heads'][ln.component_code] = {'amount': f'{ln.final_amount:.2f}', 'note': ln.note}
    return out


def with_recovery_component(company_id: str, components: list[dict]) -> list[dict]:
    """The run's components plus the review's other-recovery deduction (a company component of that code names it)."""
    from empora.db.models import SalaryComponent
    if any(c['code'] == RECOVERY_CODE for c in components):
        return components
    custom = (SalaryComponent.objects.for_company(company_id).filter(code=RECOVERY_CODE, active=True)
              .values_list('name_en', flat=True).first())
    return [*components, {**RECOVERY_COMPONENT, 'nameEn': custom or RECOVERY_COMPONENT['nameEn']}]


def assert_unchanged(company_id: str, run_id: str) -> None:
    """Lock of a settlement: the review each payslip was calculated with must not have changed since."""
    for code, snap in (Payslip.objects.for_company(company_id).filter(run_id=run_id)
                       .values_list('employee__emp_code', 'inputs_snapshot')):
        ref = (snap or {}).get('settlementReview')
        if not ref:
            continue
        now = ExitSettlement.objects.for_company(company_id).filter(pk=ref['id']).values_list('revision', flat=True).first()
        if now is not None and now != ref['revision']:
            raise ConflictError(f'{code}: the settlement review changed after this run was calculated; calculate the run again')


def on_locked(company_id: str, run_id: str, actor_id: str | None) -> int:
    """Lock of a settlement: each review it paid is frozen, recoveries outside payroll are recorded and the loans they
    cover are closed. Returns the number of reviews settled."""
    from empora.payroll import loan_port
    done = 0
    for snap in Payslip.objects.for_company(company_id).filter(run_id=run_id).values_list('inputs_snapshot', flat=True):
        ref = (snap or {}).get('settlementReview')
        if not ref:
            continue
        if not (ExitSettlement.objects.for_company(company_id).filter(pk=ref['id'], settled_at__isnull=True)
                .update(settled_run_id=run_id, settled_at=Now())):
            continue
        done += 1
        loans = list(ExitSettlementLine.objects.for_company(company_id).filter(settlement_id=ref['id'], kind=Kind.LOAN)
                     .values('id', 'loan_id', 'outside_amount'))
        for ln in loans:
            if ln['outside_amount']:
                loan_port.record_outside_recovery(company_id, str(ln['loan_id']), ln['outside_amount'], settlement_line_id=str(ln['id']),
                                                  actor_id=actor_id)
        loan_port.close_repaid(company_id, [ln['loan_id'] for ln in loans])
        audit('settle', 'exit_settlement', actor_id=actor_id, row_id=str(ref['id']), after={'runId': str(run_id)})
    return done


def settlement_paid(company_id: str, employee_id: str) -> bool:
    """A final-settlement run paying this employee has been locked."""
    return (Payslip.objects.for_company(company_id)
            .filter(employee_id=employee_id, run__run_type=PayrollRun.RunType.FINAL_SETTLEMENT, run__locked_at__isnull=False)
            .exists())


def needs_settlement(company_id: str, employee_id: str, without_settlement: bool) -> bool:
    """Completing this exit waits for a locked final settlement: the employee is paid through payroll (has a salary)
    and the exit is not "Without settlement"."""
    if without_settlement:
        return False
    return (SalaryAssignment.objects.for_company(company_id).filter(employee_id=employee_id).exists()
            and not settlement_paid(company_id, employee_id))


# ---------------------------------------------------------------- statement

CSS = """body{font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:13px;color:#17191e;margin:32px auto;max-width:860px;line-height:1.55;padding:0 24px}
h1{font-size:20px;margin:0;font-weight:600;letter-spacing:-.01em}h2{font-size:14px;font-weight:600;margin:24px 0 6px}.sub{color:#6b707b}
.hdr{display:flex;justify-content:space-between;align-items:flex-end;padding-bottom:16px;border-bottom:1px solid #e6e7ea}
.meta{display:grid;grid-template-columns:repeat(3,1fr);gap:12px 24px;margin:20px 0}.meta div span{color:#6b707b;display:block;font-size:11.5px}
table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:500;color:#6b707b;font-size:12px;padding:6px 8px 6px 0;border-bottom:1px solid #e6e7ea}
td{padding:6px 8px 6px 0;border-bottom:1px solid #f0f0f2;vertical-align:top}.amt{text-align:right;font-variant-numeric:tabular-nums}.muted{color:#9aa0aa}
tr.tot td{font-weight:600;border-bottom:none}
.net{margin-top:24px;padding:18px 20px;border:1px solid #e6e7ea;border-radius:12px;display:flex;justify-content:space-between;align-items:center}
.net b{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}
.foot{margin-top:24px;font-size:11px;color:#6b707b;border-top:1px solid #e6e7ea;padding-top:10px}
@media print{body{margin:10mm auto}}"""


def statement_html(company_id: str, x: dict) -> str:
    """GET /lifecycle/exits/<id>/settlement/statement: the printable settlement statement."""
    from empora.payroll.compliance import esc
    r = build(company_id, x)
    if not r.get('required'):
        raise ConflictError('this exit is "Without settlement": there is no settlement statement')
    company = Company.objects.filter(pk=company_id).values_list('name_en', flat=True).first() or ''
    e = Employee.objects.for_company(company_id).filter(pk=x['employee_id']).values('emp_code', 'name_en', 'join_date').get()
    ex = EmployeeExit.objects.for_company(company_id).filter(pk=x['id']).values('kind', 'accepted_lwd', 'proposed_lwd').get()

    def n(v):
        return '—' if v in (None, '') else format_npr(v, 'latin')

    def table(head: list[tuple[str, bool]], rows: list[list], empty: str) -> str:
        th = ''.join(f'<th class="amt">{esc(h)}</th>' if right else f'<th>{esc(h)}</th>' for h, right in head)
        if not rows:
            return f'<table><thead><tr>{th}</tr></thead><tbody><tr><td colspan="{len(head)}" class="muted">{esc(empty)}</td></tr></tbody></table>'
        body = ''.join('<tr>' + ''.join(f'<td class="amt">{c}</td>' if head[i][1] else f'<td>{c}</td>' for i, c in enumerate(row)) + '</tr>'
                       for row in rows)
        return f'<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'

    run = r['run'] or {}
    month = f"{BS_MONTH_NAMES_EN[run['bsMonth'] - 1]} {run['bsYear']}" if run.get('bsMonth') else '—'
    run_state = 'Paid (run locked)' if run.get('locked') else (f"Run {run['status']}" if run.get('status') else 'No settlement run yet')
    pay = [[esc(h['name']), n(h['default']), n(h['calculated']), n(h['final']), esc(h['note'] or '')]
           for h in r['heads'] if h['type'] == 'earning']
    ded = [[esc(h['name']), n(h['default']), n(h['calculated']), n(h['final']), esc(h['note'] or '')]
           for h in r['heads'] if h['type'] == 'deduction']
    head5 = [('Head', False), ('Default', True), ('Calculated', True), ('Final', True), ('Note', False)]
    leave = [[esc(lv['name']), _days(lv['balance']), _days(lv['defaultDays']), _days(lv['days']), _days(lv['regular']),
              _days(lv['retirement']), n(lv['amount']), esc(lv['note'] or '')] for lv in r['leave']]
    loans = [[esc(ln['description']), n(ln['outstanding']), n(ln['payroll']), n(ln['outside']), n(ln['left']), esc(ln['note'] or '')]
             for ln in r['loans']]
    rec = [[esc(i['description']), n(i['amount']), esc(i['note'] or '')] for i in r['recoveries']]
    pyb = [[esc(i['description']), n(i['amount']), esc(i['note'] or '')] for i in r['payables']]
    lwd = ex['accepted_lwd'] or ex['proposed_lwd']
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Settlement {esc(e["emp_code"])}</title>\n<style>\n{CSS}\n</style></head><body>\n'
            f'<div class="hdr"><div><h1>{esc(company)}</h1><div class="sub">Final settlement statement</div></div>'
            f'<div class="sub">{esc(run_state)}</div></div>\n'
            '<div class="meta">'
            f'<div><span>Employee</span>{esc(e["name_en"])} ({esc(e["emp_code"])})</div>'
            f'<div><span>Joined</span>{esc(bs_label(e["join_date"])) if e["join_date"] else "—"}</div>'
            f'<div><span>Last working day</span>{esc(bs_label(lwd))}</div>'
            f'<div><span>Separation</span>{esc(str(ex["kind"]).replace("_", " ").capitalize())}</div>'
            f'<div><span>Settlement month</span>{esc(month)}</div>'
            f'<div><span>Leave encashment</span>days × {n(r["salary"])} ÷ {r["divisor"]}</div></div>\n'
            f'<h2>Pay</h2>{table(head5, pay, "No settlement run calculated yet")}\n'
            f'<h2>Deductions</h2>{table(head5, ded, "None")}\n'
            '<h2>Leave encashed</h2>'
            + table([('Leave', False), ('Balance', True), ('Allowed', True), ('Paid days', True), ('Regular', True), ('Retirement', True),
                     ('Amount', True), ('Note', False)], leave, 'No encashable leave') + '\n'
            '<h2>Loans and advances</h2>'
            + table([('Loan', False), ('Outstanding', True), ('From pay', True), ('Outside payroll', True), ('Left', True), ('Note', False)],
                    loans, 'None') + '\n'
            f'<h2>Other recoveries</h2>{table([("Item", False), ("Amount", True), ("Note", False)], rec, "None")}\n'
            f'<h2>Payable outside payroll</h2>{table([("Item", False), ("Amount", True), ("Note", False)], pyb, "None")}\n'
            f'<div class="net"><div><div class="sub">Net pay of the settlement</div>'
            f'<div class="sub">Gross {n(run.get("gross"))} · deductions {n(run.get("deductions"))}</div></div><b>NPR {n(run.get("net"))}</b></div>\n'
            f'<div class="foot">Payable outside payroll: NPR {n(r["totals"]["payables"])}. Recovered outside payroll: NPR '
            f'{n(r["totals"]["loansOutside"])}.</div>\n</body></html>')
