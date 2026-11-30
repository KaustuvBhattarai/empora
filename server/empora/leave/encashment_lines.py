"""
Year-end leave encashment paid through payroll (docs/rigo-parity/05-leave.md LV-3), as RigoHR pays it at HKU: the
leave year-end (year_end.py) takes the encashed days off the ledger on the year's last day and leaves one pending line
per employee and type (leave_encashment). A pay run pays them under Leave Encashment, days × basic ÷ the company's
divisor (HKU: fixed 30), and its lock marks them paid; nothing is debited twice.

- A regular run pays the pending lines of its people only when HR includes them (run params `leaveEncashment`, the
  Inputs step); pre-flight says how many people and days are waiting. A final settlement always pays the leaver's.
- Calculating a run claims the lines it pays (pay_run_id), so no other run can pay them; calculating again or
  cancelling the run gives them back first. The lock refuses a run whose lines changed since it was calculated, then
  marks them paid with the payslip.
- HR can cancel a pending line with a reason: the days go back to the balance, dated the year end (the year end did
  not encash them after all). A paid line cannot be cancelled.

The payroll app calls, inside its own transactions:

    release_run(company_id, run_id)                      # start of a (re)compute, and cancelling the run
    claim(company_id, run, employee_id) -> [line]        # the lines this run pays for the employee
    preview(company_id, run, employee_ids) -> dict       # pre-flight and the Inputs step
    assert_unchanged(company_id, run)                    # lock
    settle_run(company_id, run_id) -> int                # lock: paid
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.errors import ConflictError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import plain, validate
from empora.db.models import LeaveEncashment, LeaveLedger, PayrollRun, Payslip

from .serializers import EncashmentCancelIn, EncashmentQueryIn

Status = LeaveEncashment.Status
RunType = PayrollRun.RunType
#: The run param HR sets on the Inputs step of a regular run.
PARAM = 'leaveEncashment'
SNAPSHOT = 'yearEndEncashment'
#: Run states in which a line it holds may still be cancelled (it is not approved or paid yet).
OPEN_RUN = ('draft', 'preflight_failed', 'computed', 'reviewed', 'cancelled')


def _days(d: Decimal) -> str:
    return f'{Decimal(d):.3f}'


def pays(run: dict) -> bool:
    """Whether a run pays year-end encashment: a final settlement always, a regular run when HR included it."""
    if run['run_type'] == RunType.FINAL_SETTLEMENT:
        return True
    return run['run_type'] == RunType.REGULAR and (run.get('params') or {}).get(PARAM) is True


def _claimable(company_id: str, run_id: str | None):
    """Pending lines no other run holds (free, or already held by this run)."""
    qs = LeaveEncashment.objects.for_company(company_id).filter(status=Status.PENDING)
    return qs.filter(Q(pay_run__isnull=True) | Q(pay_run_id=run_id)) if run_id else qs.filter(pay_run__isnull=True)


def _line(r: dict) -> dict:
    return {'id': str(r['id']), 'leaveTypeId': str(r['leave_type_id']), 'code': r['code'], 'name': r['type_name'],
            'yearEnd': r['year_end'].isoformat(), 'balance': _days(r['balance']), 'days': _days(r['days'])}


def _values(qs):
    return qs.values('id', 'employee_id', 'leave_type_id', 'year_end', 'balance', 'days', code=F('leave_type__code'),
                     type_name=F('leave_type__name_en'))


def release_run(company_id: str, run_id: str) -> None:
    """Start of a (re)compute, or the run is cancelled: what it held goes back to the pool."""
    LeaveEncashment.objects.for_company(company_id).filter(pay_run_id=run_id, status=Status.PENDING).update(pay_run=None)


def claim(company_id: str, run: dict, employee_id: str) -> list[dict]:
    """Claim the employee's pending lines for this run (when it pays them) and return them, oldest year end first."""
    if not pays(run):
        return []
    with transaction.atomic():
        held = list(_values(_claimable(company_id, run['id']).filter(employee_id=employee_id).select_for_update(of=('self',))
                            .order_by('year_end', 'leave_type__sort_order', 'leave_type__code')))
        if held:
            LeaveEncashment.objects.for_company(company_id).filter(pk__in=[r['id'] for r in held]).update(pay_run_id=run['id'])
    return [_line(r) for r in held]


def preview(company_id: str, run: dict, employee_ids: list) -> dict:
    """What is waiting for this run's people: {'included', 'people', 'days', 'lines': [{empCode, name, ...}]}."""
    from empora.db.models import Employee
    ids = [str(i) for i in employee_ids]
    rows = list(_values(_claimable(company_id, run['id']).filter(employee_id__in=ids))
                .annotate(emp_code=F('employee__emp_code'), name_en=F('employee__name_en'))
                .order_by('employee__emp_code', 'year_end', 'leave_type__sort_order')) if ids else []
    total = sum((r['days'] for r in rows), Decimal(0))
    names = {str(i): (c, n) for i, c, n in Employee.objects.for_company(company_id).filter(pk__in={r['employee_id'] for r in rows})
             .values_list('id', 'emp_code', 'name_en')} if rows else {}
    return {'applies': run['run_type'] in (RunType.REGULAR, RunType.FINAL_SETTLEMENT), 'included': pays(run),
            'people': len({r['employee_id'] for r in rows}), 'days': _days(total),
            'lines': [{**_line(r), 'employeeId': str(r['employee_id']), 'empCode': names[str(r['employee_id'])][0],
                       'nameEn': names[str(r['employee_id'])][1]} for r in rows]}


