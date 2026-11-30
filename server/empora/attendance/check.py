"""
Employee Attendance Check (RigoHR's /hr/leavetime/operation/attendance-check; docs/rigo-parity/04-attendance-time.md
AT-8): one employee's days for a period, with the counts RigoHR shows above them (Total days, Present days, Leave days,
Absent days, Time issue, and Late in and Early out), its type filter (Absent days, Time issue days, Leave days, Present
days, Late in, Early out) and, for the list and its download, each day's Day type, Shift and Office time, Event (the
holiday or the leave), Office hours, Work hours and the check-in and check-out notes of an approved time request.

The statuses are the stored day records, read as the employee's own calendar reads them (pages/employee/
MyAttendancePage.jsx): today's open day (a check-in, no check-out yet) counts as present, not as a time issue.
Who may look: the person, their manager, and HR or the attendance team (assert_manages).
"""
from __future__ import annotations

from datetime import date, timedelta, timezone

from django.db.models import F
from rest_framework import serializers

from empora.core.auth import AuthUser, assert_manages, company_id_of
from empora.core.bsdate import bs_iso
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import AttendanceDay, Employee, LeaveRequest, RegularisationLine, RegularisationRequest, Shift

from .imported import with_imported
from .service import list_days

S = AttendanceDay.Status
TYPES = ('absent', 'time_issue', 'leave', 'present', 'late', 'early_out')
TYPE_LABEL = {'absent': 'Absent days', 'time_issue': 'Time issue days', 'leave': 'Leave days', 'present': 'Present days',
              'late': 'Late in', 'early_out': 'Early out'}
PRESENT = {S.PRESENT, S.WFH, S.HALF_DAY}
LEAVE = {S.ON_LEAVE, S.HALF_DAY_LEAVE}
MAX_DAYS = 366
NPT = timezone(timedelta(minutes=345))

DaysQueryIn = type('DaysQueryIn', (serializers.Serializer,), {
    '__doc__': 'GET /attendance/days: ?employeeId=&from=&to= and &type= (one of TYPES) and &format=csv.',
    'employeeId': serializers.UUIDField(),
    'from': IsoDateField(),
    'to': IsoDateField(),
    'type': serializers.ChoiceField(TYPES, required=False),
    'format': serializers.ChoiceField(('json', 'csv'), required=False),
})


def _iso(v) -> str:
    return v.isoformat() if hasattr(v, 'isoformat') else str(v)


def kinds_of(day: dict, today: str) -> set[str]:
    """The types a day counts under."""
    status = day['status']
    open_today = (status == S.INCOMPLETE and _iso(day['local_date']) == today and day.get('first_in')
                  and not day.get('last_out'))
    out = set()
    if status in PRESENT or open_today:
        out.add('present')
    if status in LEAVE:
        out.add('leave')
    if status == S.ABSENT:
        out.add('absent')
    if status == S.INCOMPLETE and not open_today:
        out.add('time_issue')
    if (day.get('late_min') or 0) > 0:
        out.add('late')
    if (day.get('early_min') or 0) > 0:
        out.add('early_out')
    return out


def summary_of(days: list[dict], today: str) -> dict:
    """RigoHR's counts: {total, present, leave, absent, timeIssue, late, earlyOut}, plain numbers of days."""
    counts = {t: 0 for t in TYPES}
    for d in days:
        for k in kinds_of(d, today):
            counts[k] += 1
    return {'total': len(days), 'present': counts['present'], 'leave': counts['leave'], 'absent': counts['absent'],
            'timeIssue': counts['time_issue'], 'late': counts['late'], 'earlyOut': counts['early_out']}


def _shift_minutes(start, end) -> int:
    a, b = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    return (b - a) % 1440 or 1440


def _enrich(company_id: str, employee_id: str, days: list[dict], lo: str, hi: str) -> None:
    """Each day's Day type, Shift and Office time, Office hours, Event and the approved time request's notes."""
    from empora.attendance.weekly_off import weekly_offs
    from empora.shifts.holiday_rules import holiday_map

    gender = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('gender', flat=True).first()
    dates = [_iso(d['local_date']) for d in days]
    shifts = {str(s['id']): s for s in Shift.objects.for_company(company_id)
              .filter(pk__in={d['shift_id'] for d in days if d.get('shift_id')})
              .values('id', 'code', 'name_en', 'start_time', 'end_time')}
    holidays = holiday_map(company_id, [{'id': employee_id, 'gender': gender}], lo, hi)
    off = weekly_offs([employee_id], dates) if dates else {}
    leaves = list(LeaveRequest.objects.for_company(company_id)
                  .filter(employee_id=employee_id, status=LeaveRequest.Status.APPROVED, from_date__lte=hi, to_date__gte=lo)
                  .values('from_date', 'to_date', type_name=F('leave_type__name_en')))
    notes = {}
    for x in (RegularisationLine.objects.for_company(company_id)
              .filter(request__employee_id=employee_id, request__status=RegularisationRequest.Status.APPROVED,
                      local_date__range=(lo, hi))
              .order_by('local_date', 'request__created_at').values('local_date', 'in_note', 'out_note')):
        n = notes.setdefault(_iso(x['local_date']), {'in': None, 'out': None})
        n['in'] = x['in_note'] or n['in']
        n['out'] = x['out_note'] or n['out']
    for d in days:
        iso = _iso(d['local_date'])
        hol = [h['name_en'] for h in holidays.get((employee_id, iso), []) if h.get('applies', True)]
        leave = [x['type_name'] for x in leaves if _iso(x['from_date']) <= iso <= _iso(x['to_date'])]
        d['day_type'] = 'Holiday' if hol else 'Weekly off' if off.get((employee_id, iso)) else 'Working day'
        d['event'] = ', '.join(hol + leave) or None
        s = shifts.get(str(d.get('shift_id')))
        d['shift_name'] = (s['name_en'] or s['code']) if s else None
        d['shift_start'] = s['start_time'].strftime('%H:%M') if s else None
        d['shift_end'] = s['end_time'].strftime('%H:%M') if s else None
        d['office_min'] = _shift_minutes(s['start_time'], s['end_time']) if s else None
        n = notes.get(iso, {})
        d['in_note'], d['out_note'] = n.get('in'), n.get('out')


