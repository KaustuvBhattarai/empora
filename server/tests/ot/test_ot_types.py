"""Overtime types, start and end times, and HR assign (AT-17), as Rigo's Overtime Types, Overtime Request and Assign
Overtime: a type has a name, a code, a multiplier and the earning it posts to; a request carries its type and times;
HR's assignment is approved at once without the chain and shows as "Admin"; both lists filter by type."""
from __future__ import annotations

from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from empora.db.models import AuditLog, OtRequest, OtSlip
from tests.punch.api import delete, get, post, put
from tests.support.sql import execute

DAY = (npt_today() - timedelta(days=1)).isoformat()


@pytest.fixture
def s(demo, login_as):
    company = demo['company_id']
    execute('UPDATE employee SET ot_eligible = true WHERE company_id = %s', [company])
    execute("""INSERT INTO salary_component (company_id, code, type, name_en, taxable, active)
               VALUES (%s, 'FESTIVAL_OT', 'earning', 'Festival overtime pay', true, true)""", [company])
    return {'hr': login_as(['hr']).token, 'sita': login_as(['employee'], demo['sita']).token}


def add_type(hr, name='Festival Overtime', multiplier=2, component='FESTIVAL_OT', **more):
    return post(hr, '/ot/types', {'name': name, 'multiplier': multiplier, 'componentCode': component, **more})


def test_overtime_types_are_kept_like_rigos(demo, s):
    hr, sita = s['hr'], s['sita']
    assert add_type(sita).status == 403
    r = add_type(hr)
    assert r.status == 201, r.body
    fid = r.body['id']
    assert add_type(hr, 'Saturdays', 1.5, 'OT').status == 201
    assert add_type(hr, 'Festival overtime').status == 409               # the code FESTIVAL_OVERTIME is taken
    assert add_type(hr, 'Casual worker', 1.2).status == 400              # never below 1.5 times (Sec 31(1))
    assert add_type(hr, 'Casual worker', 2, 'NOPE').status == 400        # an earning overtime can post to

    mine = get(sita, '/ot/types').body
    assert [t['name'] for t in mine['types']] == ['Festival Overtime', 'Saturdays'] and 'components' not in mine
    full = get(hr, '/ot/types').body
    fest = next(t for t in full['types'] if t['id'] == fid)
    assert (fest['code'], fest['multiplier'], fest['componentCode'], fest['componentName']) == \
        ('FESTIVAL_OVERTIME', 2, 'FESTIVAL_OT', 'Festival overtime pay')
    assert {'code': 'FESTIVAL_OT', 'name': 'Festival overtime pay'} in full['components']

    assert put(hr, f'/ot/types/{fid}', {'name': 'Festival Overtime', 'code': 'FESTIVAL_OVERTIME', 'multiplier': 2.5,
                                        'componentCode': 'FESTIVAL_OT'}).status == 200
    a = AuditLog.objects.filter(table_name='ot_type', action='update', row_id=fid).get()
    assert (a.before['multiplier'], a.after['multiplier']) == ('2.00', '2.50')

    # Archive (Rigo's Archived tab): no longer offered, kept for the requests that use it.
    assert post(hr, f'/ot/types/{fid}/archive', {'archived': True}).status == 200
    assert [t['name'] for t in get(hr, '/ot/types').body['types']] == ['Saturdays']
    assert [t['name'] for t in get(hr, '/ot/types', {'archived': 'true'}).body['types']] == ['Festival Overtime']
    assert get(sita, '/ot/types', {'archived': 'true'}).status == 403
    assert post(sita, '/ot/requests', {'localDate': DAY, 'requestedMin': 60, 'otTypeId': fid}).status == 400
    assert post(hr, f'/ot/types/{fid}/archive', {'archived': False}).status == 200

    # Delete only a type no request uses.
    assert post(sita, '/ot/requests', {'localDate': DAY, 'otTypeId': fid, 'startTime': '18:00', 'endTime': '19:00'}).status == 201
    assert delete(hr, f'/ot/types/{fid}').status == 409
    sat = next(t['id'] for t in get(hr, '/ot/types').body['types'] if t['name'] == 'Saturdays')
    assert delete(hr, f'/ot/types/{sat}').status == 200


