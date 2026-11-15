"""WP1 end to end on PostgreSQL (docs/security/remediation/WP1-gateway.md): terminals added on the Devices page and
bound to their address at first contact (SEC-B-06, B-01), punches held back and reviewed by HR (B-05), CLEAR LOG with a
second approver and the database allow-list (B-20), and the demo terminal (B-09)."""
import hashlib
import importlib
import os
from datetime import date, datetime, timezone

import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.backends.postgresql.psycopg_any import DateRange

from hajiri.core.errors import BadRequestError, ConflictError, ForbiddenError, ValidationError
from hajiri.db.models import (AttendanceDay, AuditLog, Company, Device, DeviceCommand, DeviceCommandRequest,
                              DeviceUserMap, GatewayAuditEvent, NotificationOutbox, PayrollPeriod, PunchEvent,
                              PunchQuarantine, WorkflowInstance)
from hajiri.devices import services as dev
from hajiri.gateway.fleet import fleet_warnings
from hajiri.gateway.jsutil import dt_from_ms
from hajiri.gateway.store import COMMAND_ALLOW_LIST, PostgresStore, is_allowed_command
from tests.core.fixtures import demo, login_as  # noqa: F401  (the demo company and signed-in users)

from .conftest import FIXED_NOW_MS, npt_now

pytestmark = pytest.mark.django_db

MIGRATION = importlib.import_module('hajiri.db.migrations.0007_gateway_device_security')


@pytest.fixture
def gw(make_app):
    return make_app(PostgresStore())


@pytest.fixture
def hr(login_as):  # noqa: F811
    return login_as(['hr'])


def device_actions(device_id) -> list[str]:
    return list(AuditLog.objects.filter(table_name='device', row_id=str(device_id)).order_by('id')
                .values_list('action', flat=True))


def lock_period(company_id, start, end):
    PayrollPeriod.objects.create(company_id=company_id, bs_year=2083, bs_month=5, start_ad=start, end_ad=end, days=31,
                                 attendance_locked_at=datetime(2026, 9, 18, tzinfo=timezone.utc))


# ---------------------------------------------------------------- SEC-B-06 and B-01: registration and binding

