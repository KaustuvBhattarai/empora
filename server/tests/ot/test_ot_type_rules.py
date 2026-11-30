"""The rest of Rigo's Overtime Types form and the Automatic Overtime Rules (PS-18): Calculation (a fixed rate per hour),
Constraints (minutes a day, minutes not counted after the office end, leave days) and Eligibility (levels, positions,
worker categories); an automatic rule makes a day's work after N hours overtime of its type, only while the company's
Automatic Overtime switch is on (off by default)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from empora.attendance.service import recompute_day
from empora.core.clock import npt_today
from empora.db.models import AuditLog, LeaveRequest, LeaveType, OtAutoRule, OtRequest, OtSlip
from tests.punch.api import get, post, put
from tests.support.sql import execute

DAY = (npt_today() - timedelta(days=1)).isoformat()
MONDAY = date(2026, 9, 21)          # a working day of the demo shift (GEN 10:00-18:00)
TUESDAY = date(2026, 9, 22)


@pytest.fixture
def s(demo, login_as):
    company = demo['company_id']
    execute('UPDATE employee SET ot_eligible = true WHERE company_id = %s', [company])
    execute("UPDATE employee SET job_level = 'Worker' WHERE id = %s", [demo['ram']])
    execute("UPDATE employee SET job_level = 'Officer' WHERE id = %s", [demo['sita']])
    execute("""INSERT INTO salary_component (company_id, code, type, name_en, taxable, active)
               VALUES (%s, 'CASUAL_OT', 'earning', 'Casual overtime pay', true, true)""", [company])
    return {'hr': login_as(['hr']).token, 'sita': login_as(['employee'], demo['sita']).token,
            'ram': login_as(['employee'], demo['ram']).token}


def casual(hr, **more):
    body = {'name': 'Casual worker', 'componentCode': 'CASUAL_OT', 'rateMethod': 'fixed', 'fixedRate': 150,
            'eligibleLevels': ['Worker'], 'minDayMin': 60, 'maxDayMin': 180, **more}
    r = post(hr, '/ot/types', body)
    assert r.status == 201, r.body
    return r.body['id']


def test_calculation_eligibility_and_minutes_a_day(demo, s):
    hr, sita, ram = s['hr'], s['sita'], s['ram']
    assert post(hr, '/ot/types', {'name': 'X', 'componentCode': 'CASUAL_OT', 'rateMethod': 'fixed'}).status == 400
    assert post(hr, '/ot/types', {'name': 'X', 'componentCode': 'CASUAL_OT', 'multiplier': 2, 'minDayMin': 90,
                                  'maxDayMin': 60}).status == 400
    cid = casual(hr)
    t = next(x for x in get(hr, '/ot/types').body['types'] if x['id'] == cid)
    assert (t['rateMethod'], t['fixedRate'], t['multiplier'], t['eligibleLevels'], t['minDayMin'], t['maxDayMin'],
            t['allowOnLeave']) == ('fixed', 150, None, ['Worker'], 60, 180, True)
    assert 'Worker' in get(hr, '/ot/types').body['levels']

    # Eligibility: Sita is an Officer; she is not offered the type and cannot ask for it, nor can HR assign it to her.
    assert get(sita, '/ot/types').body['types'] == []
    assert [x['id'] for x in get(ram, '/ot/types').body['types']] == [cid]
    r = post(sita, '/ot/requests', {'localDate': DAY, 'requestedMin': 120, 'otTypeId': cid})
    assert r.status == 400 and 'not eligible for Casual worker' in r.body['error']
    r = post(hr, '/ot/requests/assign', {'employeeIds': [demo['sita']], 'localDate': DAY, 'requestedMin': 120,
                                         'otTypeId': cid})
    assert 'not eligible' in r.body['results'][0]['error']
    # HR sees what a person may ask for.
    assert get(hr, '/ot/types', {'employeeId': demo['sita']}).body['types'] == []

    # Constraints: between 60 and 180 minutes a day.
    assert 'at least 60' in post(ram, '/ot/requests', {'localDate': DAY, 'requestedMin': 30, 'otTypeId': cid}).body['error']
    assert 'at most 180' in post(ram, '/ot/requests', {'localDate': DAY, 'requestedMin': 200, 'otTypeId': cid}).body['error']
    r = post(ram, '/ot/requests', {'localDate': DAY, 'requestedMin': 120, 'otTypeId': cid})
    assert r.status == 201, r.body
    # A request without a type is not held to any type's rules.
    assert OtRequest.objects.get(pk=r.body['id']).requested_min == 120


def test_minutes_after_the_office_end_and_leave_days(demo, s):
    hr = s['hr']
    tid = casual(hr, eligibleLevels=[], minDayMin=None, maxDayMin=None, excludeAfterMin=30, allowOnLeave=False)
    # 18:00 to 20:00 after a 10:00-18:00 shift: the first 30 minutes after the office end are not counted.
    r = post(hr, '/ot/requests', {'employeeId': demo['ram'], 'localDate': MONDAY.isoformat(), 'startTime': '18:00',
                                  'endTime': '20:00', 'otTypeId': tid})
    assert r.status == 201, r.body
    assert OtRequest.objects.get(pk=r.body['id']).requested_min == 90

    lt = LeaveType.objects.filter(company_id=demo['company_id']).first()
    LeaveRequest.objects.create(employee_id=demo['ram'], leave_type=lt, from_date=TUESDAY, to_date=TUESDAY,
                                days_requested=1, status='approved')
    r = post(hr, '/ot/requests/assign', {'employeeIds': [demo['ram']], 'localDate': TUESDAY.isoformat(),
                                         'requestedMin': 60, 'otTypeId': tid})
    assert 'not allowed on a leave day' in r.body['results'][0]['error']


def punch(hr, emp, day: date, time: str, direction: str):
    r = post(hr, '/punch/manual', {'employeeId': emp, 'localDate': day.isoformat(), 'time': time, 'direction': direction,
                                   'reason': 'test data'})
    assert r.status == 201, r.body


def test_automatic_rule_only_when_switched_on(demo, s):
    hr, ram = s['hr'], demo['ram']
    tid = casual(hr, eligibleLevels=[], minDayMin=None, maxDayMin=None)
    assert get(hr, '/ot/auto-rules').body == {'automaticOvertime': False, 'rules': []}
    assert get(s['ram'], '/ot/auto-rules').status == 403

    # Off (the default): ten hours on a working day without a pre-approval give no overtime.
    punch(hr, ram, MONDAY, '10:00', 'in')
    punch(hr, ram, MONDAY, '20:00', 'out')
    assert not OtSlip.objects.filter(employee_id=ram, local_date=MONDAY).exists()
    before = recompute_day(ram, MONDAY.isoformat())

    # A Festival holidays rule only: a regular day keeps its inputs hash even with the switch on.
    r = put(hr, '/ot/auto-rules', {'automaticOvertime': True, 'rules': [{'dayKind': 'festival', 'otTypeId': tid,
                                                                         'afterHours': 0}]})
    assert r.status == 200, r.body
    again = recompute_day(ram, MONDAY.isoformat())
    assert (again.version, again.day.inputs_hash) == (before.version, before.day.inputs_hash)

    # Regular days: Casual worker after 8 hours.
    r = put(hr, '/ot/auto-rules', {'automaticOvertime': True, 'rules': [
        {'dayKind': 'regular', 'otTypeId': tid, 'afterHours': 8},
        {'dayKind': 'festival', 'otTypeId': tid, 'afterHours': 0}]})
    assert r.status == 200, r.body
    assert [x['dayKind'] for x in r.body['rules']] == ['regular', 'festival']
    assert AuditLog.objects.filter(table_name='ot_auto_rule').count() == 2
    after = recompute_day(ram, MONDAY.isoformat())
    slip = OtSlip.objects.get(employee_id=ram, local_date=MONDAY)
    assert str(slip.auto_ot_type_id) == tid and slip.status == 'detected'
    worked = after.day.worked_min
    assert slip.detected_min == (worked - 480) // 15 * 15 > 0
    # The slip list shows its type.
    row = next(x for x in get(hr, '/ot/slips', {'otTypeId': tid}).body['slips'] if x['employee_id'] == ram)
    assert row['ot_type_name'] == 'Casual worker'

    # A type a rule uses is not archived; switching off ends the rule's effect.
    assert post(hr, f'/ot/types/{tid}/archive', {'archived': True}).status == 409
    assert put(hr, '/ot/auto-rules', {'automaticOvertime': False, 'rules': [
        {'dayKind': 'regular', 'otTypeId': tid, 'afterHours': 8}]}).status == 200
    recompute_day(ram, MONDAY.isoformat())
    assert not OtSlip.objects.filter(employee_id=ram, local_date=MONDAY).exists()
    assert OtAutoRule.objects.count() == 1
    assert put(hr, '/ot/auto-rules', {'automaticOvertime': True, 'rules': [
        {'dayKind': 'regular', 'otTypeId': tid, 'afterHours': 8},
        {'dayKind': 'regular', 'otTypeId': tid, 'afterHours': 9}]}).status == 400
