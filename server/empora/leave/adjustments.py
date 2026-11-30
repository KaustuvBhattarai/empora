"""
Leave balance entered by HR (docs/rigo-parity/01-core-hr-people.md CH-23), as Rigo's Profile › Leave › Add Leave
Balance: the guards every manual entry passes, and four-eyes.

- A date inside a leave year already closed and carried forward (year_end.py) is refused: what was carried stays as it
  was carried. Date the entry in the open year instead.
- A date inside pay already locked is refused, as leave decisions on locked days are.
- With people.policy.makerChecker on, the entry waits for another HR user (request type leave_adjustment, HR's alone);
  approval posts the ledger row, checked again. Every step is audited.
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Max
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.errors import ConflictError, ForbiddenError
from empora.db.models import Employee, LeaveAdjustmentRequest, LeaveLedger, LeaveType

OBJECT_TYPE = 'leave_adjustment'
Status = LeaveAdjustmentRequest.Status


def closed_through(company_id: str, employee_id: str, leave_type_id: str) -> date | None:
    """The end of the last leave year closed for the person and type (its balance carried forward or lapsed)."""
    return (LeaveLedger.objects.for_company(company_id).filter(employee_id=employee_id, leave_type_id=leave_type_id,
                                                               ref_type='year_end', delta_days__lt=0)
            .aggregate(d=Max('effective_date'))['d'])


def check_open(company_id: str, employee_id: str, leave_type_id: str, effective: date) -> None:
    from empora.payroll.salary_history import locked_pay_through

    from .service import has_locked_day
    closed = closed_through(company_id, employee_id, leave_type_id)
    if closed and effective <= closed:
        raise ConflictError(f'the leave year to {closed.isoformat()} is closed and its balance carried forward; '
                            f'date the entry after {closed.isoformat()}')
    through = locked_pay_through(company_id, employee_id)
    if (through and effective <= through) or has_locked_day(employee_id, effective.isoformat(), effective.isoformat()):
        raise ConflictError('this date is in pay already locked, so leave on it can no longer change; date the entry in an open month')


def needs_approval(company_id: str) -> bool:
    from empora.people.service import people_policy
    return bool(people_policy(company_id)['makerChecker'])


def submit(user: AuthUser, b: dict, effective: date) -> dict:
    """Four-eyes on: the entry waits for another HR user."""
    from empora.people.change_requests import second_approvers
    from empora.workflow.service import start_workflow
    cid = str(user.company_id)
    if not second_approvers(cid, str(user.id), b['employeeId']):
        raise ConflictError('another HR user must approve leave balance entries, and there is none who can: add one, or switch '
                            'off four-eyes in Settings')
    name = Employee.objects.for_company(cid).filter(pk=b['employeeId']).values_list('name_en', flat=True).first()
    t = LeaveType.objects.for_company(cid).filter(pk=b['leaveTypeId']).values_list('name_en', flat=True).first()
    with transaction.atomic():
        r = LeaveAdjustmentRequest.objects.create(company_id=cid, employee_id=b['employeeId'], leave_type_id=b['leaveTypeId'],
                                                  delta_days=b['deltaDays'], kind=b['kind'], effective_date=effective, note=b['reason'],
                                                  created_by_id=user.id)
        inst = start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=str(r.pk), employee_id=b['employeeId'],
                              title='Leave balance to approve', body=f"{name}: {b['deltaDays']} days of {t}")
        LeaveAdjustmentRequest.objects.for_company(cid).filter(pk=r.pk).update(workflow_instance_id=inst['id'])
        audit('submit', 'leave_adjustment_request', actor_id=user.id, row_id=str(r.pk),
              after={**b, 'effectiveDate': effective.isoformat()})
    return {'pending': True, 'requestId': str(r.pk)}


def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision (inside its transaction): approval checks the entry again and posts it."""
    from .services import post_adjustment
    r = LeaveAdjustmentRequest.objects.select_for_update().filter(pk=object_id).first()
    if r is None or r.status != Status.PENDING:
        raise ConflictError('this leave balance entry was already decided')
    actor = str(ctx.actor_id)
    cid = str(r.company_id)
    qs = LeaveAdjustmentRequest.objects.for_company(cid).filter(pk=r.pk)
    if state == 'approved':
        if actor == str(r.created_by_id):
            raise ForbiddenError('a different HR user must approve this: you entered it')
        check_open(cid, str(r.employee_id), str(r.leave_type_id), r.effective_date)
        b = {'employeeId': str(r.employee_id), 'leaveTypeId': str(r.leave_type_id), 'deltaDays': float(r.delta_days), 'kind': r.kind,
             'reason': r.note}
        done = post_adjustment(b, r.effective_date, str(r.created_by_id), company_id=cid, approved_by=actor)
        qs.update(status=Status.APPROVED, ledger_id=done['id'], decided_by_id=actor, decided_at=Now())
        audit('approve', 'leave_adjustment_request', actor_id=actor, row_id=str(r.pk), after={'ledgerId': done['id']})
    else:
        qs.update(status=Status.REJECTED, decided_by_id=actor, decided_at=Now(), decision_reason=ctx.reason or None)
        audit('reject', 'leave_adjustment_request', actor_id=actor, row_id=str(r.pk), after={'reason': ctx.reason})


def summarise(inst: dict) -> dict:
    cid = str(inst['company_id'])
    r = (LeaveAdjustmentRequest.objects.for_company(cid).filter(pk=inst['object_id'])
         .values('delta_days', 'kind', 'effective_date', 'note', 'leave_type__name_en').first())
    if not r:
        return {}
    return {'days': str(r['delta_days'].normalize()), 'kind': r['kind'], 'effectiveDate': r['effective_date'].isoformat(),
            'note': r['note'], 'leaveType': r['leave_type__name_en']}


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    return {'main': f"{s.get('days')} days of {s.get('leaveType')}", 'extra': [f"From {s.get('effectiveDate')}", s.get('note') or '']}


def makers(inst: dict) -> set:
    r = (LeaveAdjustmentRequest.objects.for_company(str(inst['company_id'])).filter(pk=inst['object_id'])
         .values_list('created_by_id', flat=True).first())
    return {str(r)} if r else set()


def register() -> None:
    """HR's alone while it waits (the person and their manager do not see it); who entered it never decides it."""
    from empora.workflow.services import (register_card, register_handler, register_makers, register_restricted,
                                          register_summariser)
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_restricted(OBJECT_TYPE, lambda inst: True)
    register_makers(OBJECT_TYPE, makers)
    register_card(OBJECT_TYPE, _card)
