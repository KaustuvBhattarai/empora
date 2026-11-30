"""AT-12: office time versions (RigoHR Office Time "Starting from"), shift type, default shift and archive. The demo GEN
shift is 10:00-18:00 with 15 min grace; Sita and Ram are on it from 2026-01-01."""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from django.test import Client

from empora.attendance import api as attendance_api
from empora.core.clock import npt_today
from empora.db.models import RecomputeQueue, ShiftAssignment, ShiftVersion
from empora.employees.service import create_employee
from empora.shifts import versions
from empora.worker import registry
from tests.core.punches import insert_punch
from tests.support.sql import execute, one
from tests.web.factories import bearer


@pytest.fixture
def hr_user(login_as):
    return login_as(['hr']).user


@pytest.fixture
def call(demo, login_as):
    client, headers = Client(), bearer(login_as(['hr']).token)

    def go(method, path, body=None, **query):
        url = f'/api/v1/shifts{path}'
        if method == 'get':
            return client.get(url, query, **headers)
        return getattr(client, method)(url, json.dumps(body or {}), content_type='application/json', **headers)
    return go


def _day(user, emp, d):
    return attendance_api.recompute(user, {'employeeId': emp, 'localDate': d})['day']


def test_new_hours_mid_month_leave_the_earlier_days_as_they_were(call, demo, hr_user):
    # Mon 14 and Wed 16 Sep 2026, punched 10:00-18:00; new hours 09:00-17:00 from the 15th.
    for d in ('2026-09-14', '2026-09-16'):
        insert_punch(demo['sita'], d, '10:00')
        insert_punch(demo['sita'], d, '18:00')
    before = _day(hr_user, demo['sita'], '2026-09-14')
    assert before['lateMin'] == 0
    RecomputeQueue.objects.all().delete()
    r = call('post', f"/{demo['shift_id']}/versions", {'from': '2026-09-15', 'start': '09:00', 'end': '17:00'})
    assert r.status_code == 201, r.content
    out = r.json()
    days = (npt_today() - date(2026, 9, 15)).days + 1
    assert out['recalculated'] == 2 * days and out['locked'] == 0 and out['version']['from'] == '2026-09-15'
    queued = {d.isoformat() for d in RecomputeQueue.objects.filter(employee_id=demo['sita']).values_list('local_date', flat=True)}
    assert min(queued) == '2026-09-15' and '2026-09-14' not in queued

    # The 14th keeps the old hours (and its inputs hash); the 16th is measured with the new ones.
    again = _day(hr_user, demo['sita'], '2026-09-14')
    assert again['lateMin'] == 0 and again['inputsHash'] == before['inputsHash']
    after = _day(hr_user, demo['sita'], '2026-09-16')
    assert after['lateMin'] == 45  # 10:00 against 09:00 + 15 min grace

    # The history lists both versions; the shift row shows the hours in force today.
    hist = call('get', f"/{demo['shift_id']}/versions").json()['versions']
    assert [(v['from'], v['to'], v['start_time'], v['end_time']) for v in hist] == [
        (None, '2026-09-14', '10:00', '18:00'), ('2026-09-15', None, '09:00', '17:00')]
    assert [v['current'] for v in hist] == [False, True]
    assert call('get', f"/{demo['shift_id']}").json()['shift']['start'] == '09:00:00'


