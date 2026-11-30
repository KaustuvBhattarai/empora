"""AT-7: daily attendance parity (RigoHR Daily Attendance). The demo GEN shift is 10:00-18:00 with 15 min grace; Sita
(E001, PIN 1) and Ram (E002, PIN 2) are on it at the head office."""
from __future__ import annotations

import json

import pytest

from engines.attendance import local_date_of, local_time_ms
from empora.attendance import api
from empora.attendance.repo import from_ms
from empora.attendance.service import recompute_day
from empora.reports import service as reports
from tests.core.punches import DEVICE, insert_punch
from tests.support.sql import execute, one

D = '2026-09-21'  # a Monday


@pytest.fixture
def hr(login_as):
    return login_as(['hr']).user


def _punch(employee_id, hhmm, *, source='zkteco', raw=None, supersedes=None, key='x'):
    at = local_time_ms(D, hhmm)
    r = one("""INSERT INTO punch_event (device_id, device_sn, vendor, device_user_pin, employee_id, punched_at, device_local_time,
                 local_date, direction, verify_mode, source, idempotency_key, raw, supersedes_id)
               VALUES (%s, 'DEMO-01', 'zkteco', '1', %s, %s, %s, %s, 'unknown', 'fingerprint', %s, %s, %s::jsonb, %s)
               RETURNING id""",
            [DEVICE, employee_id, from_ms(at), f'{D} {hhmm}:00', local_date_of(at), source, f'{key}-{employee_id}-{hhmm}-{source}',
             json.dumps(raw) if raw is not None else None, supersedes])
    return str(r['id'])


def _rows(hr, **q):
    return {r['emp_code']: r for r in api.today(hr, {'date': D, **q})['rows']}


def test_a_day_shows_shift_office_time_early_in_late_out_and_where_punches_came_from(demo, hr):
    _punch(demo['sita'], '09:20')                                                   # 40 min before 10:00
    _punch(demo['sita'], '18:45', source='mobile', raw={'ip': '10.0.0.7', 'reason': 'Stock count'})
    recompute_day(demo['sita'], D)
    sita = _rows(hr)['E001']
    assert (sita['shift_code'], sita['office_time'], sita['day_type']) == ('GEN', '10:00–18:00', 'working')
    assert (sita['early_in_min'], sita['late_out_min'], sita['late_min']) == (40, 45, 0)
    assert (sita['in_source'], sita['out_source']) == ('device', 'mobile')
    assert (sita['out_place'], sita['out_note']) == ('10.0.0.7', 'Stock count')
    assert sita['sources'] == ['device', 'mobile']
    ram = _rows(hr)['E002']
    assert ram['shift_code'] is None and ram['early_in_min'] == 0 and ram['sources'] == []


def test_branch_and_department_filters_give_the_same_people_as_the_daily_report(demo, hr):
    cid = demo['company_id']
    pkr = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [cid])['id'])
    eng = str(one("""INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'ENG', 'Engineering')
                     RETURNING id""", [cid])['id'])
    web = str(one("""INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'team', 'WEB', 'Web', %s)
                     RETURNING id""", [cid, eng])['id'])
    execute("UPDATE employee_assignment SET valid = daterange(lower(valid), '2026-09-15') WHERE employee_id = %s", [demo['ram']])
    execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, org_unit_id, employment_type)
               VALUES (%s, daterange('2026-09-15', NULL), %s, %s, 'regular')""", [demo['ram'], pkr, web])
    for q in ({'branchId': pkr}, {'orgUnitId': eng}, {'branchId': demo['branch_id']}):
        today = sorted(_rows(hr, **q))
        daily = sorted(r['emp_code'] for r in reports.attendance_report(hr, 'daily', {'date': D, **q}).rows)
        assert today == daily
    assert sorted(_rows(hr, branchId=pkr)) == ['E002'] and _rows(hr, branchId=pkr)['E002']['branch'] == 'Pokhara'
    assert _rows(hr, orgUnitId=eng)['E002']['department'] == 'Web'
    assert sorted(_rows(hr, employeeId=demo['sita'])) == ['E001']


def test_source_and_status_filters(demo, hr):
    insert_punch(demo['sita'], D, '10:00')
    _punch(demo['ram'], '10:05', source='manual', raw={'reason': 'Forgot to punch'})
    recompute_day(demo['sita'], D)
    recompute_day(demo['ram'], D)
    assert sorted(_rows(hr, source='device')) == ['E001']
    assert sorted(_rows(hr, source='time_request')) == ['E002']
    assert _rows(hr, source='time_request')['E002']['in_note'] == 'Forgot to punch'
    assert _rows(hr, source='mobile') == {}
    assert sorted(_rows(hr, status='Incomplete')) == ['E001', 'E002']
    assert _rows(hr, status='Present') == {}


def test_off_site_lists_days_with_an_outside_location_punch(demo, hr):
    _punch(demo['sita'], '10:00', source='mobile', raw={'inside': False, 'flags': ['OutsideLocation'], 'reason': 'At the depot'})
    _punch(demo['ram'], '10:00', source='mobile', raw={'inside': True, 'flags': []})
    rows = _rows(hr)
    assert (rows['E001']['off_site'], rows['E001']['on_site']) == (True, False)
    assert (rows['E002']['off_site'], rows['E002']['on_site']) == (False, True)
    punches = api.punches(hr, {'employeeId': demo['sita'], 'from': D, 'to': D})
    assert [(p['source_group'], p['off_site'], p['note']) for p in punches] == [('mobile', True, 'At the depot')]


def test_the_day_drawer_lists_replaced_punches(demo, hr):
    first = _punch(demo['sita'], '10:40')
    _punch(demo['sita'], '10:00', source='regularisation', supersedes=first, key='fix')
    punches = api.punches(hr, {'employeeId': demo['sita'], 'from': D, 'to': D})
    by_id = {str(p['id']): p for p in punches}
    assert by_id[first]['superseded'] is True
    fix = next(p for p in punches if str(p['id']) != first)
    assert (fix['superseded'], fix['source_group'], str(fix['supersedes_id'])) == (False, 'time_request', first)
    assert 'raw' not in fix


def test_leave_and_day_type_are_named(demo, hr):
    lt = one("SELECT id FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1", [demo['company_id']])['id']
    name = one('SELECT name_en FROM leave_type WHERE id = %s', [lt])['name_en']
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, status, reason)
               VALUES (%s, %s, %s, %s, 1, 'approved', 'x')""", [demo['sita'], lt, D, D])
    recompute_day(demo['sita'], D)
    sita = _rows(hr)['E001']
    assert sita['leave_type'] == name and sita['status'] == 'OnLeave' and sita['day_type'] == 'working'
    recompute_day(demo['ram'], '2026-09-19')                                      # a Saturday, the weekly off
    assert api.today(hr, {'date': '2026-09-19'})['rows'][1]['day_type'] == 'weekly_off'
