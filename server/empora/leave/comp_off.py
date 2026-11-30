"""
Compensatory leave claims (LV-11, RigoHR's "Add Balance" on Assign Leave): an employee (or HR for them) claims leave
earned by working a day, and approval credits it. A claim is a leave request of kind 'add' for the leave type coded
SUBSTITUTE (RigoHR's CL, "Substitute/compensatory"): its dates are the days worked, each day earning the type's full
credit (RigoHR: 1) or, as a half day, the half credit (0.5). The type holds the limits: the most credited in a BS month,
the most in one claim, and whether a day without attendance may be claimed.

A claim is never leave on a day: `LeaveRequest.objects` leaves claims out, so attendance, payroll, the calendar and
the balance checks never see one. The list HR reads, the approval and these functions use `LeaveRequest.all_kinds`.
Approval posts a comp_off credit dated the first day worked; the credit carries forward (RigoHR: unused CL carries
forward) unless the type has an expiry in days.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Sum
from django.db.models.functions import Now

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.attendance.repo import latest_days
from empora.core.bsdate import bs_range
from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import AttendanceDay, LeaveLedger, LeaveRequest
from empora.notifications.service import notify, user_id_for_employee

from .service import HELD, Reason, Status, date_range, dec, fixed, iso, js, ledger_balance, num

COMP_CODE = 'SUBSTITUTE'
WORKED = (AttendanceDay.Status.PRESENT, AttendanceDay.Status.WFH, AttendanceDay.Status.HALF_DAY,
          AttendanceDay.Status.HALF_DAY_LEAVE, AttendanceDay.Status.TRAVEL, AttendanceDay.Status.INCOMPLETE)


def is_comp_type(t: dict) -> bool:
    """Whether leave of this type can be claimed for days worked."""
    return t['code'] == COMP_CODE


def credit_for(t: dict, from_: str, to: str, half_day: str | None) -> float:
    """What the days worked earn: the full credit a day, or the half credit for a half day."""
    if half_day:
        return num(t['comp_half_credit'])
    return num(t['comp_full_credit']) * len(date_range(from_, to))


def _month_of(d: str) -> tuple[str, str]:
    b = ad_to_bs(d)
    m = bs_month_bounds(b.year, b.month)
    return m['startAd'], m['endAd']


def check_claim(emp: dict, t: dict, from_: str, to: str, half_day: str | None, *, exclude_id: str | None = None) -> float:
    """The days a claim for [from_, to] would credit, or the 400/409 that refuses it."""
    if not is_comp_type(t):
        raise BadRequestError(f"{t['name_en']} cannot be claimed for days worked; choose the compensatory leave type")
    if half_day and from_ != to:
        raise BadRequestError('a half day is claimed for a single day')
    if emp['join_date'] and from_ < emp['join_date']:
        raise BadRequestError(f"the day worked cannot be before the joining date {emp['join_date']}")
    credit = credit_for(t, from_, to, half_day)
    if credit <= 0:
        raise BadRequestError('this leave type gives no credit for a day worked')
    most = num(t['comp_max_per_request'])
    if most and credit > most:
        raise BadRequestError(f"at most {js(most)} day(s) of {t['name_en']} can be claimed in one request; this one credits {js(credit)}")
    # The same day cannot be claimed twice.
    clash = LeaveRequest.all_kinds.filter(employee_id=emp['id'], kind=LeaveRequest.Kind.ADD, status__in=HELD,
                                          from_date__lte=to, to_date__gte=from_)
    if exclude_id:
        clash = clash.exclude(pk=exclude_id)
    if clash.exists():
        raise ConflictError('a claim for part of these days is already in or approved')
    cap = num(t['comp_monthly_cap'])
    if cap:
        lo, hi = _month_of(from_)
        used = LeaveRequest.all_kinds.filter(employee_id=emp['id'], leave_type_id=t['id'], kind=LeaveRequest.Kind.ADD,
                                             status__in=HELD, from_date__gte=lo, from_date__lte=hi)
        if exclude_id:
            used = used.exclude(pk=exclude_id)
        so_far = num(used.aggregate(s=Sum('days_requested'))['s'])
        if so_far + credit > cap:
            raise BadRequestError(f"{t['name_en']} can be added up to {js(cap)} day(s) a month; {js(so_far)} are already claimed "
                                  f'for that month and this adds {js(credit)}')
    if not t['comp_without_attendance']:
        days = date_range(from_, to)
        worked = {iso(d) for d in latest_days().filter(employee_id=emp['id'], local_date__range=(from_, to))
                  .filter(status__in=WORKED).values_list('local_date', flat=True)}
        missing = [d for d in days if d not in worked]
        if missing:
            raise BadRequestError(f"there is no attendance on {bs_range(missing[0], missing[-1])}; compensatory leave is added "
                                  'only for days worked')
    return credit


def apply_decision(lr: LeaveRequest, state: str, actor_id: str, reason: str | None) -> None:
    """Approval credits the days; rejection only closes the claim. Called by the leave approval handler."""
    LeaveRequest.all_kinds.filter(pk=lr.pk).update(status=state, decided_at=Now())
    if state == Status.APPROVED:
        t = lr.leave_type
        expires = lr.from_date + timedelta(days=t.expiry_days) if t.expiry_days else None
        LeaveLedger.objects.create(employee_id=lr.employee_id, leave_type_id=lr.leave_type_id, effective_date=lr.from_date,
                                   delta_days=dec(num(lr.days_requested)), reason=Reason.COMP_OFF, ref_type='leave_claim',
                                   ref_id=lr.pk, expires_on=expires, note=lr.reason, posted_by_id=actor_id)
    emp_id = str(lr.employee_id)
    notify(company_id=str(lr.leave_type.company_id), user_id=user_id_for_employee(emp_id), employee_id=emp_id,
           template=f'leave.{state}', title='Leave added' if state == Status.APPROVED else 'Leave claim rejected',
           body=f"{lr.leave_type.name_en} for {bs_range(iso(lr.from_date), iso(lr.to_date))} was "
                f"{'approved and added to your balance' if state == Status.APPROVED else 'rejected'}"
                f"{f': {reason}' if reason else ''}.",
           payload={'requestId': str(lr.pk)}, channels=('push',))


def cancel_credit(lr: LeaveRequest, user_id: str, note: str | None) -> list[LeaveLedger]:
    """The ledger rows that take an approved claim's days back; refused when they have been used."""
    credited = num(LeaveLedger.objects.for_company(lr.leave_type.company_id)
                   .filter(ref_type='leave_claim', ref_id=lr.pk, reason=Reason.COMP_OFF)
                   .aggregate(s=Sum('delta_days'))['s'])
    left = ledger_balance(str(lr.employee_id), str(lr.leave_type_id))
    if credited and left < credited:
        raise ConflictError(f'{fixed(credited, 1)} day(s) were added by this claim but only {fixed(max(0.0, left), 1)} are left, '
                            'so it cannot be cancelled; the rest was already taken')
    if not credited:
        return []
    return [LeaveLedger(employee_id=lr.employee_id, leave_type_id=lr.leave_type_id, effective_date=lr.from_date,
                        delta_days=dec(-credited), reason=Reason.CANCELLATION, ref_type='leave_claim', ref_id=lr.pk,
                        posted_by_id=user_id, note=note)]