def test_locked_days_are_left_and_counted(call, demo):
    frm = npt_today() - timedelta(days=3)
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, locked_at)
               VALUES (%s, %s, 1, 'Present', 'h', now())""", [demo['sita'], frm + timedelta(days=1)])
    out = call('patch', f"/{demo['shift_id']}", {'graceInMin': 5, 'from': frm.isoformat()}).json()
    assert (out['recalculated'], out['locked']) == (2 * 4 - 1, 1)
    assert not RecomputeQueue.objects.filter(employee_id=demo['sita'], local_date=frm + timedelta(days=1)).exists()


def test_future_hours_wait_for_their_date(call, demo):
    later = npt_today() + timedelta(days=10)
    out = call('patch', f"/{demo['shift_id']}", {'start': '09:30', 'end': '17:30', 'from': later.isoformat()}).json()
    assert out['recalculated'] == 0 and out['version']['from'] == later.isoformat()
    assert call('get', f"/{demo['shift_id']}").json()['shift']['start'] == '10:00:00'
    # The daily job hands the row over on the day.
    assert 'shiftHours' in {j.name for j in registry.daily_jobs()}
    assert versions.sync_all(later) == 1
    assert one('SELECT start_time::text AS s FROM shift WHERE id = %s', [demo['shift_id']])['s'] == '09:30:00'


def test_a_change_between_two_versions_runs_up_to_the_next_one(call, demo):
    call('patch', f"/{demo['shift_id']}", {'graceInMin': 20, 'from': '2026-10-01'})
    call('patch', f"/{demo['shift_id']}", {'graceInMin': 5, 'from': '2026-09-20'})
    hist = call('get', f"/{demo['shift_id']}/versions").json()['versions']
    assert [(v['from'], v['to'], v['grace_in_min']) for v in hist] == [
        (None, '2026-09-19', 15), ('2026-09-20', '2026-09-30', 5), ('2026-10-01', None, 20)]
    # The same date again replaces that version instead of adding one.
    call('patch', f"/{demo['shift_id']}", {'graceInMin': 7, 'from': '2026-09-20'})
    assert ShiftVersion.objects.filter(shift_id=demo['shift_id']).count() == 3


def test_renaming_or_resending_the_same_hours_makes_no_version(call, demo):
    out = call('patch', f"/{demo['shift_id']}", {'nameEn': 'Regular', 'start': '10:00', 'end': '18:00', 'graceInMin': 15}).json()
    assert out['version'] is None and out['recalculated'] == 0
    assert not ShiftVersion.objects.filter(shift_id=demo['shift_id']).exists()
    hist = call('get', f"/{demo['shift_id']}/versions").json()['versions']
    assert len(hist) == 1 and hist[0]['from'] is None and hist[0]['current'] is True


def test_versions_need_a_date_and_a_change(call, demo):
    assert call('post', f"/{demo['shift_id']}/versions", {'start': '09:00'}).status_code == 400
    assert call('post', f"/{demo['shift_id']}/versions", {'from': '2026-10-01'}).status_code == 400
    assert call('post', f"/{demo['shift_id']}/versions", {'from': '2026-10-01', 'halfDayCutoff': '19:00'}).status_code == 400


def test_shift_type_follows_the_hours(call, demo):
    night = call('post', '', {'code': 'NIGHT', 'nameEn': 'Night Shift', 'start': '22:00', 'end': '06:00'}).json()['id']
    assert call('get', f'/{night}').json()['shift']['kind'] == 'overnight'
    assert call('patch', f'/{night}', {'kind': 'regular'}).status_code == 400
    assert call('patch', f'/{night}', {'kind': 'flexi'}).status_code == 200
    assert call('get', f'/{night}').json()['shift']['kind'] == 'flexi'
    assert call('post', '', {'code': 'BAD', 'nameEn': 'Bad', 'start': '09:00', 'end': '17:00', 'kind': 'overnight'}).status_code == 400
    assert call('get', f"/{demo['shift_id']}").json()['shift']['kind'] == 'regular'
    # The whole sheet sent back with night hours from a later date: the type is checked against those hours.
    later = (npt_today() + timedelta(days=5)).isoformat()
    r = call('patch', f"/{demo['shift_id']}", {'start': '22:00', 'end': '06:00', 'kind': 'overnight', 'from': later})
    assert r.status_code == 200, r.content
    assert call('get', f"/{demo['shift_id']}").json()['shift']['kind'] == 'overnight'


def test_archive_hides_the_shift_and_keeps_it_on_old_days(call, demo, hr_user):
    spare = call('post', '', {'code': 'SPARE', 'nameEn': 'Spare', 'start': '09:00', 'end': '17:00'}).json()['id']
    # Someone on it from a past date to yesterday only: their old days keep it.
    yesterday = npt_today() - timedelta(days=1)
    call('post', '/assign', {'employeeId': demo['ram'], 'shiftId': spare, 'from': (yesterday - timedelta(days=2)).isoformat()})
    blocked = call('patch', f'/{spare}', {'archived': True})
    assert blocked.status_code == 409 and 'from today on' in blocked.json()['error']
    call('post', '/assign', {'employeeId': demo['ram'], 'shiftId': demo['shift_id'], 'from': npt_today().isoformat()})
    assert call('patch', f'/{spare}', {'archived': True}).status_code == 200

    assert spare not in [s['id'] for s in call('get', '').json()['shifts']]
    listed = {s['id']: s for s in call('get', '', archived='true').json()['shifts']}
    assert listed[spare]['archived_at'] is not None
    refused = call('post', '/assign', {'employeeId': demo['sita'], 'shiftId': spare, 'from': npt_today().isoformat()})
    assert refused.status_code == 409 and 'archived' in refused.json()['error']
    assert ShiftAssignment.objects.filter(employee_id=demo['ram'], shift_id=spare).exists()
    assert _day(hr_user, demo['ram'], yesterday.isoformat())['shiftCode'] == 'SPARE'
    # Restoring brings it back.
    assert call('patch', f'/{spare}', {'archived': False}).status_code == 200
    assert spare in [s['id'] for s in call('get', '').json()['shifts']]


def test_default_shift_goes_to_new_employees_from_their_join_date(call, demo, hr_user):
    regular = call('post', '', {'code': 'REG', 'nameEn': 'Regular', 'start': '09:30', 'end': '17:30', 'halfDayCutoff': '13:00',
                                'isDefault': True}).json()['id']
    other = call('post', '', {'code': 'OTHER', 'nameEn': 'Other', 'start': '09:00', 'end': '17:00'}).json()['id']
    assert call('patch', f'/{other}', {'isDefault': True}).status_code == 200
    rows = {s['id']: s['is_default'] for s in call('get', '').json()['shifts']}
    assert rows[other] is True and rows[regular] is False                 # one default per company
    assert call('patch', f'/{regular}', {'isDefault': True}).status_code == 200
    blocked = call('patch', f'/{regular}', {'archived': True})
    assert blocked.status_code == 409 and 'default' in blocked.json()['error']

    # Adding someone needs gender and date of birth (CH-2).
    emp = create_employee(hr_user, {'empCode': 'E900', 'nameEn': 'Hari Rai', 'joinDate': '2026-11-01', 'gender': 'male',
                                    'dob': '1990-05-01'})
    a = ShiftAssignment.objects.get(employee_id=emp)
    assert str(a.shift_id) == regular and a.valid.lower.isoformat() == '2026-11-01'
    chosen = create_employee(hr_user, {'empCode': 'E901', 'nameEn': 'Gita Rai', 'joinDate': '2026-11-01', 'shiftId': other,
                                       'gender': 'female', 'dob': '1992-03-01'})
    assert str(ShiftAssignment.objects.get(employee_id=chosen).shift_id) == other
