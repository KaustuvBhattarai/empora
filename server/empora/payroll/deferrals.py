"""
Defer pay (docs/rigo-parity/07-payroll-processing.md PP-23), as Rigo's Defer Payment: an employee's pay for a BS month
is held before that month's run exists. Calculating the month's regular run turns the deferral into a normal hold of
the run (its net is held); after the run locks, HR releases it as any held pay, and the next run pays it as released
pay, not taxed again. Cancelling the deferral before the month locks pays the month normally.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Subquery
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.errors import ConflictError, NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import Employee, PayrollHold, PayrollRun, Payslip

from .serializers import bs_month, text

Status = PayrollHold.Status
RunStatus = PayrollRun.Status


class DeferIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = bs_month()
    note = text(trim=True, min=3, max=500)


def _require(user: AuthUser) -> None:
    from .compliance import _require_hr
    _require_hr(user)


def _month_run(cid: str, y: int, m: int) -> dict | None:
    return (PayrollRun.objects.for_company(cid).filter(run_type=PayrollRun.RunType.REGULAR, period__bs_year=y, period__bs_month=m)
            .exclude(status=RunStatus.CANCELLED).values('id', 'status', 'locked_at').first())


def defer_pay(user: AuthUser, body: dict) -> dict:
    """POST /payroll/holds {employeeId, bsYear, bsMonth, note}: hold the month's pay. With the month's run already
    calculated (not locked), the hold goes on the run at once; before the run exists it waits as a deferral."""
    _require(user)
    b = plain(validate(DeferIn, body))
    cid = company_id_of(user)
    emp = Employee.objects.for_company(cid).filter(pk=b['employeeId']).values('id', 'name_en', 'status').first()
    if not emp:
        raise NotFoundError('employee not found')
    eid = str(emp['id'])
    assert_not_self(user, eid, 'someone else must hold or release your own pay')
    y, m = b['bsYear'], b['bsMonth']
    label = bs_month_name(y, m)
    run = _month_run(cid, y, m)
    if run and run['locked_at']:
        raise ConflictError(f'{label} is locked and paid; pay can only be deferred before its run locks')
    net = None
    if run:
        if run['status'] not in (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED,
                                 RunStatus.APPROVED):
            raise ConflictError(f"{label}'s run is {run['status']}; pay can no longer be deferred")
        net = Payslip.objects.for_company(cid).filter(run_id=run['id'], employee_id=eid).values_list('net', flat=True).first()
    try:
        with transaction.atomic():
            if PayrollHold.objects.for_company(cid).filter(employee_id=eid, status=Status.HELD).filter(
                    defer_bs_year=y, defer_bs_month=m).exists() or (run and PayrollHold.objects.for_company(cid).filter(
                    employee_id=eid, run_id=run['id']).exclude(status=Status.CANCELLED).exists()):
                raise ConflictError(f"{emp['name_en']}'s pay for {label} is already held")
            h = PayrollHold.objects.create(company_id=cid, employee_id=eid, run_id=run['id'] if run and net is not None else None,
                                           defer_bs_year=y, defer_bs_month=m, amount=net or 0, reason=b['note'], held_by_id=user.id)
    except IntegrityError:
        raise ConflictError(f"{emp['name_en']}'s pay for {label} is already held") from None
    audit('defer', 'payroll_hold', actor_id=user.id, row_id=str(h.pk),
          after={'employeeId': eid, 'bsYear': y, 'bsMonth': m, 'note': b['note'], 'inRun': bool(h.run_id)})
    return {'id': str(h.pk), 'deferred': h.run_id is None, 'month': label}


def take_into_run(company_id: str, run: dict, pp: dict) -> None:
    """Calculating a regular run: the month's deferrals become holds of the run, holding each payslip's net."""
    if run['run_type'] != PayrollRun.RunType.REGULAR:
        return
    slip = Payslip.objects.for_company(company_id).filter(run_id=run['id'], employee_id=OuterRef('employee_id'))
    waiting = PayrollHold.objects.for_company(company_id).filter(run__isnull=True, status=Status.HELD,
                                                                defer_bs_year=pp['bs_year'], defer_bs_month=pp['bs_month'])
    ids = list(waiting.filter(Exists(slip)).values_list('id', flat=True))
    if ids:
        PayrollHold.objects.for_company(company_id).filter(pk__in=ids).update(
            run_id=run['id'], amount=Subquery(slip.values('net')[:1]), held_at=Now())
        for hid in ids:
            audit('hold', 'payroll_hold', actor_id=None, row_id=str(hid), after={'runId': str(run['id']), 'deferred': True})


def back_to_deferral(company_id: str, run_id: str) -> int:
    """A cancelled run: its deferrals wait again for the month's next run (other holds are cancelled with it)."""
    return (PayrollHold.objects.for_company(company_id).filter(run_id=run_id, status=Status.HELD,
                                                                    defer_bs_year__isnull=False)
            .update(run=None, amount=0))

