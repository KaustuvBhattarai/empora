"""Per-employee attendance rules (AT-10), as Rigo's Attendance Permission and Rules: the page and its tabs, one person's
rules, the CSV import with Rigo's column names (and Device ID), the check-in channels, forced geofencing and Save
Location at punch time, Field Check In on a field visit, and Skip in Att Report."""
from __future__ import annotations

import pytest

from empora.attendance_tools.rules import effective, no_late_reminder_ids
from empora.db.models import AttendanceChangeRequest, AuditLog, BranchDeviceUser, EmployeeAttendanceRule, WorkflowInstance
from tests.punch.api import get, post, punch, put
from tests.support.sql import execute

HQ = "INSERT INTO location (company_id, name, lat, lng, radius_m) VALUES (%s, 'Head office', 27.7172, 85.3240, 150)"
INSIDE = {'lat': 27.7173, 'lng': 85.3241, 'accuracyM': 20}
OUTSIDE = {'lat': 27.80, 'lng': 85.40, 'accuracyM': 20}


@pytest.fixture
def w(demo, login_as):
    return {'hr': login_as(['hr']).token, 'sita': login_as(['employee'], demo['sita']).token, 'login': login_as}


def test_the_rules_page_tabs_and_one_persons_rules(demo, w):
    hr = w['hr']
    assert get(w['sita'], '/attendance-tools/rules').status == 403
    page = get(hr, '/attendance-tools/rules').body
    assert [r['empCode'] for r in page['rows']] == ['E001', 'E002']
    sita = page['rows'][0]
    # Nobody has a row yet: every channel follows the company (allowed), every switch is off, no own grace.
    assert sita['rule']['webClockIn'] is None and sita['effective']['webClockIn'] is True
    assert sita['rule']['attendanceMode'] == 'auto' and sita['rule']['dayGraceInMin'] is None
    assert page['counts'] == {'all': 2, 'web': 2, 'mobile': 2, 'field': 2, 'noLateEmail': 0, 'skipInReport': 0,
                              'geofence': 0, 'noAbsentDeduction': 0, 'skipPenalty': 0}

    # The factory worker of HKU: no web or field check-in, Skip Penalty, Skip in Att Report, own grace.
    rule = {'attendanceMode': 'manual', 'webClockIn': False, 'mobileClockIn': True, 'fieldClockIn': False,
            'forceGeofence': True, 'saveLocation': True, 'noLateReminder': True, 'skipInReports': True,
            'noAbsentDeduction': True, 'skipLatePenalty': True, 'dayGraceInMin': 30, 'dayGraceOutMin': None,
            'monthGraceInMin': 90, 'monthGraceOutMin': None}
    r = put(hr, f"/attendance-tools/rules/{demo['sita']}", rule)
    assert r.status == 200, r.body
    assert r.body['row']['rule'] == {**rule, 'otPolicy': None}              # no Auto OT Rule: the company's (AT-23)
    assert AuditLog.objects.filter(action='update', table_name='employee_attendance_rule', row_id=demo['sita']).count() == 1
    assert put(hr, f"/attendance-tools/rules/{demo['sita']}", rule).status == 200          # no change: no audit row
    assert AuditLog.objects.filter(action='update', table_name='employee_attendance_rule', row_id=demo['sita']).count() == 1
    assert put(hr, f"/attendance-tools/rules/{demo['sita']}", {**rule, 'dayGraceInMin': 241}).status == 400

    page = get(hr, '/attendance-tools/rules').body
    assert page['counts'] == {'all': 2, 'web': 1, 'mobile': 2, 'field': 1, 'noLateEmail': 1, 'skipInReport': 1,
                              'geofence': 1, 'noAbsentDeduction': 1, 'skipPenalty': 1}
    assert [x['empCode'] for x in get(hr, '/attendance-tools/rules', {'tab': 'skipPenalty'}).body['rows']] == ['E001']
    assert [x['empCode'] for x in get(hr, '/attendance-tools/rules', {'tab': 'web'}).body['rows']] == ['E002']
    assert [x['empCode'] for x in get(hr, '/attendance-tools/rules', {'q': 'ram'}).body['rows']] == ['E002']
    assert get(hr, f"/attendance-tools/rules/{demo['sita']}").body['row']['rule']['monthGraceInMin'] == 90
    assert no_late_reminder_ids(demo['company_id']) == {demo['sita']}
    assert effective(demo['company_id'], demo['ram'])['webClockIn'] is True

    # Never your own.
    ram_hr = w['login'](['hr'], demo['ram']).token
    assert put(ram_hr, f"/attendance-tools/rules/{demo['ram']}", rule).status == 403
    assert get(hr, '/attendance-tools/rules/not-a-uuid').status in (400, 404)


