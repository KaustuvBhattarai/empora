"""
Flexi settlement (AT-22), as RigoHR's Flexi settlement has it: the hours of the people on a flexi shift over a BS month
against the shift's target, settled once.

A flexi shift has target minutes a day (shift.target_min, dated with the office time versions; none = the shift's
length less its break). Each day measured with a flexi shift counts its target, except a weekly off, a holiday, leave,
a trip and an absent day (an absence already costs a day's pay); a half-day leave counts half. A work-from-home day
without a clock-in counts as its target worked. The balance is worked less target plus what the last settlement
carried. Posting settles it the way HR chooses for the month: a shortfall carried to the next month or deducted as
half days of leave (whole half days; the rest is carried), a surplus carried or raised as approved overtime on the
last day of the month that has no overtime yet. Each person and month is posted once (a partial unique index); a
reversal, with a reason, gives the leave back and withdraws the overtime while payroll has not paid it.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, validate
from empora.db.models import (
    AttendanceDay, Employee, FlexiSettlement, LeaveLedger, LeaveType, OtSlip, Shift, ShiftVersion,
)

from .repo import latest_days

S = AttendanceDay.Status
# Days that carry no target: nothing was due, or the day is settled elsewhere (leave, a trip, loss of pay).
NO_TARGET = (S.WEEKLY_OFF, S.HOLIDAY, S.ON_LEAVE, S.OFF_SHIFT, S.UNSCHEDULED, S.TRAVEL, S.ABSENT)


class PeriodIn(serializers.Serializer):
    bsYear = serializers.IntegerField(min_value=2070, max_value=2100)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)


class PostIn(PeriodIn):
    shortfall = serializers.ChoiceField(('carry', 'leave'))
    surplus = serializers.ChoiceField(('carry', 'ot'))
    leaveTypeId = serializers.UUIDField(required=False, allow_null=True)
    employeeIds = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=2000)


class ReverseIn(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=500)


def _require_admin(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires the attendance area')
    return company_id_of(user)


def _minute(t) -> int:
    return t.hour * 60 + t.minute


def _length(start, end, break_min) -> int:
    span = _minute(end) - _minute(start)
    return max(0, (span if span > 0 else span + 1440) - (break_min or 0))


class Targets:
    """Each flexi shift's target minutes a day, by date (the office time version valid on it)."""

    def __init__(self, company_id: str, shift_ids):
        cols = ('start_time', 'end_time', 'break_minutes', 'target_min')
        self.rows = {str(r['id']): r for r in Shift.objects.for_company(company_id).filter(pk__in=list(shift_ids)).values('id', *cols)}
        self.versions: dict[str, list] = {}
        for v in ShiftVersion.objects.for_company(company_id).filter(shift_id__in=list(shift_ids)).values('shift_id', 'valid', *cols):
            self.versions.setdefault(str(v['shift_id']), []).append(v)

    def on(self, shift_id, d: date) -> int:
        sid = str(shift_id)
        h = next((v for v in self.versions.get(sid, ())
                  if (v['valid'].lower is None or v['valid'].lower <= d) and (v['valid'].upper is None or d < v['valid'].upper)),
                 self.rows.get(sid))
        if not h:
            return 0
        return h['target_min'] if h['target_min'] else _length(h['start_time'], h['end_time'], h['break_minutes'])


def _period(bs_year: int, bs_month: int) -> tuple[date, date]:
    b = bs_month_bounds(bs_year, bs_month)
    return date.fromisoformat(b['startAd']), date.fromisoformat(b['endAd'])


def _carried_in(company_id: str, employee_id, bs_year: int, bs_month: int) -> int:
    """What the person's latest posted settlement before the month carried forward."""
    prior = (FlexiSettlement.objects.for_company(company_id)
             .filter(employee_id=employee_id, status=FlexiSettlement.Status.POSTED)
             .filter(Q(bs_year__lt=bs_year) | Q(bs_year=bs_year, bs_month__lt=bs_month)))
    r = prior.order_by('-bs_year', '-bs_month').values('carried_out_min').first()
    return r['carried_out_min'] if r else 0


