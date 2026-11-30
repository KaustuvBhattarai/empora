"""Per-type sandwich policy (LV-1) and RigoHR's hourly leave rules (LV-5). Saturday is the weekly off: 29 Aug 2026 is a
Saturday, 2 Sep 2026 a Wednesday."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from empora.attendance import repo
from empora.db.models import LeaveRequest
from empora.leave import sandwich
from tests.support.sql import execute, one

from .helpers import world  # noqa: F401 (fixture)

L = '/api/v1/leave'


def _cell(leave=False, up_to=None):
    return {'leave': leave, 'upTo': up_to}


def _policy(**rows):
    keep = {'between': _cell(), 'before': _cell(), 'after': _cell()}
    out = {'weeklyOff': dict(keep), 'publicHoliday': dict(keep), 'festivalHoliday': dict(keep), 'festivalRules': False}
    for k, v in rows.items():
        out[k] = v if k == 'festivalRules' else {**keep, **v}
    return out


def _set(w, code, policy):
    r = w.hr.patch(f"{L}/types/{w.t(code)}", {'sandwichPolicy': policy})
    assert r.status_code in (200, 204), r.content[:300]


def _preview(w, code, frm, to, who='sita', **extra):
    r = w.hr.get(f'{L}/preview', {'employeeId': w.demo[who], 'leaveTypeId': w.t(code), 'from': frm, 'to': to, **extra})
    assert r.status_code == 200, r.content[:300]
    return r.json()


def _holiday(w, d, name, kind='national_day'):
    execute("INSERT INTO holiday (company_id, local_date, name_en, kind) VALUES (%s, %s, %s, %s)", [w.company, d, name, kind])


def _leave_policy(w, **kv):
    execute("UPDATE company_setting SET value = value || %s::jsonb WHERE company_id = %s AND key = 'leave.policy'",
            [json.dumps(kv), w.company])


def test_rigo_annual_leave_charges_a_weekly_off_between_once_longer_than_a_day(world):
    w = world
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(False, 1)}))
    p = _preview(w, 'HOME', '2026-08-28', '2026-08-30')               # Fri, Sat off, Sun
    assert (p['days'], p['chargedOffDays'], p['sandwichApplied']) == (3, ['2026-08-29'], True)
    assert [r['record'] for r in p['clubbing'] if r['date'] == '2026-08-29'] == ['Leave (sandwich)']
    # Up to 2 days of leave keeps the Saturday a day off.
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(False, 2)}))
    p = _preview(w, 'HOME', '2026-08-28', '2026-08-30')
    assert (p['days'], p['excludedDays']) == (2, ['2026-08-29'])
    # A public holiday between leave days stays a holiday.
    _holiday(w, '2026-09-02', 'Constitution Day')
    p = _preview(w, 'HOME', '2026-09-01', '2026-09-03')
    assert p['days'] == 2
    assert next(r for r in p['clubbing'] if r['date'] == '2026-09-02')['dayType'] == 'Public holiday: Constitution Day'
    tables = {t['kind']: t for t in p['rules']}
    assert tables['weeklyOff']['rows'][0]['treatment'] == 'Day off'
    assert tables['festivalHoliday']['note'] == 'Follows the public holiday rules'


def test_unpaid_leave_charges_weekly_offs_but_not_festivals(world):
    w = world
    lwp = one("SELECT * FROM leave_type WHERE id = %s", [w.t('LWP')])
    _set(w, 'LWP', sandwich.recommended({**lwp, 'event_days': None, 'paid': False}))
    assert _preview(w, 'LWP', '2026-08-28', '2026-08-30')['days'] == 3
    _holiday(w, '2026-09-02', 'Dashain', 'national_festival')
    p = _preview(w, 'LWP', '2026-09-01', '2026-09-03')
    assert p['days'] == 2 and p['chargedOffDays'] == []


def test_days_off_before_and_after_the_leave(world):
    w = world
    _set(w, 'HOME', _policy(weeklyOff={'before': _cell(True), 'after': _cell(True)}))
    # Friday alone: the Saturday after it is charged.
    p = _preview(w, 'HOME', '2026-08-28', '2026-08-28')
    assert (p['days'], p['chargedOffDays']) == (2, ['2026-08-29'])
    # Sunday alone: the Saturday before it is charged.
    p = _preview(w, 'HOME', '2026-08-30', '2026-08-30')
    assert (p['days'], p['chargedOffDays']) == (2, ['2026-08-29'])
    # With a leave already on Friday the Saturday is the gap between two leaves: not charged as "before" again.
    LeaveRequest.objects.create(employee_id=w.demo['sita'], leave_type_id=w.t('CASUAL'), from_date=date(2026, 8, 28),
                                to_date=date(2026, 8, 28), days_requested=Decimal(1), status='approved',
                                bridge_days=Decimal(0))
    p = _preview(w, 'HOME', '2026-08-30', '2026-08-30')
    assert p['chargedOffDays'] == []


def test_event_leave_ending_before_a_weekly_off_charges_it(world):
    w = world
    t = one("SELECT * FROM leave_type WHERE id = %s", [w.t('MOURNING')])
    _set(w, 'MOURNING', sandwich.recommended(t))
    p = _preview(w, 'MOURNING', '2026-08-26', '2026-08-28')           # Wed to Fri
    assert (p['days'], p['chargedOffDays']) == (4, ['2026-08-29'])


def test_type_without_a_policy_keeps_the_old_switch(world):
    w = world
    rows = {t['code']: t for t in w.hr.get(f'{L}/types').json()['types']}
    assert rows['HOME']['sandwich_effective']['weeklyOff']['between'] == {'leave': False, 'upTo': None}
    assert rows['HOME']['sandwich_recommended']['weeklyOff']['between'] == {'leave': False, 'upTo': 1}
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 2
    w.hr.patch(f"{L}/types/{w.t('HOME')}", {'sandwichRule': True})
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 3


def test_policy_is_checked(world):
    w = world
    bad = w.hr.patch(f"{L}/types/{w.t('HOME')}", {'sandwichPolicy': {'weeklyOff': {'between': {'upTo': -1}}}})
    assert bad.status_code == 400 and 'upTo' in bad.json()['error']
    assert w.sita.patch(f"{L}/types/{w.t('HOME')}", {'sandwichPolicy': _policy()}).status_code == 403
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(True)}))
    _set(w, 'HOME', None)
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 2


def test_unpaid_day_off_follows_the_charged_days(world):
    w = world
    LeaveRequest.objects.create(employee_id=w.demo['sita'], leave_type_id=w.t('LWP'), from_date=date(2026, 8, 28),
                                to_date=date(2026, 8, 28), days_requested=Decimal(2), status='approved',
                                bridge_days=Decimal(0), charged_off_days=[date(2026, 8, 29)])
    assert repo.unpaid_day_off(w.demo['sita'], '2026-08-29')
    assert not repo.unpaid_day_off(w.demo['sita'], '2026-09-05')


# ---------------------------------------------------------------- hourly leave

DAY = '2026-09-21'


def test_an_hour_is_an_eighth_of_a_day_and_requests_are_capped(world):
    w = world
    p = _preview(w, 'HOME', DAY, DAY, fromTime='10:00', toTime='11:00')
    assert (p['days'], p['hours']) == (0.125, 1)
    assert p['hourlyRules']['hoursPerDay'] == 8 and p['hourlyRules']['maxHours'] == 2
    r = w.hr.get(f'{L}/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                  'fromTime': '10:00', 'toTime': '13:00'})
    assert r.status_code == 400 and 'at most 2 hour' in r.json()['error']
    _leave_policy(w, hourlyMaxHours=4, hourlyStepMinutes=30)
    assert _preview(w, 'HOME', DAY, DAY, fromTime='10:00', toTime='13:00')['days'] == 0.375
    r = w.hr.get(f'{L}/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                  'fromTime': '10:00', 'toTime': '11:45'})
    assert r.status_code == 400 and 'steps of 30' in r.json()['error']
    _leave_policy(w, hourlyEnabled=False)
    r = w.hr.get(f'{L}/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                  'fromTime': '10:00', 'toTime': '11:00'})
    assert r.status_code == 400 and 'turned off' in r.json()['error']


def test_unpaid_leave_by_the_hour_reaches_loss_of_pay(world):
    w = world
    assert w.hr.patch(f"{L}/types/{w.t('LWP')}", {'allowHourly': True}).status_code in (200, 204)
    p = _preview(w, 'LWP', DAY, DAY, fromTime='10:00', toTime='12:00')
    assert p['days'] == 0.25
    LeaveRequest.objects.create(employee_id=w.demo['sita'], leave_type_id=w.t('LWP'), from_date=date(2026, 9, 21),
                                to_date=date(2026, 9, 21), days_requested=Decimal('0.25'), status='approved',
                                bridge_days=Decimal(0), from_time='10:00', to_time='12:00', hours=Decimal(2))
    from empora.payroll.runs import _attendance
    assert _attendance(w.demo['sita'], '2026-09-01', '2026-09-30')['lop'] >= Decimal('0.25')


def test_rostered_shift_cannot_take_hours_unless_allowed(world):
    w = world
    shift = one("SELECT shift_id FROM shift_assignment WHERE employee_id = %s LIMIT 1", [w.demo['sita']])['shift_id']
    execute("INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, %s)", [w.demo['sita'], DAY, shift])
    r = w.hr.get(f'{L}/preview', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                  'fromTime': '10:00', 'toTime': '11:00'})
    assert r.status_code == 400 and 'rostered' in r.json()['error']
    _leave_policy(w, hourlyShiftWorkers=True)
    assert _preview(w, 'HOME', DAY, DAY, fromTime='10:00', toTime='11:00')['days'] == 0.125


def test_substitute_is_kept_with_the_request(world):
    w = world
    w.hr.post(f'{L}/adjust', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'deltaDays': 5,
                              'reason': 'opening balance', 'kind': 'allocation'})
    r = w.hr.post(f'{L}/requests', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                    'reason': 'family', 'substituteId': w.demo['ram']})
    assert r.status_code == 201, r.content[:300]
    row = w.hr.get(f'{L}/requests', {'scope': 'all', 'page': 1, 'stage': 'all'}).json()['requests'][0]
    assert row['substitute_name'] and row['charged_off_days'] == []
    same = w.hr.post(f'{L}/requests', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': '2026-09-22',
                                       'to': '2026-09-22', 'reason': 'x', 'substituteId': w.demo['sita']})
    assert same.status_code == 400