def test_check_in_channels_geofence_and_save_location(demo, w):
    hr, sita = w['hr'], w['sita']
    execute(HQ, [demo['company_id']])
    put(hr, f"/attendance-tools/rules/{demo['sita']}", {'webClockIn': False})
    r = punch(sita, {**INSIDE, 'source': 'web'})
    assert r.status == 403 and r.body['details'] == {'code': 'channel_off', 'channel': 'web'}
    assert r.body['error'] == 'Clocking in from a browser is off for you. Use the Empora app on your phone, or ask HR.'
    assert punch(sita, {**INSIDE, 'source': 'mobile'}).status == 201

    # Save Location: the position is needed.
    put(hr, f"/attendance-tools/rules/{demo['sita']}", {'saveLocation': True})
    r = punch(sita, {'source': 'mobile', 'direction': 'out'})
    assert r.status == 400 and r.body['details'] == {'code': 'location_required'}

    # Geofencing forced for the person: outside is refused even for field staff, though the company only warns.
    execute('UPDATE employee SET field_work = true WHERE id = %s', [demo['sita']])
    put(hr, f"/attendance-tools/rules/{demo['sita']}", {'forceGeofence': True})
    r = punch(sita, {**OUTSIDE, 'source': 'mobile', 'direction': 'out', 'reason': 'client visit'})
    assert r.status == 400 and r.body['details'] == {'code': 'outside_location'}
    put(hr, f"/attendance-tools/rules/{demo['sita']}", {})
    ok = punch(sita, {**OUTSIDE, 'source': 'mobile', 'direction': 'out'})
    assert ok.status == 201 and 'Field' in ok.body['flags']


def test_field_check_in_off_starts_the_visit_without_clocking_in(demo, w):
    execute('UPDATE employee SET field_work = true WHERE id = %s', [demo['sita']])
    put(w['hr'], f"/attendance-tools/rules/{demo['sita']}", {'fieldClockIn': False})
    r = post(w['sita'], '/field/visits/start', {'place': 'Client A'})
    assert r.status == 201 and r.body['clockedIn'] is False
    assert r.body['clockInRefused']['code'] == 'channel_off'


def test_skip_in_att_report(demo, w):
    hr = w['hr']
    put(hr, f"/attendance-tools/rules/{demo['ram']}", {'skipInReports': True})
    daily = get(hr, '/reports/daily', {'date': '2026-11-02'})
    assert daily.status == 200 and [r['emp_code'] for r in daily.body['rows']] == ['E001']
    late = get(hr, '/reports/late-early', {'from': '2026-11-01', 'to': '2026-11-10'})
    assert late.status == 200 and all(r['emp_code'] != 'E002' for r in late.body['rows'])


RIGO = ('EID,Employee Name,Device ID,ATT Mode,Web Check In,Mobile Check In,Field Check In,Geofencing,Save Location,'
        'No Late E-Mail,Skip in Att Report,No Absent Deduction,Skip Penalty,Day Grace In,Day Grace Out,Month Grace In,'
        'Month Grace Out\n')