def test_a_terminal_added_on_the_devices_page_is_bound_at_first_contact_and_then_activated(demo, hr, gw):  # noqa: F811
    r = dev.register_device(hr.user, {'serialNo': 'ZK-NEW-7', 'vendor': 'zkteco', 'name': 'Gate 2'})
    assert (r['status'], r['protocol'], r['source_cidr'], 'key' in r) == ('pending', 'adms', None, False)
    did = r['id']
    with pytest.raises(ConflictError, match='has not contacted the gateway yet'):
        dev.activate(hr.user, did, {})

    # First contact: acknowledged with no options, and the address it came from is learned (not yet confirmed).
    assert gw.get('/iclock/cdata?SN=ZK-NEW-7&options=all', REMOTE_ADDR='10.20.0.7').text == 'OK'
    d = Device.objects.get(pk=did)
    assert (d.source_cidr, d.source_confirmed_at, d.last_source_ip) == ('10.20.0.7/32', None, '10.20.0.7')
    listed = next(x for x in dev.list_devices(hr.user) if str(x['id']) == did)
    assert (listed['registration_open'], listed['source_confirmed'], listed['source_cidr']) == (True, False, '10.20.0.7/32')
    line = f'1\t{npt_now(-60_000)}\t0\t1\n'
    pending_push = gw.post('/iclock/cdata?SN=ZK-NEW-7&table=ATTLOG', line, REMOTE_ADDR='10.20.0.7')
    assert (pending_push.status, pending_push.text) == (403, 'ERROR: device not approved')

    # Activation confirms the learned address.
    assert dev.activate(hr.user, did, {})['status'] == 'active'
    d.refresh_from_db()
    assert (d.source_cidr, str(d.source_confirmed_by_id), d.pending_expires_at) == ('10.20.0.7/32', hr.user.id, None)
    DeviceUserMap.objects.create(device_id=did, device_user_pin='1', employee_id=demo['sita'],
                                 valid=DateRange(date(2026, 1, 1), None))
    assert gw.post('/iclock/cdata?SN=ZK-NEW-7&table=ATTLOG', line, REMOTE_ADDR='10.20.0.7').text == 'OK: 1'

    # The same serial from anywhere else is refused, recorded on the device, audited and reported to HR, once an hour.
    for _ in range(2):
        r = gw.post('/iclock/cdata?SN=ZK-NEW-7&table=ATTLOG', f'1\t{npt_now(-30_000)}\t0\t1\n', REMOTE_ADDR='10.20.0.99')
        assert (r.status, r.text) == (403, 'ERROR: source address not allowed for this device')
    # Another address within the hour is refused too, without a second alert: rotating addresses cannot flood HR.
    assert gw.get('/iclock/getrequest?SN=ZK-NEW-7', REMOTE_ADDR='10.20.0.98').status == 403
    d.refresh_from_db()
    assert d.source_refused_ip == '10.20.0.99' and d.source_refused_at is not None
    assert PunchEvent.objects.filter(device_id=did).count() == 1
    assert device_actions(did) == ['register', 'learn_source', 'activate', 'source_refused']
    # The gateway queued its two; the worker appended them with a MAC, keeping the gateway's own time (SEC-B-08).
    queued = AuditLog.objects.filter(table_name='device', row_id=str(did), action__in=['learn_source', 'source_refused'])
    assert all(r.row_mac and 'gatewayAt' in r.after for r in queued) and not GatewayAuditEvent.objects.exists()
    # The worker tells HR (the gateway's database role reads no user data), once per recorded refusal.
    from hajiri.devices.jobs import notify_source_refusals
    assert notify_source_refusals() == 1 and notify_source_refusals() == 0
    assert NotificationOutbox.objects.filter(company_id=demo['company_id'], template='device.source_refused',
                                             user_id=hr.user.id).count() == 1


def test_an_expired_registration_refuses_the_terminal_until_hr_renews_it(demo, hr, gw):  # noqa: F811
    did = dev.register_device(hr.user, {'serialNo': 'ZK-LATE', 'vendor': 'zkteco', 'expiresInHours': 1})['id']
    Device.objects.filter(pk=did).update(pending_expires_at=dt_from_ms(FIXED_NOW_MS - 60_000))
    r = gw.get('/iclock/cdata?SN=ZK-LATE&options=all')
    assert (r.status, r.text) == (403, 'ERROR: device not registered')
    assert Device.objects.get(pk=did).source_cidr is None
    with pytest.raises(ConflictError, match='registration expired'):
        dev.activate(hr.user, did, {})
    assert dev.register_device(hr.user, {'serialNo': 'ZK-LATE', 'vendor': 'zkteco'})['id'] == did
    assert gw.get('/iclock/cdata?SN=ZK-LATE&options=all').text == 'OK'
    assert device_actions(did) == ['register', 'renew_registration', 'learn_source']


def test_registration_refuses_taken_serials_without_saying_where_and_checks_its_input(demo, hr):  # noqa: F811
    other = Company.objects.create(code='OTHERCO', name_en='Other')
    Device.objects.create(company=other, serial_no='ZK-OTHER', vendor='zkteco', protocol='adms', status='pending')
    for sn in ('ZK-OTHER', 'DEMO-01'):           # another company's, and this company's active terminal
        with pytest.raises(ConflictError) as e:
            dev.register_device(hr.user, {'serialNo': sn, 'vendor': 'zkteco'})
        assert e.value.message == 'a terminal with this serial number is already registered'
    for bad in ({'serialNo': '../x', 'vendor': 'zkteco'}, {'serialNo': 'A' * 65, 'vendor': 'zkteco'},
                {'serialNo': 'ZK-9', 'vendor': 'suprema'}, {'serialNo': 'ZK-9', 'vendor': 'zkteco', 'expiresInHours': 721}):
        with pytest.raises(ValidationError):
            dev.register_device(hr.user, bad)
    with pytest.raises(BadRequestError, match='too wide'):
        dev.register_device(hr.user, {'serialNo': 'ZK-9', 'vendor': 'zkteco', 'sourceCidr': '0.0.0.0/0'})
    with pytest.raises(BadRequestError, match='IP address or network'):
        dev.register_device(hr.user, {'serialNo': 'ZK-9', 'vendor': 'zkteco', 'sourceCidr': 'gate.local'})
    # Given its address, a terminal can be activated before it makes contact; that binding is confirmed.
    r = dev.register_device(hr.user, {'serialNo': 'ZK-9', 'vendor': 'zkteco', 'sourceCidr': '10.30.0.0/24'})
    assert r['source_cidr'] == '10.30.0.0/24'
    assert dev.activate(hr.user, r['id'], {})['status'] == 'active'
    assert Device.objects.get(pk=r['id']).source_confirmed_at is not None


