"""LV-15: a weekday that is only a half day off (first or second half), as Rigo's Weekly Off Days allows. It is a working
day for the roster and payroll, worth half a day of leave, and measured against the other half in attendance.
Saturday is the demo weekly off: 29 Aug 2026 is a Saturday; 23 Sep 2026 a Wednesday."""
from __future__ import annotations

from empora.attendance import api as attendance_api
from empora.attendance.weekly_off import half_offs, weekly_offs
from tests.core.punches import insert_punch

from .helpers import world  # noqa: F401 (fixture)
from .test_sandwich_policy import _cell, _policy, _preview, _set

W = '/api/v1/attendance/weekly-off'
SAT = '2026-08-29'
SAT_NUM = 6


def _half_saturday(w, half='first', **extra):
    r = w.hr.post(f'{W}/company', {'effectiveFrom': '2026-01-01', 'days': [], 'halfDays': {str(SAT_NUM): half}, **extra})
    assert r.status_code == 201, r.content[:300]


def test_a_half_day_weekday_is_stored_shown_and_never_also_a_full_day(world):
    w = world
    _half_saturday(w, 'second')
    body = w.hr.get(f'{W}/company').json()
    assert body['current']['halfDays'] == {'6': 'second'} and body['current']['dayNames'] == 'Saturday (second half)'
    assert body['rules'][0]['halfDays'] == {'6': 'second'}
    bad = w.hr.post(f'{W}/company', {'effectiveFrom': '2026-02-01', 'days': [SAT_NUM], 'halfDays': {'6': 'first'}})
    assert bad.status_code == 400
    assert w.hr.post(f'{W}/company', {'effectiveFrom': '2026-02-01', 'days': [], 'halfDays': {'6': 'morning'}}).status_code == 400
    assert w.hr.post(f'{W}/company', {'effectiveFrom': '2026-02-01', 'days': [], 'halfDays': {'9': 'first'}}).status_code == 400


def test_the_resolver_calls_it_a_working_day_with_a_half_off(world):
    w = world
    sita = w.demo['sita']
    _half_saturday(w, 'first')
    assert weekly_offs([sita], [SAT])[(sita, SAT)] is False
    assert half_offs([sita], [SAT, '2026-08-28']) == {(sita, SAT): 'first'}
    # A person's own rule from a date wins over the company's, halves included.
    w.hr.post(f'{W}/employees', {'employeeId': sita, 'effectiveFrom': '2026-09-01', 'days': [SAT_NUM]})
    assert weekly_offs([sita], ['2026-09-05'])[(sita, '2026-09-05')] is True
    assert half_offs([sita], ['2026-09-05']) == {}
    assert half_offs([sita], [SAT]) == {(sita, SAT): 'first'}


def test_leave_counts_a_half_day_off_as_half_a_day(world):
    w = world
    _half_saturday(w, 'first')
    # Friday, Saturday (half), Sunday: 1 + 0.5 + 1.
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 2.5
    assert _preview(w, 'HOME', SAT, SAT)['days'] == 0.5
    # The sandwich rule charges the off half of a half day off between leave days, half a day.
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(True)}))
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 3
    # Rigo's AL rule keeps a weekly off between when the leave is 1 day: a 2.5-day block is longer, so it is charged.
    _set(w, 'HOME', _policy(weeklyOff={'between': {'leave': False, 'upTo': 3}}))
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 2.5
    _set(w, 'HOME', _policy(weeklyOff={'between': {'leave': False, 'upTo': 2}}))
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 3


def test_the_half_that_is_already_off_cannot_be_taken_as_leave(world):
    w = world
    _half_saturday(w, 'first')
    r = w.hr.get('/api/v1/leave/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': SAT, 'to': SAT,
                                           'halfDay': 'first_half'})
    assert r.status_code == 400 and 'half day off' in r.content.decode()
    ok = w.hr.get('/api/v1/leave/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': SAT, 'to': SAT,
                                            'halfDay': 'second_half'})
    assert ok.status_code == 200 and ok.json()['days'] == 0.5


def test_attendance_measures_the_other_half(world):
    w = world
    demo = w.demo
    _half_saturday(w, 'first')
    user = w.login_as(['hr']).user
    # Demo shift 10:00-18:00, cut-off at 14:00 by default: the first half (10:00-14:00) is off, so arriving at 14:00 is on time.
    insert_punch(demo['sita'], SAT, '14:00')
    insert_punch(demo['sita'], SAT, '18:00')
    day = attendance_api.recompute(user, {'employeeId': demo['sita'], 'localDate': SAT})['day']
    assert day['status'] == 'Present' and day['lateMin'] == 0
    assert {'kind': 'HalfDayOff', 'half': 'first_half'}.items() <= next(f for f in day['flags'] if f['kind'] == 'HalfDayOff').items()
    # Without any punch it is an absence of the working half, not a weekly off.
    absent = attendance_api.recompute(user, {'employeeId': demo['sita'], 'localDate': '2026-09-05'})['day']
    assert absent['status'] == 'Absent'
    # A day without a half-day rule is unchanged.
    plain = attendance_api.recompute(user, {'employeeId': demo['ram'], 'localDate': '2026-09-02'})['day']
    assert not any(f['kind'] == 'HalfDayOff' for f in plain['flags'])
