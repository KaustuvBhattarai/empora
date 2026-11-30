"""
A day of attendance as one code and its share of the period totals (RigoHR's Attendance Summary and Salary Attendance,
AT-9 and AT-4). The codes are RigoHR's: P present, ABS absent, WH weekly off, NH holiday, a leave type's code (AL, SL),
a half day as "X/2", UPL unpaid leave, TRV travel; "WH P" and "NH P" are an off day worked.

The shares follow payroll's loss of pay (payroll/runs.py LOSS_OF_PAY, shifts/holiday_adjustments._lop): ABS + UPL of a
day is its loss of pay, so the totals of a period agree with what a run deducts.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db.backends.postgresql.psycopg_any import DateRange

from empora.db.models import AttendanceDay, LeaveRequest, Shift as ShiftRow, ShiftVersion

S = AttendanceDay.Status
ONE, HALF, ZERO = Decimal('1'), Decimal('0.5'), Decimal('0')
TOTALS = ('present', 'leave', 'absent', 'upl', 'travel')
OFF_DAYS = (S.WEEKLY_OFF, S.HOLIDAY)


def _kinds(flags) -> set:
    return {f.get('kind') for f in flags or () if isinstance(f, dict)}


def day_code(v: dict | None, leave_code: str | None = None) -> tuple[str, dict]:
    """The code of a stored day (status, flags, first_in) and its shares: present, leave, absent, upl, travel. A day
    not calculated yet has no code. `leave_code` is the code of the approved leave type covering the day."""
    shares = dict.fromkeys(TOTALS, ZERO)
    s = (v or {}).get('status')
    if not s:
        return '', shares
    kinds = _kinds(v.get('flags'))
    unpaid = 'UnpaidLeave' in kinds
    lc = 'UPL' if unpaid else (leave_code or 'L')
    paid_or_not = 'upl' if unpaid else 'leave'
    worked = bool(v.get('first_in'))
    if s == S.TRAVEL or 'Travel' in kinds:
        shares['travel'] = ONE
        return 'TRV', shares
    if s in (S.PRESENT, S.WFH, S.INCOMPLETE):
        shares['present'] = ONE
        return 'P', shares
    if s == S.HALF_DAY:
        shares['present'] = shares['absent'] = HALF
        return 'P/2', shares
    if s == S.ON_LEAVE:
        shares[paid_or_not] = ONE
        return lc, shares
    if s == S.HALF_DAY_LEAVE:
        shares[paid_or_not] = shares['present'] = HALF
        return f'{lc}/2', shares
    if s == S.ABSENT:
        if 'HalfDayLeave' in kinds:
            shares[paid_or_not] = shares['absent'] = HALF
            return f'{lc}/2 ABS/2', shares
        shares['absent'] = ONE
        return 'ABS', shares
    if s in OFF_DAYS:
        if 'UnpaidDayOff' in kinds:
            shares['upl'] = ONE
            return 'UPL', shares
        base = 'WH' if s == S.WEEKLY_OFF else 'NH'
        return f'{base} P' if worked else base, shares
    if s == S.OFF_SHIFT:
        return 'OFF', shares
    return '', shares                  # Unscheduled: the company's payroll policy decides


def number(d: Decimal) -> str:
    """A share total as RigoHR prints it: 20, 20.5."""
    d = Decimal(d)
    return str(d.quantize(ONE)) if d == d.to_integral_value() else str(d.normalize())


def days_of(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def leave_codes(company_id, ids, start: date, end: date) -> dict:
    """{(employee id, date): leave type code} of approved whole-day and half-day leave (hourly leave leaves the day's
    code alone)."""
    out = {}
    for lv in (LeaveRequest.objects.for_company(company_id)
               .filter(employee_id__in=ids, status=LeaveRequest.Status.APPROVED, from_time__isnull=True, from_date__lte=end,
                       to_date__gte=start)
               .order_by('from_date').values('employee_id', 'from_date', 'to_date', 'leave_type__code')):
        for d in days_of(max(lv['from_date'], start), min(lv['to_date'], end)):
            out.setdefault((str(lv['employee_id']), d), lv['leave_type__code'])
    return out


def _span_min(start, end) -> int:
    a, b = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    return b - a if b > a else b + 24 * 60 - a


def scheduled_minutes(company_id, shift_ids, start: date, end: date):
    """A function (shift id, date) -> the minutes of work the shift expects that day (its span less its break), using
    the office time version valid on the day (AT-12); None for an unknown shift."""
    ids = {str(i) for i in shift_ids if i}
    versions: dict[str, list] = {}
    for v in (ShiftVersion.objects.for_company(company_id).filter(shift_id__in=ids, valid__overlap=DateRange(start, end, '[]'))
              .values('shift_id', 'valid', 'start_time', 'end_time', 'break_minutes')):
        versions.setdefault(str(v['shift_id']), []).append(v)
    rows = {str(r['id']): r for r in ShiftRow.objects.for_company(company_id).filter(pk__in=ids)
            .values('id', 'start_time', 'end_time', 'break_minutes')}

    def minutes(shift_id, d: date) -> int | None:
        sid = str(shift_id) if shift_id else None
        if not sid:
            return None
        r = next((v for v in versions.get(sid, ()) if (v['valid'].lower is None or v['valid'].lower <= d)
                  and (v['valid'].upper is None or d < v['valid'].upper)), None) or rows.get(sid)
        if r is None:
            return None
        return max(0, _span_min(r['start_time'], r['end_time']) - (r['break_minutes'] or 0))
    return minutes


def expected_share(v: dict) -> Decimal:
    """How much of the shift's minutes a worked day is expected to fill, for short and excess (RigoHR's Periodic
    Summary): a full day, half of one beside half-day leave, nothing on an off day or a trip; a day without a
    clock-in is not measured."""
    if not v.get('first_in'):
        return ZERO
    s, kinds = v.get('status'), _kinds(v.get('flags'))
    if s in OFF_DAYS or s in (S.TRAVEL, S.OFF_SHIFT, S.UNSCHEDULED, S.ON_LEAVE) or 'Travel' in kinds:
        return ZERO
    if s == S.HALF_DAY_LEAVE or 'HalfDayLeave' in kinds:
        return HALF
    return ONE