def preflight_warning(company_id: str, run: dict, employee_ids: list) -> dict | None:
    """The pre-flight line: what is waiting and whether this run pays it."""
    p = preview(company_id, run, employee_ids)
    if not p['applies'] or not p['people']:
        return None
    people = f"{p['people']} {'person' if p['people'] == 1 else 'people'}"
    employees = [f"{ln['empCode']}: {ln['code']} {Decimal(ln['days']).normalize():f} days" for ln in p['lines']]
    if p['included']:
        return {'code': 'leave_encashment', 'count': p['people'], 'employees': employees,
                'message': f"Year-end leave encashment is paid in this run: {people}, {p['days']} days "
                           '(Leave Encashment = days × basic ÷ the encashment divisor)'}
    return {'code': 'leave_encashment_pending', 'count': p['people'], 'employees': employees,
            'message': f"Year-end leave encashment is waiting: {people}, {p['days']} days. Include it on the Inputs step "
                       'to pay it in this run'}


def assert_unchanged(company_id: str, run: dict) -> None:
    """Lock: the lines this run pays are exactly those it was calculated with, and still pending and its own."""
    paid: set[str] = set()
    emps: set[str] = set()
    for eid, snap in Payslip.objects.for_company(company_id).filter(run_id=run['id']).values_list('employee_id', 'inputs_snapshot'):
        emps.add(str(eid))
        paid |= {i['id'] for i in (snap or {}).get(SNAPSHOT) or []}
    held = {str(i) for i in LeaveEncashment.objects.for_company(company_id).filter(pay_run_id=run['id'], status=Status.PENDING)
            .values_list('id', flat=True)}
    expected = ({str(i) for i in _claimable(company_id, run['id']).filter(employee_id__in=emps).values_list('id', flat=True)}
                if pays(run) else set())
    if paid != held or paid != expected:
        raise ConflictError('the year-end leave encashment changed since the run was calculated; calculate it again before '
                            'locking')


def settle_run(company_id: str, run_id: str) -> int:
    """Lock: the lines the run's payslips paid are paid (once). Returns the number of lines."""
    n = 0
    for pid, snap in Payslip.objects.for_company(company_id).filter(run_id=run_id).values_list('id', 'inputs_snapshot'):
        ids = [as_uuid(i['id']) for i in (snap or {}).get(SNAPSHOT) or []]
        if ids:
            n += LeaveEncashment.objects.for_company(company_id).filter(pk__in=ids, pay_run_id=run_id, status=Status.PENDING).update(
                status=Status.PAID, payslip_id=pid, paid_at=Now())
    return n


# ---------------------------------------------------------------- the pay run's Inputs step

def _run_people(company_id: str, run: dict) -> list:
    from empora.payroll import runs as svc
    p = svc.pay_period(company_id, run, svc.get_period(company_id, run['period_id']))
    return [e['id'] for e in svc.active_employees(company_id, p, run) if e['assignment']]


def run_view(user: AuthUser, run_id: str) -> dict:
    """GET /payroll/runs/<id>/leave-encashment: what is waiting for the run's people and whether the run pays it."""
    from empora.payroll import runs as svc
    from empora.payroll.services import require_payroll
    from empora.core.auth import company_id_of
    from empora.core.validation import parse_uuid
    require_payroll(user)
    cid = company_id_of(user)
    run = svc.get_run(cid, parse_uuid(run_id))
    return preview(cid, run, _run_people(cid, run))


