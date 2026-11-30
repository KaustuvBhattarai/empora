"""AT-9: RigoHR's Attendance Summary (the code grid) and Periodic Attendance Summary. Sita's week of 2026-09-20 (Sun)
to 2026-09-26 (Sat, the weekly off) holds one day of each kind; Ram has no calculated days."""
from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.test import Client

from engines.attendance import local_time_ms
from empora.attendance.repo import from_ms
from empora.core.errors import ValidationError
from empora.reports import service
from tests.core.fixtures import bearer
from tests.support.sql import execute, one

WEEK = {'from': '2026-09-20', 'to': '2026-09-26'}


@pytest.fixture
def hr(login_as):
    return login_as(['hr']).user


def _at(d, hhmm):
    return from_ms(local_time_ms(d, hhmm)) if hhmm else None


def _day(emp, d, status, *, flags=(), first=None, last=None, worked=0, late=0, early=0, shift=None):
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, flags, first_in, last_out,
                 worked_min, late_min, early_min, shift_id)
               VALUES (%s, %s, 1, %s, 'h', %s::jsonb, %s, %s, %s, %s, %s, %s)""",
            [emp, d, status, json.dumps(list(flags)), _at(d, first), _at(d, last), worked, late, early, shift])


@pytest.fixture
def week(demo):
    sita, gen = demo['sita'], demo['shift_id']
    lt = one("SELECT id, code FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1", [demo['company_id']])
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, status, reason, half_day)
               VALUES (%s, %s, '2026-09-21', '2026-09-21', 0.5, 'approved', 'x', 'first_half')""", [sita, lt['id']])
    _day(sita, '2026-09-20', 'Present', first='10:05', last='18:30', worked=505, late=5, shift=gen)
    _day(sita, '2026-09-21', 'HalfDayLeave', flags=[{'kind': 'HalfDayLeave', 'half': 'first'}], first='14:00', last='18:00',
         worked=240, shift=gen)
    _day(sita, '2026-09-22', 'Absent', shift=gen)
    _day(sita, '2026-09-23', 'OnLeave', flags=[{'kind': 'UnpaidLeave'}], shift=gen)
    _day(sita, '2026-09-24', 'Travel', flags=[{'kind': 'Travel', 'trip_id': 't'}], shift=gen)
    _day(sita, '2026-09-25', 'Incomplete', flags=[{'kind': 'MissingOut'}], first='09:50', early=0, shift=gen)
    _day(sita, '2026-09-26', 'WeeklyOff', shift=gen)
    return {'leave_code': lt['code'], 'gen': gen}


def _sita(table):
    return next(r for r in table.rows if r.get('emp_code') == 'E001')


def test_the_grid_shows_rigo_codes_and_totals(demo, hr, week):
    t = service.attendance_report(hr, 'attendance-matrix', WEEK)
    sita = _sita(t)
    codes = [sita[f'd2026-09-{n}'] for n in range(20, 27)]
    assert codes == ['P', f"{week['leave_code']}/2", 'ABS', 'UPL', 'TRV', 'P', 'WH']
    assert (sita['t_present'], sita['t_leave'], sita['t_absent'], sita['t_upl'], sita['t_travel']) == ('2.5', '0.5', '1', '1', '1')
    ram = next(r for r in t.rows if r.get('emp_code') == 'E002')
    assert ram['d2026-09-20'] == '' and ram['t_present'] == '0'
    heads = {r['name_en']: r for r in t.rows if r['kind'] == 'headcount'}
    assert heads['Present']['d2026-09-20'] == 1 and heads['Present']['d2026-09-22'] == 0
    assert heads['Absent']['d2026-09-22'] == 1 and heads['Travel']['d2026-09-24'] == 1 and heads['Leave']['d2026-09-21'] == 1
    assert t.rows[0]['kind'] == 'headcount'                                   # the head-count rows come first
    assert [d['weekday'] for d in t.extra['days']][:2] == ['Sun', 'Mon'] and t.extra['days'][0]['bs'] == '2083-06-04'


def test_the_time_record_view_shows_in_and_out(demo, hr, week):
    sita = _sita(service.attendance_report(hr, 'attendance-matrix', {**WEEK, 'view': 'times'}))
    assert sita['d2026-09-20'] == '10:05–18:30'
    assert sita['d2026-09-25'] == '09:50–?'
    assert sita['d2026-09-22'] == 'ABS'                                       # no punch: the code


def test_grid_totals_equal_the_periodic_counts_and_payroll_loss_of_pay(demo, hr, week):
    grid = _sita(service.attendance_report(hr, 'attendance-matrix', WEEK))
    per = _sita(service.attendance_report(hr, 'attendance-periodic', WEEK))
    for k in ('present', 'leave', 'absent', 'upl', 'travel'):
        assert grid[f't_{k}'] == per[k], k
    assert (per['total_days'], per['time_issue'], per['late_in'], per['early_out']) == (7, 1, 1, 0)
    from empora.payroll.runs import _attendance
    assert _attendance(demo['sita'], WEEK['from'], WEEK['to'])['lop'] == Decimal(per['absent']) + Decimal(per['upl'])


def test_short_and_excess_are_worked_less_the_shift_less_its_break(demo, hr, week):
    s = one('SELECT start_time, end_time, break_minutes FROM shift WHERE id = %s', [week['gen']])
    span = (s['end_time'].hour * 60 + s['end_time'].minute) - (s['start_time'].hour * 60 + s['start_time'].minute)
    expected = Decimal(span - s['break_minutes']) * Decimal('2.5')            # Present, half of HalfDayLeave, Incomplete
    per = _sita(service.attendance_report(hr, 'attendance-periodic', WEEK))
    balance = Decimal(505 + 240) - expected
    assert per['expected_hours'] == f'{expected / 60:.2f}'
    assert per['worked_hours'] == f'{Decimal(745) / 60:.2f}'
    assert per['balance_hours'] == ('-' if balance < 0 else '') + f'{abs(balance) / 60:.2f}'
    assert per['short_excess'] == ('short' if balance < 0 else 'excess')
    assert (per['avg_in'], per['avg_out']) == ('11:18', '18:15')               # (10:05+14:00+09:50)/3, (18:30+18:00)/2
    assert per['avg_hours'] == f'{Decimal(745) / 2 / 60:.2f}'


def test_a_period_longer_than_92_days_is_refused(demo, hr):
    with pytest.raises(ValidationError):
        service.attendance_report(hr, 'attendance-matrix', {'from': '2026-01-01', 'to': '2026-04-03'})
    with pytest.raises(ValidationError):
        service.attendance_report(hr, 'attendance-periodic', {'from': '2026-09-26', 'to': '2026-09-20'})
    assert service.attendance_report(hr, 'attendance-periodic', {'from': '2026-01-01', 'to': '2026-04-01'}).rows


def test_employee_filter_and_csv(demo, hr, week, login_as):
    t = service.attendance_report(hr, 'attendance-periodic', {**WEEK, 'employeeId': demo['sita']})
    assert [r['emp_code'] for r in t.rows] == ['E001']
    res = Client().get('/api/v1/reports/attendance-matrix', {**WEEK, 'format': 'csv'}, **bearer(login_as(['hr']).token))
    assert res.status_code == 200
    text = res.content.decode('utf-8-sig')
    assert text.splitlines()[0].startswith('Emp code,Name,') and 'UPL' in text