def test_rules_import_with_rigo_columns_and_device_id(demo, w):
    hr = w['hr']
    t = get(hr, '/attendance-tools/rules/template')
    assert t.status == 200 and t.text.lstrip('﻿').startswith(RIGO.strip())
    csv = (RIGO + 'E001,Sita Sharma,501,Auto,Off,On,Off,Off,Off,Off,Off,Off,On,15,-,45,-\n'
           'E002,Ram Thapa,,Manual,On,Yes,-,Off,On,,,,,,,,\n'
           'E999,Nobody,,Auto,On,On,On,Off,Off,Off,Off,Off,Off,,,,\n')
    c = post(hr, '/attendance-tools/rules/check', {'csv': csv})
    assert c.status == 200, c.body
    assert (c.body['valid'], c.body['invalid'], c.body['changes']) == (2, 1, 2)
    assert c.body['rows'][2]['errors'] == ['no active employee with EID E999']
    assert c.body['rows'][0]['rule']['skipLatePenalty'] is True and c.body['rows'][0]['rule']['dayGraceOutMin'] is None
    assert c.body['rows'][0]['devicePin']['pin'] == '501'
    bad = post(hr, '/attendance-tools/rules/import', {'csv': csv, 'reason': 'copied from Rigo'})
    assert bad.status == 400 and bad.body['details']['rows'][0]['line'] == 4

    ok = post(hr, '/attendance-tools/rules/import', {'csv': '\n'.join(csv.splitlines()[:3]), 'reason': 'copied from Rigo'})
    assert ok.status == 200, ok.body
    assert (ok.body['rows'], ok.body['updated'], ok.body['devicePins']) == (2, 2, 1)
    sita = EmployeeAttendanceRule.objects.get(employee_id=demo['sita'])
    assert (sita.web_clock_in, sita.mobile_clock_in, sita.skip_late_penalty, sita.day_grace_in_min, sita.month_grace_in_min) == \
        (False, True, True, 15, 45)
    ram = EmployeeAttendanceRule.objects.get(employee_id=demo['ram'])
    assert (ram.attendance_mode, ram.field_clock_in, ram.save_location) == ('manual', None, True)
    assert BranchDeviceUser.objects.get(employee_id=demo['sita']).device_user_pin == '501'
    # The same number for someone else at that branch is refused; a file with only some columns changes only those.
    again = post(hr, '/attendance-tools/rules/check', {'csv': 'EID,Device ID,Skip Penalty\nE002,501,On\n'})
    assert again.body['rows'][0]['errors'] == ['Device ID 501 is used at this branch by E001; end that first']
    only = post(hr, '/attendance-tools/rules/import', {'csv': 'EID,Skip Penalty\nE002,On\n', 'reason': 'factory staff'})
    assert only.status == 200 and only.body['updated'] == 1
    ram = EmployeeAttendanceRule.objects.get(employee_id=demo['ram'])
    assert (ram.skip_late_penalty, ram.attendance_mode, ram.save_location) == (True, 'manual', True)
    nothing = post(hr, '/attendance-tools/rules/import', {'csv': 'EID,Skip Penalty\nE002,On\n', 'reason': 'factory staff'})
    assert nothing.status == 400
    assert post(hr, '/attendance-tools/rules/check', {'csv': 'Name,Skip Penalty\nx,On\n'}).body['errors'] == \
        ['The file needs an EID column (the employee code).']


def test_a_rules_import_past_the_limits_waits_for_a_second_hr_user(demo, w):
    admin = w['login'](['admin']).token
    p = get(admin, '/attendance-tools/policy').body['policy']
    assert put(admin, '/attendance-tools/policy', {**p, 'secondApproval': {**p['secondApproval'], 'rows': 1},
                                                   'reason': 'tightened for the test run'}).status == 200
    hr = w['hr']
    checker = w['login'](['hr']).token
    csv = 'EID,Skip Penalty\nE001,On\nE002,On\n'
    held = post(hr, '/attendance-tools/rules/import', {'csv': csv, 'reason': 'factory staff from Rigo'})
    assert held.status == 202 and held.body['pending'] is True, held.body
    assert not EmployeeAttendanceRule.objects.filter(skip_late_penalty=True).exists()
    req = AttendanceChangeRequest.objects.get(pk=held.body['requestId'])
    assert req.kind == 'rules_import'
    inst = WorkflowInstance.objects.get(object_type='attendance_change_request', object_id=req.id)
    ok = post(checker, f'/workflow/{inst.id}/approve', {})
    assert ok.status == 200 and ok.body['state'] == 'approved', ok.body
    assert EmployeeAttendanceRule.objects.filter(skip_late_penalty=True).count() == 2
    req.refresh_from_db()
    assert req.status == 'approved' and req.result['updated'] == 2
