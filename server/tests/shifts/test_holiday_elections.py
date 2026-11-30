"""
Optional holidays per employee (B10, audit 07 section 6 item 2): a holiday for exactly the employees who elect it,
in attendance, leave day counting, calendars and reminders; who may elect; and locked days never change.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from django.test import Client

from empora.attendance.service import recompute_day
from empora.db.models import AuditLog, Holiday, HolidayElection
from empora.leave.service import get_employee_lite, working_days_between
from empora.notifications.service import missing_punch
from tests.support.sql import execute
from tests.web.factories import bearer

TODAY = datetime(2026, 11, 16, 6, 0, tzinfo=timezone.utc)      # 11:45 in Nepal on Kartik 30, 2083 (a Monday)
WEDNESDAY = '2026-11-18'


@pytest.fixture
def api(demo, login_as):
    def make(roles, employee_id=None):
        login = login_as(roles, employee_id)
        c, h = Client(), bearer(login.token)

        def call(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return c.get(url, query, **h)
            return getattr(c, method)(url, json.dumps(body if body is not None else {}), content_type='application/json', **h)
        return call
    return make


@pytest.fixture
def today(monkeypatch):
    from empora.core import clock
    monkeypatch.setattr(clock, 'now', lambda: TODAY)


@pytest.fixture
def festival(demo):
    return Holiday.objects.create(company_id=demo['company_id'], local_date=WEDNESDAY, name_en='Community festival', optional=True)


def _status(emp, d=WEDNESDAY):
    return recompute_day(emp, d).day.status


def test_an_optional_holiday_is_a_holiday_only_for_those_who_take_it(api, demo, today, festival):
    sita, hid = api(['employee'], demo['sita']), str(festival.id)
    assert _status(demo['sita']) != 'Holiday' and _status(demo['ram']) != 'Holiday'
    mine = sita('get', '/holiday-elections').json()
    assert (mine['employeeId'], mine['from'], mine['to']) == (demo['sita'], '2026-11-16', '2027-11-16')
    row = next(h for h in mine['holidays'] if h['holidayId'] == hid)
    assert (row['elected'], row['canChange'], row['reason'], row['bsDate']) == (False, True, None, '2083-08-02')
    r = sita('post', '/holiday-elections', {'holidayId': hid})
    assert r.status_code == 201 and r.json()['recomputeQueued'] == 1
    assert _status(demo['sita']) == 'Holiday' and _status(demo['ram']) != 'Holiday'
    log = AuditLog.objects.get(table_name='holiday_election', action='create', row_id=r.json()['id'])
    assert log.after == {'employeeId': demo['sita'], 'holidayId': hid, 'localDate': WEDNESDAY, 'nameEn': 'Community festival'}
    # The same rule counts leave days, fills calendars and skips reminders.
    working, off = working_days_between(get_employee_lite(demo['sita']), '2026-11-16', '2026-11-20')
    assert (len(working), off) == (4, [WEDNESDAY])
    assert len(working_days_between(get_employee_lite(demo['ram']), '2026-11-16', '2026-11-20')[0]) == 5
    cal = sita('get', '/calendar', **{'from': WEDNESDAY, 'to': WEDNESDAY, 'employeeId': demo['sita']}).json()['days'][0]
    assert [(h['name_en'], h['applies'], h['elected']) for h in cal['holidays']] == [('Community festival', True, True)]
    ram_cal = api(['hr'])('get', '/calendar', **{'from': WEDNESDAY, 'to': WEDNESDAY, 'employeeId': demo['ram']}).json()
    assert [(h['applies'], h['elected']) for h in ram_cal['days'][0]['holidays']] == [(False, False)]
    assert {e.emp_code for e in missing_punch(demo['company_id'], WEDNESDAY)} == {'E002'}
    assert sita('post', '/holiday-elections', {'holidayId': hid}).status_code == 409
    # Withdrawn, the day is a working day again; the election is kept.
    eid = sita('get', '/holiday-elections').json()['holidays'][0]['electionId']
    assert sita('delete', f'/holiday-elections/{eid}').json() == {'ok': True, 'recomputeQueued': 1}
    assert _status(demo['sita']) != 'Holiday'
    assert HolidayElection.objects.get(pk=eid).withdrawn_at is not None
    assert sita('delete', f'/holiday-elections/{eid}').status_code == 404


def test_who_may_elect_and_when(api, demo, today, festival):
    hid = str(festival.id)
    past = Holiday.objects.create(company_id=demo['company_id'], local_date='2026-11-10', name_en='Past festival', optional=True)
    everyone = Holiday.objects.create(company_id=demo['company_id'], local_date='2026-11-19', name_en='For everyone')
    women = Holiday.objects.create(company_id=demo['company_id'], local_date='2026-11-20', name_en='Women only',
                                   gender_scope='female', optional=True)
    sita, ram, hr = api(['employee'], demo['sita']), api(['employee'], demo['ram']), api(['hr'])
    r = sita('post', '/holiday-elections', {'holidayId': str(past.id)})
    assert r.status_code == 409 and r.json() == {'error': 'The day has passed; ask HR to record it.'}
    assert hr('post', '/holiday-elections', {'holidayId': str(past.id), 'employeeId': demo['sita']}).status_code == 201
    r = sita('post', '/holiday-elections', {'holidayId': str(everyone.id)})
    assert r.status_code == 400 and 'only an optional holiday' in r.json()['error']
    r = ram('post', '/holiday-elections', {'holidayId': str(women.id)})
    assert r.status_code == 400 and 'not for this employee' in r.json()['error']
    assert str(women.id) not in [h['holidayId'] for h in ram('get', '/holiday-elections').json()['holidays']]
    # An employee acts only for themselves; HR for anyone.
    assert ram('post', '/holiday-elections', {'holidayId': hid, 'employeeId': demo['sita']}).status_code == 403
    assert ram('get', '/holiday-elections', employeeId=demo['sita']).status_code == 403
    assert hr('post', '/holiday-elections', {'holidayId': hid, 'employeeId': demo['ram']}).status_code == 201
    listed = hr('get', f'/holidays/{hid}/elections').json()
    assert [e['empCode'] for e in listed['elections']] == ['E002']
    assert ram('get', f'/holidays/{hid}/elections').status_code == 403
    assert hr('post', '/holiday-elections', {'holidayId': hid}).status_code == 400      # HR account without employee


def test_nobody_changes_an_election_on_a_locked_day(api, demo, today, festival):
    hr, hid = api(['hr']), str(festival.id)
    r = hr('post', '/holiday-elections', {'holidayId': hid, 'employeeId': demo['sita']})
    assert _status(demo['sita']) == 'Holiday'
    execute("UPDATE attendance_day SET locked_at = now() WHERE employee_id = %s AND local_date = %s", [demo['sita'], WEDNESDAY])
    w = hr('delete', f"/holiday-elections/{r.json()['id']}")
    assert w.status_code == 409 and w.json() == {'error': 'Attendance for this day is locked by payroll.'}
    assert hr('post', '/holiday-elections', {'holidayId': hid, 'employeeId': demo['ram']}).status_code == 201   # not locked
    opts = api(['employee'], demo['sita'])('get', '/holiday-elections').json()['holidays']
    assert [(h['elected'], h['canChange']) for h in opts if h['holidayId'] == hid] == [(True, False)]