def test_a_hikvision_terminal_gets_its_key_once_and_must_present_it(demo, hr, gw):  # noqa: F811
    r = dev.register_device(hr.user, {'serialNo': 'HIK-NEW', 'vendor': 'hikvision'})
    key = r['key']
    assert Device.objects.get(pk=r['id']).comm_key_hash == hashlib.sha256(key.encode()).hexdigest()
    assert gw.post('/hikvision/event?sn=HIK-NEW', {'eventType': 'heartBeat'}).text == 'ERROR: device key rejected'
    assert Device.objects.get(pk=r['id']).source_cidr is None              # nothing learned from a failed key
    ok = gw.post('/hikvision/event?sn=HIK-NEW', {'eventType': 'heartBeat'}, headers={'x-device-key': key})
    assert (ok.status, ok.text) == (403, 'ERROR: device not approved')      # known and bound; HR activates it next
    assert Device.objects.get(pk=r['id']).source_cidr == '127.0.0.1/32'
    # Renewing keeps the key the terminal was configured with.
    assert 'key' not in dev.register_device(hr.user, {'serialNo': 'HIK-NEW', 'vendor': 'hikvision'})


def test_hr_rebinds_or_clears_a_terminal_address(demo, hr, gw):  # noqa: F811
    did = demo['device_id']
    assert dev.set_source(hr.user, did, {'cidr': '10.40.0.0/24'}) == {
        'id': did, 'serial_no': 'DEMO-01', 'source_cidr': '10.40.0.0/24', 'source_confirmed': True}
    assert gw.get('/iclock/getrequest?SN=DEMO-01').status == 403
    assert gw.get('/iclock/getrequest?SN=DEMO-01', REMOTE_ADDR='10.40.0.12').text == 'OK'
    # A terminal that moved: clear the binding and its next contact is learned again, waiting for confirmation.
    dev.set_source(hr.user, did, {'cidr': None})
    assert gw.get('/iclock/getrequest?SN=DEMO-01', REMOTE_ADDR='10.50.0.3').text == 'OK'
    d = Device.objects.get(pk=did)
    assert (d.source_cidr, d.source_confirmed_at) == ('10.50.0.3/32', None)
    assert d.source_refused_at is None          # rebinding settles the earlier refusal; the next one alerts again
    with pytest.raises(BadRequestError, match='too wide'):
        dev.set_source(hr.user, did, {'cidr': '10.0.0.0/8'})
    assert device_actions(did) == ['set_source', 'source_refused', 'clear_source', 'learn_source']
    with pytest.raises(ForbiddenError):
        dev.set_source(login_as_employee(demo), did, {'cidr': '10.40.0.1'})


def login_as_employee(demo):
    from hajiri.core import auth
    from tests.core.fixtures import PW
    auth.create_user(company_id=demo['company_id'], employee_id=demo['sita'], email='sita-b01@test.local', name='Sita',
                     password=PW, roles=['employee'])
    return auth.resolve_session(auth.login('sita-b01@test.local', PW).token)


# ---------------------------------------------------------------- SEC-B-05: punches held back and reviewed

