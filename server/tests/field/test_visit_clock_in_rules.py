"""SEC-A-21: the clock-in that opens the day with a field visit passes the same checks as POST /punch (a registered device
when the company requires one, and the late clock-in block). A refused check leaves the visit recorded without a punch,
and the answer says why. The breaks export follows the "over limit only" filter."""
from __future__ import annotations

from datetime import datetime, timezone

from empora.db.models import AppUser, FieldVisit, PunchEvent, RegisteredDevice, WorkBreak
from empora.relations.services import device_token_hash
from tests.punch.api import get, post, put
from tests.support.sql import execute

TOKEN = 'a-registered-browser-token-0123456789'


def _field_worker(demo, login_as):
    execute('UPDATE employee SET field_work = true WHERE id = %s', [demo['sita']])
    return login_as(['employee'], demo['sita']).token


def test_an_unregistered_device_starts_the_visit_without_clocking_in(demo, login_as):
    sita = _field_worker(demo, login_as)
    execute("""INSERT INTO company_setting (company_id, key, value) VALUES (%s, 'relations.policy', '{"registeredDevicesOnly": true}')
               ON CONFLICT (company_id, key) DO UPDATE SET value = EXCLUDED.value""", [demo['company_id']])
    r = post(sita, '/field/visits/start', {'place': 'Client A'})
    assert r.status == 201 and r.body['clockedIn'] is False
    assert r.body['clockInRefused']['code'] == 'device_not_registered'
    assert r.body['message'].startswith('Visit started at ') and 'but you are not clocked in. Clock in from a registered device' in r.body['message']
    assert not PunchEvent.objects.filter(employee_id=demo['sita']).exists()
    assert FieldVisit.objects.filter(employee_id=demo['sita'], punch_id__isnull=True).count() == 1

    # From a device HR approved, the next day-opening visit clocks in as before.
    FieldVisit.objects.filter(employee_id=demo['sita']).update(ended_at=datetime.now(timezone.utc))
    RegisteredDevice.objects.create(company_id=demo['company_id'], employee_id=demo['sita'],
                                    user=AppUser.objects.get(employee_id=demo['sita']), token_hash=device_token_hash(TOKEN),
                                    label='My phone', status='approved')
    ok = post(sita, '/field/visits/start', {'place': 'Client B'}, HTTP_X_DEVICE_TOKEN=TOKEN)
    assert ok.status == 201 and ok.body['clockedIn'] is True and ok.body['clockInRefused'] is None
    assert PunchEvent.objects.filter(employee_id=demo['sita'], source='field', direction='in').count() == 1


def test_a_visit_after_the_late_cut_off_does_not_clock_in(demo, login_as, monkeypatch):
    from empora.field import services as field_services
    sita = _field_worker(demo, login_as)
    hr = login_as(['hr']).token
    assert put(hr, '/attendance-tools/policy', {'blockLateClockIn': True, 'blockAfterMin': 0}).status == 200
    # Monday 14 Dec 2026, 11:30 Nepal time: the 10:00 shift (15 minutes' grace) closed clock-in at 10:15.
    monkeypatch.setattr(field_services, '_now', lambda: datetime(2026, 12, 14, 5, 45, tzinfo=timezone.utc))
    r = post(sita, '/field/visits/start', {'place': 'Client C'})
    assert r.status == 201 and r.body['clockedIn'] is False
    assert r.body['clockInRefused'] == {'code': 'late_blocked', 'message': r.body['clockInRefused']['message']}
    assert r.body['clockInRefused']['message'].startswith('Clock-in closed at 10:15 (your shift starts at 10:00).')
    assert r.body['message'].startswith('Visit started at 11:30, but you are not clocked in. Clock-in closed at 10:15')
    assert not PunchEvent.objects.filter(employee_id=demo['sita']).exists()
    assert FieldVisit.objects.filter(employee_id=demo['sita'], local_date='2026-12-14', punch_id__isnull=True).count() == 1


def test_the_breaks_export_follows_the_over_limit_filter(demo, login_as):
    hr = login_as(['hr']).token
    day = datetime(2026, 11, 13, 6, 0, tzinfo=timezone.utc)
    for kind, minutes, over in (('tea', 10, False), ('lunch', 75, True)):
        WorkBreak.objects.create(company_id=demo['company_id'], employee_id=demo['sita'], local_date='2026-11-13', kind=kind,
                                 paid=True, max_min=60 if kind == 'lunch' else 15, started_at=day, ended_at=day,
                                 minutes=minutes, over_limit=over)
    every = get(hr, '/field/breaks', {'from': '2026-11-13', 'to': '2026-11-13', 'format': 'csv'}).text
    long_only = get(hr, '/field/breaks', {'from': '2026-11-13', 'to': '2026-11-13', 'format': 'csv', 'overOnly': '1'}).text
    assert len(every.strip().splitlines()) == 3 and len(long_only.strip().splitlines()) == 2
    assert 'lunch' in long_only and 'tea' not in long_only