def test_a_request_carries_its_type_and_times(demo, s):
    hr, sita = s['hr'], s['sita']
    fid = add_type(hr).body['id']
    # The minutes are the span from the start to the end (an end before the start is the next morning).
    bad = post(sita, '/ot/requests', {'localDate': DAY, 'otTypeId': fid, 'startTime': '18:00', 'endTime': '20:00',
                                      'requestedMin': 90})
    assert bad.status == 400 and bad.body['issues'][0]['path'] == 'requestedMin'
    assert post(sita, '/ot/requests', {'localDate': DAY, 'startTime': '18:00'}).body['issues'] == \
        [{'path': 'endTime', 'message': 'Required'}]
    r = post(sita, '/ot/requests', {'localDate': DAY, 'otTypeId': fid, 'startTime': '22:30', 'endTime': '00:30',
                                    'reason': 'stock count'})
    assert r.status == 201, r.body
    o = OtRequest.objects.get(pk=r.body['id'])
    assert (o.requested_min, str(o.start_time), str(o.end_time), str(o.ot_type_id), o.assigned) == \
        (120, '22:30:00', '00:30:00', fid, False)

    rows = get(hr, '/ot/requests', {'otTypeId': fid}).body['requests']
    assert [(x['ot_type_name'], x['start_time'], x['end_time'], x['assigned']) for x in rows] == \
        [('Festival Overtime', '22:30:00', '00:30:00', False)]
    other = add_type(hr, 'Saturdays', 1.5, 'OT').body['id']
    assert get(hr, '/ot/requests', {'otTypeId': other}).body['requests'] == []


def test_hr_assign_is_approved_without_the_chain_and_shows_admin(demo, s):
    hr, sita = s['hr'], s['sita']
    fid = add_type(hr).body['id']
    body = {'employeeIds': [demo['sita'], demo['ram']], 'localDate': DAY, 'otTypeId': fid, 'startTime': '18:00',
            'endTime': '20:00', 'reason': 'festival stock'}
    assert post(sita, '/ot/requests/assign', body).status == 403
    execute('UPDATE employee SET ot_eligible = false WHERE id = %s', [demo['ram']])
    r = post(hr, '/ot/requests/assign', body)
    assert r.status == 200, r.body
    ok = [x for x in r.body['results'] if 'id' in x]
    refused = [x for x in r.body['results'] if 'error' in x]
    assert [x['employeeId'] for x in ok] == [demo['sita']] and 'overtime-eligible' in refused[0]['error']

    o = OtRequest.objects.get(pk=ok[0]['id'])
    assert (o.status, o.approved_min, o.assigned, o.workflow_instance_id, str(o.ot_type_id)) == ('approved', 120, True, None, fid)
    assert AuditLog.objects.filter(table_name='ot_request', action='assign', row_id=ok[0]['id']).count() == 1
    row = get(hr, '/ot/requests', {'status': 'approved'}).body['requests'][0]
    assert row['assigned'] is True and row['ot_type_name'] == 'Festival Overtime'
    # The same day cannot be assigned twice.
    again = post(hr, '/ot/requests/assign', {**body, 'employeeIds': [demo['sita']]}).body['results'][0]
    assert 'already exists' in again['error']

    # The slip of the day takes the type of its pre-approval: the type filter works on overtime worked too.
    OtSlip.objects.create(employee_id=demo['sita'], local_date=DAY, detected_min=130, day_type='working')
    slips = get(hr, '/ot/slips', {'otTypeId': fid}).body['slips']
    assert [(x['emp_code'], x['ot_type_name'], x['preapproved_min']) for x in slips] == [('E001', 'Festival Overtime', 120)]
    other = add_type(hr, 'Saturdays', 1.5, 'OT').body['id']
    assert get(hr, '/ot/slips', {'otTypeId': other}).body['slips'] == []