def test_punches_outside_the_window_or_on_a_locked_day_are_held_not_counted(demo, gw):  # noqa: F811
    lock_period(demo['company_id'], date(2026, 8, 17), date(2026, 9, 16))
    body = (f'1\t{npt_now(2 * 3600_000)}\t0\t1\n'      # two hours ahead: the terminal clock is wrong
            '1\t2026-08-01 09:00:00\t0\t1\n'            # 51 days old: older than the 35-day backlog window
            '1\t2026-09-10 09:00:00\t0\t1\n'            # in a period whose attendance payroll has locked
            f'1\t{npt_now(-3600_000)}\t0\t1\n')         # an hour ago: counted
    assert gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', body).text == 'OK: 4'
    held = {q.reason: q for q in PunchQuarantine.objects.all()}
    assert set(held) == {'future', 'stale', 'locked'}
    assert held['future'].raw['clockSkew'] is True and held['future'].detail['skewMs'] == 2 * 3600_000
    assert held['stale'].detail['maxAgeDays'] == 35
    assert all(str(q.employee_id) == demo['sita'] and q.status == 'pending' for q in held.values())
    assert list(PunchEvent.objects.values_list('local_date', flat=True)) == [date(2026, 9, 21)]
    # Re-sent by the terminal: still one row each, wherever it is.
    assert gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', body).text == 'OK: 4'
    assert (PunchQuarantine.objects.count(), PunchEvent.objects.count()) == (3, 1)


def test_the_same_instant_with_another_verify_mode_is_stored_once(demo, gw):  # noqa: F811
    t = npt_now(-3600_000)
    body = f'1\t{t}\t0\t1\n1\t{t}\t0\t15\n1\t{t}\t0\t4\n'      # fingerprint, face and card at the same second
    assert gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', body).text == 'OK: 3'
    assert list(PunchEvent.objects.values_list('verify_mode', flat=True)) == ['fingerprint']


def test_hr_accepts_a_held_punch_once_and_then_it_counts(demo, hr, gw):  # noqa: F811
    gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', '1\t2026-08-01 09:00:00\t0\t1\n')
    q = PunchQuarantine.objects.get()
    listing = dev.quarantine(hr.user, {})
    assert listing['counts'] == {'pending': 1, 'accepted': 0, 'rejected': 0}
    assert [(str(p['id']), p['name_en'], p['reason']) for p in listing['punches']] == [(str(q.id), 'Sita Sharma', 'stale')]
    out = dev.accept_punch(hr.user, str(q.id), {'note': 'terminal was offline in August'})
    assert (out['status'], out['duplicate'], out['employeeId']) == ('accepted', False, demo['sita'])
    p = PunchEvent.objects.get(id=out['punchId'])
    assert (str(p.employee_id), p.raw['quarantine']['reason'], p.gateway_signature) == (demo['sita'], 'stale', q.gateway_signature)
    q.refresh_from_db()
    assert (q.status, str(q.punch_id), q.decision_note, str(q.decided_by_id)) == (
        'accepted', out['punchId'], 'terminal was offline in August', hr.user.id)
    assert AttendanceDay.objects.filter(employee_id=demo['sita'], local_date=date(2026, 8, 1)).exists()
    assert AuditLog.objects.filter(action='accept', table_name='punch_quarantine', row_id=str(q.id)).exists()
    with pytest.raises(ConflictError, match='already accepted'):
        dev.accept_punch(hr.user, str(q.id), {})
    # The held record is append-only and its decision final.
    with pytest.raises(DatabaseError, match='append-only'), transaction.atomic():
        PunchQuarantine.objects.filter(pk=q.pk).delete()
    with pytest.raises(DatabaseError, match='final'), transaction.atomic():
        PunchQuarantine.objects.filter(pk=q.pk).update(decision_note='edited later')


