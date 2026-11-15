"""The /api/v1/devices endpoints added for the gateway security work (docs/security/remediation/WP1-gateway.md), as
the Devices and Punch review pages call them: add a terminal (SEC-B-06), bind it (B-01), ask for CLEAR LOG (B-20) and
review held punches (B-05). Shapes, status codes, roles and validation; the behaviour is in tests/gateway/test_wp1_*."""
from datetime import date, datetime, timezone

import pytest

from hajiri.db.models import Device, PunchQuarantine

from .jsonapi import Api


@pytest.fixture
def hr(login_as):
    return Api(login_as(['hr']).token)


@pytest.fixture
def sita(login_as, demo):
    return Api(login_as(['employee'], demo['sita']).token)


def held(demo, pin='1', day=date(2026, 8, 1), key='held-1'):
    return PunchQuarantine.objects.create(
        company_id=demo['company_id'], device_id=demo['device_id'], device_sn='DEMO-01', vendor='zkteco', device_user_pin=pin,
        employee_id=demo['sita'], punched_at=datetime(day.year, day.month, day.day, 3, 15, tzinfo=timezone.utc),
        device_local_time=f'{day.isoformat()} 09:00:00', local_date=day, direction='in', verify_mode='fingerprint',
        source='zkteco', idempotency_key=key, reason='stale', detail={'maxAgeDays': 35})


def test_add_a_terminal_and_bind_it(demo, hr, sita):
    r = hr.post('/api/v1/devices', {'serialNo': 'ZK-77', 'vendor': 'zkteco', 'name': 'Canteen', 'expiresInHours': 24})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {'id', 'serial_no', 'vendor', 'protocol', 'status', 'pending_expires_at', 'source_cidr'}
    assert (body['status'], body['protocol']) == ('pending', 'adms') and body['pending_expires_at'].endswith('Z')
    hik = hr.post('/api/v1/devices', {'serialNo': 'HIK-77', 'vendor': 'hikvision'}).json()
    assert len(hik['key']) >= 32
    assert hr.post('/api/v1/devices', {'serialNo': 'ZK-77', 'vendor': 'zkteco'}).status_code == 201       # renewed
    assert hr.post('/api/v1/devices', {'serialNo': 'DEMO-01', 'vendor': 'zkteco'}).status_code == 409
    bad = hr.post('/api/v1/devices', {'serialNo': 'a/b', 'vendor': 'zkteco'})
    assert bad.status_code == 400 and bad.json()['issues'][0]['path'] == 'serialNo'
    row = next(d for d in hr.get('/api/v1/devices').json()['devices'] if d['id'] == body['id'])
    assert (row['registration_open'], row['has_key'], row['source_cidr']) == (True, False, None)

    s = hr.put(f"/api/v1/devices/{body['id']}/source", {'cidr': '192.168.5.20'})
    assert s.status_code == 200 and s.json() == {'id': body['id'], 'serial_no': 'ZK-77', 'source_cidr': '192.168.5.20/32',
                                                 'source_confirmed': True}
    assert hr.put(f"/api/v1/devices/{body['id']}/source", {'cidr': '1.0.0.0/4'}).status_code == 400
    assert hr.put(f"/api/v1/devices/{body['id']}/source", {}).status_code == 400          # cidr is required (null clears)
    assert hr.put(f"/api/v1/devices/{body['id']}/source", {'cidr': None}).json()['source_cidr'] is None
    for call in (sita.post('/api/v1/devices', {'serialNo': 'ZK-78', 'vendor': 'zkteco'}),
                 sita.put(f"/api/v1/devices/{body['id']}/source", {'cidr': '10.0.0.1'})):
        assert call.status_code == 403
    assert not Device.objects.filter(serial_no='ZK-78').exists()


def test_clear_log_becomes_a_request(demo, hr):
    dev = demo['device_id']
    no_reason = hr.post(f'/api/v1/devices/{dev}/commands', {'command': 'CLEAR LOG'})
    assert no_reason.status_code == 400 and 'second person' in no_reason.json()['error']
    r = hr.post(f'/api/v1/devices/{dev}/commands', {'command': 'CLEAR LOG', 'reason': 'Memory full; logs pushed'})
    assert r.status_code == 202 and set(r.json()) == {'requestId', 'status'} and r.json()['status'] == 'pending'
    assert hr.get(f'/api/v1/devices/{dev}/commands').json() == {'commands': []}
    reqs = hr.get(f'/api/v1/devices/{dev}/command-requests').json()['requests']
    assert [(x['id'], x['command'], x['status'], x['reason']) for x in reqs] == [
        (r.json()['requestId'], 'CLEAR LOG', 'pending', 'Memory full; logs pushed')]
    assert set(reqs[0]) == {'id', 'command', 'reason', 'status', 'created_at', 'decided_at', 'decision_reason',
                            'requested_by_name', 'decided_by_name', 'command_id'}
    # Other commands are queued at once, as before.
    q = hr.post(f'/api/v1/devices/{dev}/commands', {'command': 'INFO'})
    assert q.status_code == 201 and isinstance(q.json()['id'], int)


def test_review_held_punches(demo, hr, sita, login_as):
    a, b, c = held(demo, key='h1'), held(demo, pin='2', key='h2'), held(demo, day=date(2026, 8, 2), key='h3')
    listing = hr.get('/api/v1/devices/punches/quarantine')
    assert listing.status_code == 200 and listing.json()['counts'] == {'pending': 3, 'accepted': 0, 'rejected': 0}
    row = next(p for p in listing.json()['punches'] if p['id'] == str(a.id))
    assert {'id', 'device_sn', 'device_name', 'device_user_pin', 'name_en', 'emp_code', 'punched_at', 'local_date', 'reason',
            'detail', 'status', 'received_at'} <= set(row)
    assert hr.get('/api/v1/devices/punches/quarantine', {'status': 'nope'}).status_code == 400
    ok = hr.post(f'/api/v1/devices/punches/quarantine/{a.id}/accept', {'note': 'offline in August'})
    assert ok.status_code == 200 and ok.json()['status'] == 'accepted'
    assert hr.post(f'/api/v1/devices/punches/quarantine/{a.id}/accept').status_code == 409
    assert hr.post(f'/api/v1/devices/punches/quarantine/{b.id}/reject').status_code == 400              # note required
    assert hr.post(f'/api/v1/devices/punches/quarantine/{b.id}/reject', {'note': 'not ours'}).json()['status'] == 'rejected'
    bulk = hr.post('/api/v1/devices/punches/quarantine/accept', {'ids': [str(c.id), str(a.id)]})
    assert bulk.status_code == 200 and bulk.json()['accepted'] == 1
    assert hr.post('/api/v1/devices/punches/quarantine/accept', {'ids': []}).status_code == 400
    assert sita.get('/api/v1/devices/punches/quarantine').status_code == 403
    assert Api(login_as(['attendance_admin']).token).get('/api/v1/devices/punches/quarantine?status=accepted') \
        .json()['counts'] == {'pending': 0, 'accepted': 2, 'rejected': 1}
