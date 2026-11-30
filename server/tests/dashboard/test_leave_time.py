"""AT-16: RigoHR's Leave & Time dashboard (today, yesterday or the day before; At Work, On Leave, Absent, On Travel and
On Holiday, with "not calculated" for the rest) and its Whereabout (one person today and the next 7 days). The demo has
two employees, Sita and Ram; Saturday is their weekly off."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.test import Client

from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError
from empora.dashboard import services as dash
from tests.core.fixtures import bearer
from tests.support.sql import execute, one


@pytest.fixture
def hr(login_as):
    return login_as(['hr']).user


def _day(emp, d, status, flags=()):
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, flags)
               VALUES (%s, %s, 1, %s, 0, 'h', %s::jsonb)""", [emp, d, status, json.dumps(list(flags))])


def _tiles(d):
    return {t['key']: t['value'] for t in d['tiles']}


def test_the_day_switcher_changes_every_tile_and_the_tiles_add_up_to_the_head_count(demo, hr):
    today = npt_today()
    yesterday, before = (today - timedelta(days=1)).isoformat(), (today - timedelta(days=2)).isoformat()
    _day(demo['sita'], today.isoformat(), 'Present')
    _day(demo['ram'], today.isoformat(), 'Absent')
    _day(demo['sita'], yesterday, 'Travel')
    _day(demo['ram'], yesterday, 'HalfDayLeave')
    _day(demo['sita'], before, 'WeeklyOff')
    _day(demo['ram'], before, 'Present', flags=[{'kind': 'Travel'}])         # a trip with a punch is still a trip

    now = dash.leave_time(hr)
    assert now['date'] == today.isoformat() and now['days'] == [today.isoformat(), yesterday, before]
    assert [t['label'] for t in now['tiles']] == ['At Work', 'On Leave', 'Absent', 'On Travel', 'On Holiday']
    assert _tiles(now) == {'atWork': 1, 'onLeave': 0, 'absent': 1, 'onTravel': 0, 'onHoliday': 0}
    y = dash.leave_time(hr, yesterday)
    assert _tiles(y) == {'atWork': 0, 'onLeave': 1, 'absent': 0, 'onTravel': 1, 'onHoliday': 0}
    b = dash.leave_time(hr, before)
    assert _tiles(b) == {'atWork': 0, 'onLeave': 0, 'absent': 0, 'onTravel': 1, 'onHoliday': 1}
    for d in (now, y, b):
        assert d['headcount'] == 2 and sum(_tiles(d).values()) + d['notCalculated'] == d['headcount']
    # A day with nothing worked out counts as not calculated.
    execute('DELETE FROM attendance_day WHERE employee_id = %s AND local_date = %s', [demo['ram'], today.isoformat()])
    assert dash.leave_time(hr)['notCalculated'] == 1
    with pytest.raises(BadRequestError):
        dash.leave_time(hr, (today - timedelta(days=3)).isoformat())
    with pytest.raises(BadRequestError):
        dash.leave_time(hr, (today + timedelta(days=1)).isoformat())


def test_pending_requests_by_type_issues_and_the_last_terminal_contact(demo, hr):
    execute("UPDATE device SET last_seen_at = now() - interval '5 minutes' WHERE id = %s", [demo['device_id']])
    d = dash.leave_time(hr)
    assert [(p['key'], p['label']) for p in d['pending']] == [('leave', 'Leave'), ('time', 'Time'), ('overtime', 'Overtime')]
    assert d['pending'][1]['kinds'] == ['regularisation_request', 'attendance_change_request']
    assert d['lastTerminalContact'] is not None
    assert set(d['issues']) >= {'employees', 'missing', 'absent'}


def test_only_hr_attendance_admins_and_executives_open_it(demo, login_as):
    with pytest.raises(ForbiddenError):
        dash.leave_time(login_as(['manager']).user)
    assert dash.leave_time(login_as(['attendance_admin']).user)['headcount'] == 2
    assert dash.leave_time(login_as(['executive']).user)['headcount'] == 2


def test_whereabout_lists_today_and_the_next_seven_days(demo, hr):
    today = npt_today()
    days = [today + timedelta(days=i) for i in range(8)]
    lt = one('SELECT id FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1', [demo['company_id']])['id']
    leave_day, holiday = days[2].isoformat(), days[3].isoformat()
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, status, reason)
               VALUES (%s, %s, %s, %s, 1, 'approved', 'x')""", [demo['sita'], lt, leave_day, leave_day])
    execute('INSERT INTO holiday (company_id, local_date, name_en) VALUES (%s, %s, %s)', [demo['company_id'], holiday, 'Tihar'])
    w = dash.whereabout(hr, demo['sita'])
    assert w['employee']['name'] == 'Sita Sharma' and [x['date'] for x in w['days']] == [d.isoformat() for d in days]
    by = {x['date']: x for x in w['days']}
    assert by[leave_day]['label'] == 'On leave'
    assert by[holiday]['kind'] == 'holiday' and by[holiday]['detail'] == 'Tihar'
    saturdays = [d.isoformat() for d in days if d.weekday() == 5 and d.isoformat() not in (leave_day, holiday)]
    assert saturdays and all(by[s]['label'] == 'Weekly off' for s in saturdays)
    rest = [x for x in w['days'] if x['date'] not in (leave_day, holiday, *saturdays)]
    assert rest and all(x['label'] == 'Working day' for x in rest)


def test_the_endpoints(demo, login_as):
    c, h = Client(), bearer(login_as(['hr']).token)
    r = c.get('/api/v1/dashboard/leave-time', **h)
    assert r.status_code == 200 and len(r.json()['tiles']) == 5
    assert c.get('/api/v1/dashboard/leave-time', {'date': '2000-01-01'}, **h).status_code == 400
    w = c.get('/api/v1/dashboard/whereabout', {'employeeId': demo['ram']}, **h)
    assert w.status_code == 200 and len(w.json()['days']) == 8
    assert c.get('/api/v1/dashboard/whereabout', {'employeeId': '00000000-0000-7000-8000-000000000999'}, **h).status_code == 404