def test_a_held_punch_on_a_locked_day_is_not_accepted_and_is_rejected_with_a_note(demo, hr, gw):  # noqa: F811
    lock_period(demo['company_id'], date(2026, 8, 17), date(2026, 9, 16))
    gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', '1\t2026-09-10 09:00:00\t0\t1\n')
    qid = str(PunchQuarantine.objects.get().id)
    with pytest.raises(ConflictError, match='locked by payroll'):
        dev.accept_punch(hr.user, qid, {})
    with pytest.raises(BadRequestError, match='note is required'):
        dev.reject_punch(hr.user, qid, {'note': '  '})
    assert dev.reject_punch(hr.user, qid, {'note': 'Bhadra is paid; raised a correction'}) == {'id': qid, 'status': 'rejected'}
    assert not PunchEvent.objects.exists()
    assert dev.quarantine(hr.user, {'status': 'rejected'})['punches'][0]['decision_note'] == 'Bhadra is paid; raised a correction'


def test_accepting_a_punch_already_recorded_at_that_instant_links_to_it(demo, hr, gw):  # noqa: F811
    gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', '1\t2026-08-01 09:00:00\t0\t1\n')
    q = PunchQuarantine.objects.get()
    existing = PunchEvent.objects.create(
        device_id=q.device_id, device_sn='DEMO-01', vendor='zkteco', device_user_pin='1', employee_id=demo['sita'],
        punched_at=q.punched_at, device_local_time=q.device_local_time, local_date=q.local_date, direction='in',
        verify_mode='face', source='manual', idempotency_key='recorded-another-way')
    out = dev.accept_punch(hr.user, str(q.id), {})
    assert (out['duplicate'], out['punchId']) == (True, str(existing.id))
    assert PunchEvent.objects.count() == 1


def test_bulk_accept_reports_each_punch_on_its_own(demo, hr, gw):  # noqa: F811
    lock_period(demo['company_id'], date(2026, 8, 17), date(2026, 9, 16))
    gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG',
            '1\t2026-08-01 09:00:00\t0\t1\n2\t2026-08-01 18:00:00\t1\t1\n1\t2026-09-10 09:00:00\t0\t1\n')
    by_reason = {}
    for q in PunchQuarantine.objects.order_by('punched_at'):
        by_reason.setdefault(q.reason, []).append(str(q.id))
    missing = '00000000-0000-7000-8000-0000000000ff'
    out = dev.accept_punches(hr.user, {'ids': by_reason['stale'] + by_reason['locked'] + [missing]})
    assert out['accepted'] == 2
    errors = {r['id']: r['error'] for r in out['results'] if 'error' in r}
    assert set(errors) == {by_reason['locked'][0], missing}
    assert 'locked by payroll' in errors[by_reason['locked'][0]] and errors[missing] == 'punch not found'
    assert PunchEvent.objects.count() == 2


def test_only_the_attendance_area_reviews_held_punches(demo, login_as):  # noqa: F811
    for roles in (['employee'], ['manager'], ['payroll_admin']):
        with pytest.raises(ForbiddenError):
            dev.quarantine(login_as(roles).user, {})
    assert dev.quarantine(login_as(['attendance_admin']).user, {})['counts']['pending'] == 0


# ---------------------------------------------------------------- SEC-B-20: CLEAR LOG and the allow-list

