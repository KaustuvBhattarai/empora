"""
RigoHR's Attendance Summary and Periodic Attendance Summary (AT-9), as two attendance reports:

- `attendance-matrix`: one row per employee, one column per day holding the day's code (or, with view=times, its
  first in and last out), and the totals P, Leave, ABS, UPL and Travel; head-count rows by day come first.
- `attendance-periodic`: per employee, the days of the period, present, leave, UPL, absent, travel, time issue, late
  in and early out, the average first in, last out and hours, and the hours worked against the hours expected
  (the shift's span less its break on each day worked), with the short or excess.

Both take from/to (at most 92 days), branchId, orgUnitId and employeeId. The shares come from attendance.summary, so
the grid's totals and the periodic counts are the same numbers.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Q
from rest_framework import serializers

from empora.attendance.imported import imported_days
from empora.attendance.summary import (TOTALS, ZERO, day_code, days_of, expected_share, leave_codes, number,
                                       scheduled_minutes)
from empora.core.auth import AuthUser, assert_manages
from empora.core.clock import NPT
from empora.core.errors import ValidationError
from empora.core.validation import IsoDateField
from empora.db.models import BsCalendar, Employee

from .csv import Table, cols, hours, npt_hhmm

MAX_DAYS = 92
WEEKDAY = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
TOTAL_LABEL = {'present': 'P', 'leave': 'Leave', 'absent': 'ABS', 'upl': 'UPL', 'travel': 'Travel'}
HEADCOUNT_LABEL = {'present': 'Present', 'absent': 'Absent', 'leave': 'Leave', 'upl': 'UPL', 'travel': 'Travel'}


def summary_fields(placement_fields: dict) -> dict:
    return {'from': IsoDateField(), 'to': IsoDateField(), 'employeeId': serializers.UUIDField(required=False),
            'view': serializers.ChoiceField(('codes', 'times'), required=False), **placement_fields}


def _period(q: dict) -> tuple[date, date]:
    start, end = date.fromisoformat(str(q['from'])), date.fromisoformat(str(q['to']))
    if end < start:
        raise ValidationError([{'path': ['to'], 'message': 'The end date is before the start date.'}])
    if (end - start).days + 1 > MAX_DAYS:
        raise ValidationError([{'path': ['to'], 'message': f'Choose a period of at most {MAX_DAYS} days.'}])
    return start, end


def _people(cid, user: AuthUser, q: dict, start: date, end: date, *, team, placed_in) -> list[dict]:
    if q.get('employeeId'):
        assert_manages(user, q['employeeId'])
    people = (Employee.objects.for_company(cid).filter(Q(join_date__isnull=True) | Q(join_date__lte=end))
              .filter(Q(exit_date__isnull=True) | Q(exit_date__gte=start)).filter(team(user, 'id'))
              .filter(placed_in(cid, q, ref='pk', period=(start, end))))
    if q.get('employeeId'):
        people = people.filter(pk=q['employeeId'])
    return list(people.order_by('emp_code').values('id', 'emp_code', 'name_en', 'name_ne'))


def _stored(days, ids, start, end) -> dict:
    return {(str(r['employee_id']), r['local_date']): r for r in days.filter(employee_id__in=ids, local_date__range=(start, end))
            .values('employee_id', 'local_date', 'status', 'flags', 'first_in', 'last_out', 'worked_min', 'late_min',
                    'early_min', 'shift_id')}


def _day(stored: dict, imported: dict, codes: dict, eid: str, d: date) -> tuple[str, dict]:
    """A day's code and shares: an imported day (attendance history import) stands for the day, else the stored one."""
    i = imported.get((eid, d))
    if i:
        return i['code'], i['shares']
    return day_code(stored.get((eid, d)), codes.get((eid, d)))


def _calendar(start, end) -> dict:
    return dict(BsCalendar.objects.filter(ad_date__range=(start, end)).values_list('ad_date', 'bs_date'))


