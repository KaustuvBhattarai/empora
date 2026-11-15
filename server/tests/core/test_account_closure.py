"""
SEC-A-07: an exit date closes the linked account once it passes, so HR cannot close an administrator's account by
any of the ways an exit date is set: the employee form, a separation in the career history (recorded at once, or
raised for a second HR approval), a recorded exit or termination, or a changed last working day. Another
administrator can. An administrator's own resignation is still accepted the usual way.

The refusals fail on the code before the fix; the resignation test guards the exception for the holder's own request.
"""
from __future__ import annotations

import json

import pytest
from django.test import Client

from hajiri.core.clock import npt_today
from tests.support.sql import execute, one
from tests.web.factories import set_safeguards

API = '/api/v1'


def call(login, method, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {login.token}'}
    r = getattr(c, method)(API + path, json.dumps(body or {}), content_type='application/json', **kw)
    try:
        r.body = r.json()
    except ValueError:
        r.body = {}
    return r


def _employee(demo, code: str, name: str) -> str:
    e = one("INSERT INTO employee (company_id, emp_code, name_en, join_date) VALUES (%s, %s, %s, '2025-01-01') RETURNING id",
            [demo['company_id'], code, name])['id']
    execute("INSERT INTO employee_assignment (employee_id, valid, employment_type) VALUES (%s, daterange('2025-01-01', NULL), 'regular')", [e])
    return str(e)


@pytest.fixture
def t(demo, login_as):
    boss = _employee(demo, 'E960', 'Asha Admin')
    return {'demo': demo, 'boss': boss, 'boss_login': login_as(['admin'], boss), 'hr': login_as(['hr']), 'hr2': login_as(['hr']),
            'admin2': login_as(['admin'])}


def _exit_date(employee_id: str):
    return one('SELECT exit_date FROM employee WHERE id = %s', [employee_id])['exit_date']


def test_hr_cannot_close_an_administrators_account_by_any_exit_path(t):
    hr, boss, today = t['hr'], t['boss'], npt_today().isoformat()
    # The employee form no longer sets exit dates at all (audit 04 §1): it points to the exit flow.
    r = call(hr, 'patch', f'/employees/{boss}', {'exitDate': today})
    assert r.status_code == 409 and 'recording an exit under Exits' in r.body['error']
    r = call(hr, 'post', f'/people/{boss}/career', {'kind': 'separation', 'effectiveDate': today,
                                                    'details': {'separationType': 'termination'}})
    assert r.status_code == 403
    r = call(hr, 'post', '/lifecycle/exits', {'employeeId': boss, 'kind': 'termination', 'lastWorkingDay': today})
    assert r.status_code == 403
    assert _exit_date(boss) is None
    # Another administrator may.
    r = call(t['admin2'], 'post', '/lifecycle/exits', {'employeeId': boss, 'kind': 'termination', 'lastWorkingDay': today})
    assert r.status_code == 201
    assert _exit_date(boss).isoformat() == today


def test_hr_cannot_move_an_administrators_last_working_day(t):
    day = npt_today().isoformat()
    x = call(t['admin2'], 'post', '/lifecycle/exits', {'employeeId': t['boss'], 'kind': 'termination', 'lastWorkingDay': '2026-12-31'})
    assert x.status_code == 201
    r = call(t['hr'], 'patch', f"/lifecycle/exits/{x.body['id']}", {'lastWorkingDay': day})
    assert r.status_code == 403
    assert _exit_date(t['boss']).isoformat() == '2026-12-31'


def test_with_maker_checker_on_a_separation_is_refused_when_hr_raises_it(t):
    set_safeguards(t['demo']['company_id'], maker_checker=True)
    r = call(t['hr'], 'post', f"/people/{t['boss']}/career", {'kind': 'separation', 'effectiveDate': npt_today().isoformat(),
                                                              'details': {'separationType': 'termination'}})
    assert r.status_code == 403                       # not 202: no request a second HR user could approve
    assert one('SELECT count(*)::int AS n FROM profile_change_request WHERE employee_id = %s', [t['boss']])['n'] == 0


def test_an_administrators_own_resignation_is_still_accepted_by_hr(t):
    lwd = '2026-12-31'
    r = call(t['boss_login'], 'post', '/lifecycle/exits/resign', {'proposedLastWorkingDay': lwd, 'reason': 'Moving abroad'})
    assert r.status_code == 201
    inst = str(one("SELECT id FROM workflow_instance WHERE object_type = 'resignation' AND object_id = %s", [r.body['id']])['id'])
    for who in ('hr', 'hr2'):                         # one HR user per step of the chain
        state = call(t[who], 'post', f'/workflow/{inst}/approve', {}).body.get('state')
        if state == 'approved':
            break
    assert state == 'approved'
    assert _exit_date(t['boss']).isoformat() == lwd