def compute(company_id: str, bs_year: int, bs_month: int, employee_ids=None) -> list[dict]:
    """Every person with a day measured with a flexi shift in the month: target, worked, carried in and balance."""
    lo, hi = _period(bs_year, bs_month)
    days = (latest_days().for_company(company_id).filter(local_date__range=(lo, hi), shift__kind=Shift.Kind.FLEXI))
    if employee_ids is not None:
        days = days.filter(employee_id__in=[str(e) for e in employee_ids])
    days = list(days.values('employee_id', 'local_date', 'status', 'worked_min', 'shift_id'))
    targets = Targets(company_id, {d['shift_id'] for d in days})
    people: dict[str, dict] = {}
    for d in days:
        p = people.setdefault(str(d['employee_id']), {'target': 0, 'worked': 0, 'days': 0})
        if d['status'] in NO_TARGET:
            continue
        t = targets.on(d['shift_id'], d['local_date'])
        if d['status'] == S.HALF_DAY_LEAVE:
            t //= 2
        worked = d['worked_min'] or 0
        if d['status'] == S.WFH and not worked:
            worked = t
        p['target'] += t
        p['worked'] += worked
        p['days'] += 1
    if not people:
        return []
    names = {str(e['id']): e for e in Employee.objects.for_company(company_id).filter(pk__in=list(people))
             .values('id', 'emp_code', 'name_en', 'ot_eligible')}
    posted = {str(s['employee_id']): s for s in FlexiSettlement.objects.for_company(company_id)
              .filter(bs_year=bs_year, bs_month=bs_month, status=FlexiSettlement.Status.POSTED)
              .values('id', 'employee_id', 'action', 'leave_days', 'ot_min', 'carried_out_min')}
    out = []
    for eid, p in people.items():
        carried = _carried_in(company_id, eid, bs_year, bs_month)
        e = names.get(eid, {})
        s = posted.get(eid)
        out.append({'employee_id': eid, 'emp_code': e.get('emp_code'), 'name_en': e.get('name_en'),
                    'ot_eligible': bool(e.get('ot_eligible')), 'days': p['days'], 'target_min': p['target'],
                    'worked_min': p['worked'], 'carried_in_min': carried, 'balance_min': p['worked'] - p['target'] + carried,
                    'daily_target_min': round(p['target'] / p['days']) if p['days'] else 0,
                    'settlement': {**s, 'id': str(s['id']), 'employee_id': eid} if s else None})
    return sorted(out, key=lambda r: (r['emp_code'] or '', r['employee_id']))


def calculate(user: AuthUser, query: dict) -> dict:
    cid = _require_admin(user)
    q = validate(PeriodIn, query)
    lo, hi = _period(q['bsYear'], q['bsMonth'])
    return {'from': lo.isoformat(), 'to': hi.isoformat(), 'rows': compute(cid, q['bsYear'], q['bsMonth'])}