def matrix(cid, user, q, days, *, team, placed_in) -> Table:
    start, end = _period(q)
    times = q.get('view') == 'times'
    people = _people(cid, user, q, start, end, team=team, placed_in=placed_in)
    ids = [e['id'] for e in people]
    stored = _stored(days, ids, start, end)
    codes = leave_codes(cid, ids, start, end)
    imported = imported_days(cid, ids, start, end)
    bs = _calendar(start, end)
    period = list(days_of(start, end))
    heads = {k: {d: 0 for d in period} for k in HEADCOUNT_LABEL}
    rows = []
    for e in people:
        eid = str(e['id'])
        row = {'kind': 'employee', 'employee_id': eid, 'emp_code': e['emp_code'], 'name_en': e['name_en']}
        sums = dict.fromkeys(TOTALS, ZERO)
        for d in period:
            v = stored.get((eid, d))
            code, shares = _day(stored, imported, codes, eid, d)
            if (eid, d) in imported:
                v = None
            for k in TOTALS:
                sums[k] += shares[k]
                if shares[k] > 0:
                    heads[k][d] += 1
            if times and v and v.get('first_in'):
                row[f'd{d.isoformat()}'] = f"{npt_hhmm(v['first_in'])}–{npt_hhmm(v.get('last_out')) or '?'}"
            else:
                row[f'd{d.isoformat()}'] = code
        row.update({f't_{k}': number(sums[k]) for k in TOTALS})
        rows.append(row)
    head_rows = [{'kind': 'headcount', 'employee_id': None, 'emp_code': '', 'name_en': label,
                  **{f'd{d.isoformat()}': heads[k][d] for d in period}, **{f't_{t}': '' for t in TOTALS}}
                 for k, label in HEADCOUNT_LABEL.items()]
    day_cols = [(f'd{d.isoformat()}', f"{str(bs.get(d) or d.isoformat())[5:].replace('-', '/')} {WEEKDAY[d.weekday()]}")
                for d in period]
    return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), *day_cols,
                      *((f't_{k}', TOTAL_LABEL[k]) for k in TOTALS)),
                 head_rows + rows, f"attendance-summary-{start}_{end}",
                 extra={'days': [{'key': f'd{d.isoformat()}', 'date': d.isoformat(), 'bs': bs.get(d) and str(bs[d]),
                                  'weekday': WEEKDAY[d.weekday()]} for d in period],
                        'view': 'times' if times else 'codes'})


def _avg_clock(instants) -> str:
    """The average time of day of instants, Nepal time, 'HH:MM'."""
    mins = [t.astimezone(NPT).hour * 60 + t.astimezone(NPT).minute for t in instants if t]
    if not mins:
        return ''
    m = round(sum(mins) / len(mins))
    return f'{m // 60:02d}:{m % 60:02d}'


def _time_issue(v: dict) -> bool:
    kinds = {f.get('kind') for f in v.get('flags') or () if isinstance(f, dict)}
    return v.get('status') == 'Incomplete' or 'UnpairedPunch' in kinds or 'MissingOut' in kinds


def periodic(cid, user, q, days, *, team, placed_in) -> Table:
    start, end = _period(q)
    people = _people(cid, user, q, start, end, team=team, placed_in=placed_in)
    ids = [e['id'] for e in people]
    stored = _stored(days, ids, start, end)
    codes = leave_codes(cid, ids, start, end)
    imported = imported_days(cid, ids, start, end)
    expected_of = scheduled_minutes(cid, {v['shift_id'] for v in stored.values()}, start, end)
    period = list(days_of(start, end))
    out = []
    for e in people:
        eid = str(e['id'])
        sums = dict.fromkeys(TOTALS, ZERO)
        mine = [stored[(eid, d)] for d in period if (eid, d) in stored]
        for d in period:
            _, shares = _day(stored, imported, codes, eid, d)
            for k in TOTALS:
                sums[k] += shares[k]
        worked = sum(v['worked_min'] or 0 for v in mine)
        expected = sum(Decimal(expected_of(v['shift_id'], v['local_date']) or 0) * expected_share(v) for v in mine)
        balance = Decimal(worked) - expected
        with_hours = [v['worked_min'] for v in mine if v['worked_min']]
        out.append({
            'employee_id': eid, 'emp_code': e['emp_code'], 'name_en': e['name_en'], 'total_days': len(period),
            **{k: number(sums[k]) for k in TOTALS},
            'time_issue': sum(1 for v in mine if _time_issue(v)),
            'late_in': sum(1 for v in mine if (v['late_min'] or 0) > 0),
            'early_out': sum(1 for v in mine if (v['early_min'] or 0) > 0),
            'avg_in': _avg_clock(v['first_in'] for v in mine), 'avg_out': _avg_clock(v['last_out'] for v in mine),
            'avg_hours': hours(sum(with_hours) / len(with_hours)) if with_hours else '0.00',
            'worked_hours': hours(worked), 'expected_hours': hours(expected),
            'balance_hours': ('-' if balance < 0 else '') + hours(abs(balance)),
            'short_excess': 'short' if balance < 0 else ('excess' if balance > 0 else ''),
        })
    return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('total_days', 'Total days'), ('present', 'Present'),
                      ('leave', 'Leave'), ('upl', 'UPL'), ('absent', 'Absent'), ('travel', 'Travel'),
                      ('time_issue', 'Time issue'), ('late_in', 'Late in'), ('early_out', 'Early out'),
                      ('avg_in', 'Avg in'), ('avg_out', 'Avg out'), ('avg_hours', 'Avg hours'),
                      ('worked_hours', 'Worked (h)'), ('expected_hours', 'Expected (h)'),
                      ('balance_hours', 'Short/excess (h)'), ('short_excess', 'Short or excess')),
                 out, f"periodic-attendance-{start}_{end}")