def test_clear_log_needs_a_reason_and_a_second_person(demo, hr, login_as):  # noqa: F811
    from hajiri.workflow.services import decide, inbox_for
    second = login_as(['hr'])
    did = demo['device_id']
    with pytest.raises(BadRequestError, match='give a reason'):
        dev.queue_command(hr.user, did, {'command': 'CLEAR LOG'})
    r = dev.queue_command(hr.user, did, {'command': 'CLEAR LOG', 'reason': 'Memory full; every punch is pushed'})
    assert r['status'] == 'pending'
    assert not DeviceCommand.objects.filter(device_id=did, command='CLEAR LOG').exists()
    inst = WorkflowInstance.objects.get(object_type='device_command_request', object_id=r['requestId'])
    assert inst.steps == [{'kind': 'role', 'role': 'hr'}] and inst.routing == []
    item = next(i for i in inbox_for(second.user) if i['objectId'] == r['requestId'])
    assert item['summary'] == {'command': 'CLEAR LOG', 'reason': 'Memory full; every punch is pushed', 'serialNo': 'DEMO-01',
                               'deviceName': 'Front door (simulator)', 'requestedBy': hr.user.name}
    with pytest.raises(ForbiddenError, match='second person'):
        decide(hr.user, str(inst.id), 'approve')
    assert DeviceCommandRequest.objects.get(pk=r['requestId']).status == 'pending'
    assert decide(second.user, str(inst.id), 'approve') == 'approved'
    req = DeviceCommandRequest.objects.get(pk=r['requestId'])
    assert (req.status, str(req.decided_by_id)) == ('approved', second.user.id)
    assert DeviceCommand.objects.values_list('command', 'status').get(pk=req.queued_command_id) == ('CLEAR LOG', 'queued')
    assert NotificationOutbox.objects.filter(user_id=hr.user.id, template='device_command_request.approved').exists()
    assert [x['status'] for x in dev.command_requests(hr.user, did)] == ['approved']


def test_a_requester_with_an_employee_record_is_not_offered_their_own_request(demo, login_as):  # noqa: F811
    from hajiri.workflow.services import inbox_for
    asker, other = login_as(['hr'], demo['ram']), login_as(['hr'])
    r = dev.queue_command(asker.user, demo['device_id'], {'command': 'CLEAR LOG', 'reason': 'Clearing after the audit export'})
    assert r['requestId'] not in {i['objectId'] for i in inbox_for(asker.user)}
    assert r['requestId'] in {i['objectId'] for i in inbox_for(other.user)}


def test_a_rejected_request_queues_nothing_and_a_disabled_terminal_is_not_cleared(demo, hr, login_as):  # noqa: F811
    from hajiri.workflow.services import decide
    second = login_as(['hr'])
    did = demo['device_id']
    reason = 'Old logs filling the memory'
    first = dev.queue_command(hr.user, did, {'command': 'CLEAR LOG', 'reason': reason})
    inst = WorkflowInstance.objects.get(object_id=first['requestId'])
    assert decide(second.user, str(inst.id), 'reject', reason='August is not pushed yet') == 'rejected'
    req = DeviceCommandRequest.objects.get(pk=first['requestId'])
    assert (req.status, req.decision_reason, req.queued_command_id) == ('rejected', 'August is not pushed yet', None)
    assert NotificationOutbox.objects.filter(user_id=hr.user.id, template='device_command_request.rejected').exists()
    later = dev.queue_command(hr.user, did, {'command': 'CLEAR LOG', 'reason': reason})
    dev.disable(hr.user, did)
    with pytest.raises(ConflictError, match='not active'):
        decide(second.user, str(WorkflowInstance.objects.get(object_id=later['requestId']).id), 'approve')
    assert DeviceCommandRequest.objects.get(pk=later['requestId']).status == 'pending'
    assert not DeviceCommand.objects.filter(command='CLEAR LOG').exists()


def test_the_database_refuses_an_approval_by_the_requester_and_other_requested_commands(demo, hr):  # noqa: F811
    r = DeviceCommandRequest.objects.create(company_id=demo['company_id'], device_id=demo['device_id'], command='CLEAR LOG',
                                            reason='a reason long enough', requested_by_id=hr.user.id)
    with pytest.raises(IntegrityError, match='second_person'), transaction.atomic():
        DeviceCommandRequest.objects.filter(pk=r.pk).update(status='approved', decided_by_id=hr.user.id)
    with pytest.raises(IntegrityError, match='command_check'), transaction.atomic():
        DeviceCommandRequest.objects.create(company_id=demo['company_id'], device_id=demo['device_id'], command='REBOOT',
                                            reason='a reason long enough', requested_by_id=hr.user.id)