def _query(user: AuthUser, query: dict) -> tuple[dict, str]:
    q = plain(validate(DaysQueryIn, {k: v for k, v in query.items() if v not in (None, '')}))
    company_id = company_id_of(user)
    if not Employee.objects.for_company(company_id).filter(pk=q['employeeId']).exists():
        raise NotFoundError('employee not found')
    assert_manages(user, str(q['employeeId']), 'attendance')
    lo, hi = date.fromisoformat(q['from']), date.fromisoformat(q['to'])
    if hi < lo or (hi - lo).days >= MAX_DAYS:
        raise BadRequestError(f'choose at most {MAX_DAYS} days, the end on or after the start')
    return q, company_id


def check(user: AuthUser, query: dict) -> dict:
    """GET /attendance/days: {days, summary}. `summary` counts the whole period; `type` narrows `days` only."""
    q, company_id = _query(user, query)
    employee_id = str(q['employeeId'])
    days = with_imported(company_id, employee_id, list_days(employee_id, q['from'], q['to']), q['from'], q['to'])
    today = npt_today().isoformat()
    summary = summary_of(days, today)
    if q.get('type'):
        days = [d for d in days if q['type'] in kinds_of(d, today)]
    _enrich(company_id, employee_id, days, q['from'], q['to'])
    for d in days:
        if d.get('imported'):
            d['event'] = f"{d['code']} (imported)"
    return {'days': days, 'summary': summary}


def _clock(at) -> str:
    return at.astimezone(NPT).strftime('%H:%M') if at else ''


def _hm(minutes) -> str:
    return f'{int(minutes) // 60}:{int(minutes) % 60:02d}' if minutes else ''


def _state(d: dict) -> str:
    """RigoHR's Att. state, in words: "Late in: 12m, Early out: 5m"; "Missing check-out"."""
    parts = []
    if (d.get('late_min') or 0) > 0:
        parts.append(f"Late in: {d['late_min']}m")
    if (d.get('early_min') or 0) > 0:
        parts.append(f"Early out: {d['early_min']}m")
    if d['status'] == S.INCOMPLETE:
        parts.append('Missing check-out' if d.get('first_in') else 'Missing check-in')
    return ', '.join(parts)


CSV_COLUMNS = (('bs', 'Date (BS)'), ('ad', 'Date (AD)'), ('day', 'Day'), ('name', 'Employee name'), ('eid', 'EID'),
               ('day_type', 'Day type'), ('shift', 'Shift'), ('office_time', 'Office time'), ('status', 'Att. status'),
               ('event', 'Event'), ('state', 'Att. state'), ('office_hours', 'Office hours'), ('check_in', 'Check in'),
               ('check_out', 'Check out'), ('work_hours', 'Work hours'), ('in_note', 'Check-in note'),
               ('out_note', 'Check-out note'))


def check_csv(user: AuthUser, query: dict):
    """GET /attendance/days?format=csv: the list as RigoHR's download, a row a day."""
    from empora.reports.csv import csv_response
    q, company_id = _query(user, query)
    out = check(user, query)
    emp = Employee.objects.for_company(company_id).filter(pk=q['employeeId']).values('name_en', 'emp_code').first()
    labels = dict(S.choices)
    rows = []
    for d in out['days']:
        ad = date.fromisoformat(_iso(d['local_date']))
        rows.append({
            'bs': bs_iso(ad), 'ad': ad.isoformat(), 'day': ad.strftime('%a'), 'name': emp['name_en'], 'eid': emp['emp_code'],
            'day_type': d['day_type'], 'shift': d['shift_name'] or '',
            'office_time': f"{d['shift_start']}-{d['shift_end']}" if d['shift_start'] else '',
            'status': labels.get(d['status'], d['status']), 'event': d['event'] or '', 'state': _state(d),
            'office_hours': _hm(d['office_min']), 'check_in': _clock(d['first_in']), 'check_out': _clock(d['last_out']),
            'work_hours': _hm(d['worked_min']), 'in_note': d['in_note'] or '', 'out_note': d['out_note'] or ''})
    name = f"attendance-{emp['emp_code']}-{q['from']}-to-{q['to']}{'-' + q['type'] if q.get('type') else ''}"
    return csv_response(name, [{'key': k, 'header': h} for k, h in CSV_COLUMNS], rows)