def set_included(user: AuthUser, run_id: str, body: dict) -> dict:
    """POST /payroll/runs/<id>/leave-encashment {include}: a regular run pays the waiting year-end encashment, or not.
    The run must be calculated again to pay it (a reviewed run goes back to calculated; the Inputs sign-off is
    cleared), and the lock refuses a run calculated before the change."""
    from empora.core.auth import company_id_of
    from empora.core.errors import BadRequestError
    from empora.core.validation import parse_uuid
    from empora.payroll import run_steps
    from empora.payroll import runs as svc
    from empora.payroll.services import require_payroll
    require_payroll(user)
    include = (body or {}).get('include')
    if not isinstance(include, bool):
        raise BadRequestError('include must be true or false')
    cid = company_id_of(user)
    with transaction.atomic():
        run = (PayrollRun.objects.for_company(cid).select_for_update().filter(pk=parse_uuid(run_id))
               .values('id', 'run_type', 'status', 'params').first())
        if not run:
            raise NotFoundError('payroll run not found')
        if run['run_type'] != RunType.REGULAR:
            raise ConflictError('only a regular run takes year-end leave encashment this way (a final settlement always pays it)')
        if run['status'] not in ('draft', 'preflight_failed', 'computed', 'reviewed'):
            raise ConflictError(f"run is {run['status']}; year-end leave encashment can be changed only before the run is approved")
        params = dict(run['params'] or {})
        before = params.get(PARAM) is True
        if before != include:
            params[PARAM] = include
            upd: dict = {'params': params}
            if run['status'] == 'reviewed':
                upd.update(status='computed', reviewed_at=None)
            PayrollRun.objects.for_company(cid).filter(pk=run['id']).update(**upd)
            audit('leave_encashment', 'payroll_run', actor_id=user.id, row_id=str(run['id']), before={'include': before},
                  after={'include': include})
            run_steps.clear(cid, str(run['id']), 'inputs')
    full = svc.get_run(cid, str(run['id']))
    return {**preview(cid, full, _run_people(cid, full)), 'recalculate': before != include and full['computed_at'] is not None}


# ---------------------------------------------------------------- HR: the lines and cancelling one

def list_lines(user: AuthUser, query: dict) -> dict:
    """GET /leave/encashments: the company's lines (default: pending) with who, how many days and where paid."""
    q = plain(validate(EncashmentQueryIn, query))
    qs = LeaveEncashment.objects.for_company(user.company_id)
    status = q.get('status') or 'pending'
    if status != 'all':
        qs = qs.filter(status=status)
    if q.get('leaveTypeId'):
        qs = qs.filter(leave_type_id=q['leaveTypeId'])
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    rows = (_values(qs).annotate(emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                                 status_=F('status'), run_status=F('pay_run__status'), bs_year=F('pay_run__period__bs_year'),
                                 bs_month=F('pay_run__period__bs_month'), paid_at_=F('paid_at'),
                                 cancel_reason_=F('cancel_reason'))
            .order_by('-year_end', 'employee__emp_code', 'leave_type__sort_order')[:2000])
    out = []
    total = Decimal(0)
    for r in rows:
        total += r['days'] if r['status_'] != Status.CANCELLED else 0
        out.append({**_line(r), 'employeeId': str(r['employee_id']), 'empCode': r['emp_code'], 'nameEn': r['name_en'],
                    'status': r['status_'], 'runStatus': r['run_status'],
                    'payMonth': {'bsYear': r['bs_year'], 'bsMonth': r['bs_month']} if r['bs_year'] else None,
                    'paidAt': r['paid_at_'].isoformat() if r['paid_at_'] else None, 'cancelReason': r['cancel_reason_']})
    return {'lines': out, 'days': _days(total)}


def cancel_line(user: AuthUser, line_id: str, body: dict) -> dict:
    """POST /leave/encashments/<id>/cancel {reason}: a pending line is not paid; its days return to the balance, dated
    the year end. A line in an approved or locked run is refused (reopen the run first)."""
    b = plain(validate(EncashmentCancelIn, body or {}))
    with transaction.atomic():
        ln = (LeaveEncashment.objects.for_company(user.company_id).select_for_update(of=('self',)).filter(pk=as_uuid(line_id))
              .values('id', 'employee_id', 'leave_type_id', 'year_end', 'days', 'status', 'pay_run_id', run_status=F('pay_run__status'))
              .first())
        if not ln:
            raise NotFoundError('encashment line not found')
        if ln['status'] != Status.PENDING:
            raise ConflictError(f"this line is {ln['status']}; only a pending line can be cancelled")
        if ln['pay_run_id'] and ln['run_status'] not in OPEN_RUN:
            raise ConflictError('this line is in a pay run that is approved; reopen the run before cancelling it')
        back = LeaveLedger.objects.create(employee_id=ln['employee_id'], leave_type_id=ln['leave_type_id'],
                                          effective_date=ln['year_end'], delta_days=ln['days'],
                                          reason=LeaveLedger.Reason.ENCASHMENT, ref_type='year_end', ref_id=ln['id'],
                                          note=f"Year-end encashment cancelled: {b['reason']}", posted_by_id=user.id)
        LeaveEncashment.objects.for_company(user.company_id).filter(pk=ln['id']).update(status=Status.CANCELLED, pay_run=None, cancelled_by_id=user.id,
                                                           cancelled_at=datetime.now(timezone.utc),
                                                           cancel_reason=b['reason'])
        audit('cancel', 'leave_encashment', actor_id=user.id, row_id=str(ln['id']),
              before={'status': ln['status'], 'payRunId': str(ln['pay_run_id']) if ln['pay_run_id'] else None},
              after={'status': Status.CANCELLED, 'reason': b['reason'], 'daysBack': _days(ln['days']), 'ledgerId': str(back.pk)})
    return {'ok': True}