def test_the_database_allow_list_is_the_gateway_allow_list(demo):  # noqa: F811
    assert MIGRATION.ALLOWED == COMMAND_ALLOW_LIST
    samples = ['CHECK', 'INFO', 'REBOOT', 'LOG', 'CLEAR LOG', 'CLEAR DATA', 'DATA QUERY USERINFO',
               'DATA UPDATE USERINFO PIN=7\tName=Sita Sharma\tPri=0', 'DATA UPDATE USERINFO PIN=7\tName=Sita',
               'DATA QUERY ATTLOG StartTime=2026-09-21 00:00:00\tEndTime=2026-09-21 23:59:59',
               'SHELL ls', 'check', 'INFO ', 'UPGRADE x', 'SET OPTION WebServerURL=x', 'CONTROL DEVICE 010101FF05',
               'DATA UPDATE USERINFO PIN=7\tName=Sita\tPri=14', 'DATA UPDATE USERINFO PIN=1 2\tName=x',
               'DATA DELETE USERINFO PIN=1', 'CHECK\nSHELL ls', 'ENROLL_FP PIN=1']
    for cmd in samples:
        try:
            with transaction.atomic():
                DeviceCommand.objects.create(device_id=demo['device_id'], command=cmd)
            in_db = True
        except IntegrityError:
            in_db = False
        assert in_db == is_allowed_command(cmd, allow_dangerous=True), repr(cmd)


# ---------------------------------------------------------------- SEC-B-09: the demo terminal

def test_the_demo_seed_leaves_demo_01_pending_and_the_gateway_refuses_it(db, gw):
    from hajiri.company_settings.demo import seed_demo
    seed_demo(calendar=False, defaults=False)
    d = Device.objects.get(serial_no='DEMO-01')
    assert (d.status, d.pending_expires_at) == ('pending', None)
    r = gw.post('/iclock/cdata?SN=DEMO-01&table=ATTLOG', f'1\t{npt_now(-60_000)}\t0\t1\n')
    assert (r.status, r.text) == (403, 'ERROR: device not registered')
    assert not PunchEvent.objects.exists()


@pytest.mark.skipif(bool(os.environ.get('HAJIRI_TEST_FLUSH_DATABASE_URL')),
                    reason="runs migration 0007's data step, which only migrate (the owner role) runs")
def test_the_upgrade_disables_a_live_demo_terminal_and_dates_self_registered_ones(db, capsys):
    c = Company.objects.create(code='DEMO', name_en='Demo Company')
    live = Device.objects.create(company=c, serial_no='DEMO-01', vendor='zkteco', protocol='adms', status='active')
    selfreg = Device.objects.create(serial_no='ZK-SELF', vendor='zkteco', protocol='adms', status='pending')
    mine = Device.objects.create(company=c, serial_no='ZK-MINE', vendor='zkteco', protocol='adms', status='pending')

    class Editor:
        connection = connection

    for _ in range(2):                  # idempotent: the second run changes nothing
        MIGRATION.secure_existing_devices(None, Editor())
    assert Device.objects.get(pk=live.pk).status == 'disabled'
    assert Device.objects.get(pk=selfreg.pk).pending_expires_at is not None
    assert Device.objects.get(pk=mine.pk).pending_expires_at is None
    assert device_actions(live.pk) == ['disable'] and device_actions(selfreg.pk) == ['expire_pending']
    out = capsys.readouterr().out
    assert 'SEC-B-09: disabled the active demo terminal DEMO-01' in out and 'SEC-B-06: 1 self-registered' in out


def test_start_up_warnings_name_a_live_demo_terminal_demo_staff_and_unconfirmed_bindings(demo):  # noqa: F811
    warnings = fleet_warnings()
    assert any('DEMO-01' in w for w in warnings)                    # the test fixture activated it
    assert any('Ram Thapa, Sita Sharma' in w or 'Sita Sharma, Ram Thapa' in w for w in warnings)
    assert any('1 active terminal(s) have no confirmed source address' in w for w in warnings)
    Device.objects.filter(serial_no='DEMO-01').update(status='disabled')
    assert not any('DEMO-01' in w for w in fleet_warnings())