def plan(row: dict, shortfall: str, surplus: str) -> dict:
    """What posting does with one person's balance: the action, leave days, overtime minutes and what is carried."""
    bal = row['balance_min']
    if bal < 0 and shortfall == 'leave':
        half = max(1, row['daily_target_min'] // 2)
        halves = (-bal) // half
        if halves:
            return {'action': 'leave', 'leave_days': Decimal(halves) / 2, 'ot_min': 0, 'carried_out_min': bal + halves * half}
    if bal > 0 and surplus == 'ot' and row['ot_eligible']:
        return {'action': 'ot', 'leave_days': Decimal(0), 'ot_min': bal, 'carried_out_min': 0}
    if bal == 0:
        return {'action': 'none', 'leave_days': Decimal(0), 'ot_min': 0, 'carried_out_min': 0}
    return {'action': 'carry', 'leave_days': Decimal(0), 'ot_min': 0, 'carried_out_min': bal}


def _free_day(company_id: str, employee_id, lo: date, hi: date) -> date | None:
    """The last day of the month without an overtime slip (one slip per person and day)."""
    taken = set(OtSlip.objects.for_company(company_id).filter(employee_id=employee_id, local_date__range=(lo, hi)).values_list('local_date', flat=True))
    d = hi
    while d >= lo:
        if d not in taken:
            return d
        d -= timedelta(days=1)
    return None


def _multiplier(company_id: str):
    from empora.attendance.repo import attendance_policy
    from empora.attendance.service import policy_from_settings
    return policy_from_settings(attendance_policy(company_id)).ot.multiplier_working


def post(user: AuthUser, body: dict) -> dict:
    """Settle the month for everyone listed (default: every flexi person not yet settled), in one transaction."""
    cid = _require_admin(user)
    b = validate(PostIn, body)
    if b['shortfall'] == 'leave':
        if not b.get('leaveTypeId'):
            raise BadRequestError('choose the leave type a shortfall is deducted from')
        if not LeaveType.objects.for_company(cid).filter(pk=b['leaveTypeId']).exists():
            raise NotFoundError('leave type not found')
    y, m = b['bsYear'], b['bsMonth']
    lo, hi = _period(y, m)
    rows = compute(cid, y, m, b.get('employeeIds'))
    if b.get('employeeIds') is not None and len(rows) != len(set(map(str, b['employeeIds']))):
        raise NotFoundError('someone listed has no flexi days in this month')
    todo = [r for r in rows if not r['settlement']]
    if b.get('employeeIds') and len(todo) != len(rows):
        raise ConflictError('already settled for this month; reverse that settlement first')
    multiplier = _multiplier(cid)
    label = f'{y}-{m:02d}'
    posted = []
    try:
        with transaction.atomic():
            for r in todo:
                p = plan(r, b['shortfall'], b['surplus'])
                s = FlexiSettlement.objects.create(
                    company_id=cid, employee_id=r['employee_id'], bs_year=y, bs_month=m, period_start=lo, period_end=hi,
                    target_min=r['target_min'], worked_min=r['worked_min'], carried_in_min=r['carried_in_min'],
                    balance_min=r['balance_min'], action=p['action'], leave_days=p['leave_days'], ot_min=p['ot_min'],
                    carried_out_min=p['carried_out_min'], posted_by_id=user.id,
                    leave_type_id=b['leaveTypeId'] if p['action'] == 'leave' else None)
                changes = {}
                if p['action'] == 'leave':
                    led = LeaveLedger.objects.create(
                        employee_id=r['employee_id'], leave_type_id=b['leaveTypeId'], effective_date=hi,
                        delta_days=-p['leave_days'], reason=LeaveLedger.Reason.ADJUSTMENT, ref_type='flexi_settlement',
                        ref_id=s.pk, note=f'Flexi settlement {label}: {-r["balance_min"]} minutes short', posted_by_id=user.id)
                    changes['leave_ledger_id'] = led.pk
                if p['action'] == 'ot':
                    day = _free_day(cid, r['employee_id'], lo, hi)
                    if day is None:
                        raise ConflictError(f"{r['name_en']} has overtime on every day of the month; settle them with carry")
                    slip = OtSlip.objects.create(
                        employee_id=r['employee_id'], local_date=day, detected_min=p['ot_min'], approved_min=p['ot_min'],
                        multiplier=multiplier, day_type=OtSlip.DayType.WORKING, status=OtSlip.Status.APPROVED,
                        reviewed_by_id=user.id, reviewed_at=Now())
                    changes['ot_slip_id'] = slip.pk
                if changes:
                    FlexiSettlement.objects.for_company(cid).filter(pk=s.pk).update(**changes)
                audit('create', 'flexi_settlement', actor_id=user.id, row_id=str(s.pk),
                      after={'employeeId': r['employee_id'], 'bsYear': y, 'bsMonth': m, 'balanceMin': r['balance_min'],
                             'action': p['action'], 'leaveDays': str(p['leave_days']), 'otMin': p['ot_min'],
                             'carriedOutMin': p['carried_out_min']})
                posted.append(str(s.pk))
    except IntegrityError as e:
        raise ConflictError('already settled for this month; reverse that settlement first') from e
    return {'posted': len(posted), 'ids': posted}


def reverse(user: AuthUser, settlement_id: str, body: dict) -> dict:
    """Undo a posted settlement, with the reason: the leave is given back and the overtime withdrawn (refused once a
    payslip has paid it)."""
    cid = _require_admin(user)
    b = validate(ReverseIn, body)
    pk = parse_uuid(settlement_id)
    with transaction.atomic():
        s = (FlexiSettlement.objects.for_company(cid).select_for_update().filter(pk=pk)
             .values('id', 'employee_id', 'status', 'leave_type_id', 'leave_days', 'leave_ledger_id', 'ot_slip_id',
                     'period_end', 'bs_year', 'bs_month').first())
        if not s:
            raise NotFoundError('settlement not found')
        if s['status'] != FlexiSettlement.Status.POSTED:
            raise ConflictError('this settlement is already reversed')
        later = FlexiSettlement.objects.for_company(cid).filter(employee_id=s['employee_id'], status=FlexiSettlement.Status.POSTED)
        if (later.filter(bs_year__gt=s['bs_year']).exists()
                or later.filter(bs_year=s['bs_year'], bs_month__gt=s['bs_month']).exists()):
            raise ConflictError('a later month is settled on top of this one; reverse that first')
        if s['ot_slip_id']:
            slip = OtSlip.objects.for_company(cid).select_for_update().filter(pk=s['ot_slip_id']).values('status', 'posted_payslip_id').first()
            if slip and (slip['posted_payslip_id'] or slip['status'] not in (OtSlip.Status.APPROVED, OtSlip.Status.DETECTED)):
                raise ConflictError('payroll has already paid this overtime, so the settlement cannot be reversed')
        if s['leave_ledger_id']:
            LeaveLedger.objects.create(
                employee_id=s['employee_id'], leave_type_id=s['leave_type_id'], effective_date=s['period_end'],
                delta_days=s['leave_days'], reason=LeaveLedger.Reason.ADJUSTMENT, ref_type='flexi_settlement', ref_id=s['id'],
                note=f"Flexi settlement reversed: {b['reason'].strip()}", posted_by_id=user.id)
        if s['ot_slip_id']:
            OtSlip.objects.for_company(cid).filter(pk=s['ot_slip_id']).update(status=OtSlip.Status.REJECTED, approved_min=0,
                                                              reviewed_by_id=user.id, reviewed_at=Now())
        FlexiSettlement.objects.for_company(cid).filter(pk=pk).update(status=FlexiSettlement.Status.REVERSED, reversed_by_id=user.id,
                                                     reversed_at=Now(), reverse_reason=b['reason'].strip())
        audit('reverse', 'flexi_settlement', actor_id=user.id, row_id=str(pk), after={'reason': b['reason'].strip()})
    return {'ok': True}


def history(user: AuthUser, query: dict) -> dict:
    """Posted and reversed settlements of a month, with who reversed them and why."""
    cid = _require_admin(user)
    q = validate(PeriodIn, query)
    rows = list(FlexiSettlement.objects.for_company(cid).filter(bs_year=q['bsYear'], bs_month=q['bsMonth'])
                .order_by('employee__emp_code', 'posted_at')
                .values('id', 'employee_id', 'status', 'action', 'balance_min', 'leave_days', 'ot_min', 'carried_out_min',
                        'posted_at', 'reversed_at', 'reverse_reason', emp_code=F('employee__emp_code'),
                        name_en=F('employee__name_en')))
    for r in rows:
        r['id'], r['employee_id'] = str(r['id']), str(r['employee_id'])
    return {'settlements': rows}
