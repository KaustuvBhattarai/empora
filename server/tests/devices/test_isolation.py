"""Groups of companies: every devices, biometrics and Overview endpoint and service sees only the ACTIVE company. A Beta
record is 'not found' for the outsider (Gamma's admin) and for Alpha's group admin while they work in Alpha; Beta's
own admin, or the group admin after switching to Beta, gets it."""
from datetime import date, datetime, timezone

import pytest
from django.db.backends.postgresql.psycopg_any import DateRange

from empora.core.errors import ConflictError, NotFoundError
from empora.dashboard import services as dash
from empora.db.models import (BiometricTemplate, ConsentRecord, Device, DeviceCommand, DeviceCommandRequest,
                              DeviceUserMap, PunchEvent, PunchQuarantine)
from empora.devices import biometrics as bio
from empora.devices import services as dev
from tests.multicompany.conftest import world  # noqa: F401  (the shared fixture)
from tests.web.factories import make_employee


@pytest.fixture
def beta_kit(world):  # noqa: F811
    """A Beta terminal with one mapped PIN, a queued command, an unmapped punch, a template and a consent."""
    emp = make_employee(world.beta, name='Bina Beta')
    d = Device.objects.create(company=world.beta, serial_no='BETA-ZK-1', vendor='zkteco', protocol='adms', status='active',
                              name='Beta gate')
    hik = Device.objects.create(company=world.beta, serial_no='BETA-HIK-1', vendor='hikvision', protocol='isapi',
                                status='active')
    DeviceUserMap.objects.create(device=d, device_user_pin='5', employee=emp, valid=DateRange(date(2026, 1, 1), None))
    DeviceCommand.objects.create(device=d, command='CHECK')
    PunchEvent.objects.create(device=d, device_sn='BETA-ZK-1', vendor='zkteco', device_user_pin='909',
                              punched_at=datetime(2026, 9, 28, 4, 15, tzinfo=timezone.utc), device_local_time='2026-09-28 10:00:00',
                              local_date=date(2026, 9, 28), direction='in', verify_mode='fingerprint', source='zkteco',
                              idempotency_key='beta-unmapped-1')
    consent = ConsentRecord.objects.create(employee=emp, purpose='attendance', modality='face', notice_version='v1')
    tpl = BiometricTemplate.objects.create(employee=emp, device_user_pin='5', modality='face', vendor_format='zk_fp_v10',
                                           ciphertext=b'\x01', aad_hash='h', enrolled_on_device=d, consent=consent)
    return {'emp': str(emp.id), 'device': str(d.id), 'hik': str(hik.id), 'consent': str(consent.id), 'template': str(tpl.id)}


def _gets(k):
    e = k['emp']
    return [f"/api/v1/devices/{k['device']}/commands", f"/api/v1/devices/{k['device']}/mappings",
            f'/api/v1/biometrics/consent?employeeId={e}', f'/api/v1/biometrics/templates?employeeId={e}',
            f'/api/v1/biometrics/dsar?employeeId={e}']


def _posts(k):
    return [(f"/api/v1/devices/{k['device']}/disable", {}), (f"/api/v1/devices/{k['hik']}/key", {}),
(f"/api/v1/devices/{k['device']}/commands", {'command': 'INFO'}),
            (f"/api/v1/devices/{k['device']}/activate", {'name': 'Taken'}),
            (f"/api/v1/devices/{k['device']}/map", {'pin': '6', 'employeeId': k['emp'], 'from': '2026-09-01'}),
            (f"/api/v1/biometrics/consent/{k['consent']}/revoke", {}),
            (f"/api/v1/biometrics/templates/{k['template']}/shred", {}),
            (f"/api/v1/biometrics/employees/{k['emp']}/shred-all", {})]


def test_a_terminal_of_no_company_is_offered_to_no_company_of_a_multi_company_install(world):  # noqa: F811
    # SEC-B-06: a terminal that registered itself was offered to every company, so any company's HR could claim a
    # sister company's (or a stranger's) terminal. Now only an install-level administrator sees it; here, with Gamma
    # outside the group, nobody is one.
    pending = Device.objects.create(serial_no='NEW-ZK-9', vendor='zkteco', protocol='adms', source_cidr='10.0.0.9/32')
    _, alpha_user = world.session(world.admin_a, world.alpha)
    _, gamma_user = world.session(world.admin_c)
    for user in (alpha_user, gamma_user):
        assert not dev.is_install_admin(user)
        assert 'NEW-ZK-9' not in {d['serial_no'] for d in dev.list_devices(user)}
        with pytest.raises(NotFoundError):
            dev.activate(user, str(pending.id), {})
    assert Device.objects.get(pk=pending.id).company_id is None


def test_only_an_install_admin_takes_over_another_companys_pending_registration(world):  # noqa: F811
    # SEC-B-06 residual: a wrong or stale registration in one company would otherwise block the serial for good.
    from empora.db.models import AuditLog
    from empora.db.models import Branch
    _, beta_admin = world.session(world.admin_b)
    beta_branch = Branch.objects.create(company=world.beta, code='BB', name_en='Beta branch')
    first = dev.register_device(beta_admin, {'serialNo': 'ZK-SIS-1', 'vendor': 'hikvision', 'name': 'Beta gate',
                                             'branchId': str(beta_branch.id), 'sourceCidr': '10.61.0.0/24'})
    did = first['id']
    queued = dev.queue_command(beta_admin, did, {'command': 'REBOOT'})['id']
    _, gamma_admin = world.session(world.admin_c)
    _, alpha_group_admin = world.session(world.admin_a, world.alpha)
    for user in (gamma_admin, alpha_group_admin):         # Gamma is outside the group: nobody is an install admin yet
        with pytest.raises(ConflictError):
            dev.register_device(user, {'serialNo': 'ZK-SIS-1', 'vendor': 'zkteco'})
    world.gamma.group_id = world.alpha.group_id
    world.gamma.save(update_fields=['group'])
    _, alpha_group_admin = world.session(world.admin_a, world.alpha)
    assert dev.is_install_admin(alpha_group_admin)
    claimed = dev.register_device(alpha_group_admin, {'serialNo': 'ZK-SIS-1', 'vendor': 'hikvision'})
    assert claimed['id'] == did and claimed['key'] != first['key']        # Beta's administrators saw the old key
    d = Device.objects.get(pk=did)
    assert str(d.company_id) == str(world.alpha.id)
    # Nothing Beta set up comes along: not its branch, name, address binding or queued commands.
    assert (d.branch_id, d.name, d.source_cidr, d.source_confirmed_at) == (None, None, None, None)
    assert DeviceCommand.objects.get(pk=queued).status == 'failed'
    assert list(AuditLog.objects.filter(table_name='device', row_id=did).order_by('id')
                .values_list('action', flat=True)) == ['register', 'claim']
    Device.objects.filter(pk=did).update(status='active')
    with pytest.raises(ConflictError):                    # an active terminal is never taken over
        dev.register_device(beta_admin, {'serialNo': 'ZK-SIS-1', 'vendor': 'zkteco'})


def test_beta_held_punches_and_command_requests_stay_in_beta(world, beta_kit):  # noqa: F811
    # WP1: held punches (SEC-B-05), CLEAR LOG requests (B-20) and terminal registration (B-06) are per company.
    held = PunchQuarantine.objects.create(
        company=world.beta, device_id=beta_kit['device'], device_sn='BETA-ZK-1', vendor='zkteco', device_user_pin='5',
        employee_id=beta_kit['emp'], punched_at=datetime(2026, 8, 1, 3, 15, tzinfo=timezone.utc),
        device_local_time='2026-08-01 09:00:00', local_date=date(2026, 8, 1), direction='in', verify_mode='fingerprint',
        source='zkteco', idempotency_key='beta-held-1', reason='stale')
    _, beta_admin = world.session(world.admin_b)
    req = dev.queue_command(beta_admin, beta_kit['device'], {'command': 'CLEAR LOG', 'reason': 'Beta memory is full now'})
    for person, company in ((world.admin_c, None), (world.admin_a, world.alpha)):
        c = world.signed_in(person, company)
        assert c.get('/api/v1/devices/punches/quarantine').json()['counts']['pending'] == 0, person.email
        bulk = c.post('/api/v1/devices/punches/quarantine/accept', {'ids': [str(held.id)]}, content_type='application/json')
        assert bulk.status_code == 200 and bulk.json()['accepted'] == 0, person.email
        assert bulk.json()['results'] == [{'id': str(held.id), 'error': 'punch not found'}]
        assert c.get(f"/api/v1/devices/{beta_kit['device']}/command-requests").status_code == 404, person.email
        taken = c.post('/api/v1/devices', {'serialNo': 'BETA-ZK-1', 'vendor': 'zkteco'}, content_type='application/json')
        assert taken.status_code == 409 and 'Beta' not in taken.json()['error'], person.email
    assert PunchQuarantine.objects.get(pk=held.pk).status == 'pending'
    assert DeviceCommandRequest.objects.get(pk=req['requestId']).status == 'pending'
    beta = world.signed_in(world.admin_b, world.beta)
    assert beta.get('/api/v1/devices/punches/quarantine').json()['counts']['pending'] == 1
    assert [r['id'] for r in beta.get(f"/api/v1/devices/{beta_kit['device']}/command-requests").json()['requests']] == [
        req['requestId']]


def test_beta_records_are_not_found_from_alpha_and_from_outside(world, beta_kit):  # noqa: F811
    for person, company in ((world.admin_c, None), (world.admin_a, world.alpha), (world.ghr, world.alpha)):
        c = world.signed_in(person, company)
        for path in _gets(beta_kit):
            r = c.get(path)
            # As in the old API, a device's command and PIN lists are filtered by company: empty, not 404.
            assert r.status_code == 404 or (r.status_code == 200 and not any(r.json().values())), (person.email, path)
        for path, data in _posts(beta_kit):
            assert c.post(path, data, content_type='application/json').status_code == 404, (person.email, path)
        # As in the old API, syncing another company's terminal finds no mappings and queues nothing.
        r = c.post(f"/api/v1/devices/{beta_kit['device']}/sync-users", {}, content_type='application/json')
        assert r.status_code == 200 and r.json() == {'queued': 0}, person.email
        # A Beta employee cannot be given a PIN on an Alpha terminal either.
        alpha_dev = Device.objects.create(company_id=world.alpha.id if company else world.gamma.id,
                                          serial_no=f'X-{person.email}', vendor='zkteco', protocol='adms', status='active')
        r = c.post(f'/api/v1/devices/{alpha_dev.id}/map', {'pin': '5', 'employeeId': beta_kit['emp'], 'from': '2026-09-01'},
                   content_type='application/json')
        assert r.status_code == 404, person.email
    # Nothing was changed.
    assert Device.objects.get(pk=beta_kit['device']).status == 'active'
    assert BiometricTemplate.objects.get(pk=beta_kit['template']).shredded_at is None
    assert ConsentRecord.objects.get(pk=beta_kit['consent']).revoked_at is None
    assert DeviceCommand.objects.filter(device_id=beta_kit['device']).count() == 1


def test_beta_admin_and_the_group_admin_after_switching_see_the_beta_records(world, beta_kit):  # noqa: F811
    for person in (world.admin_b, world.admin_a):
        c = world.signed_in(person, world.beta)
        for path in _gets(beta_kit):
            r = c.get(path)
            assert r.status_code == 200 and any(r.json().values()), (person.email, path)


def test_lists_show_only_the_active_companys_terminals_and_punches(world, beta_kit):  # noqa: F811
    Device.objects.create(company=world.alpha, serial_no='ALPHA-ZK-1', vendor='zkteco', protocol='adms', status='active')
    def listed(c):
        serials = {d['serial_no'] for d in c.get('/api/v1/devices').json()['devices']}
        pins = {p['device_user_pin'] for p in c.get('/api/v1/devices/punches/unmapped').json()['punches']}
        return serials, pins
    serials, pins = listed(world.signed_in(world.admin_a, world.alpha))
    assert 'ALPHA-ZK-1' in serials and 'BETA-ZK-1' not in serials and pins == set()
    serials, pins = listed(world.signed_in(world.admin_a, world.beta))
    assert 'BETA-ZK-1' in serials and 'ALPHA-ZK-1' not in serials and pins == {'909'}

    _, alpha_user = world.session(world.admin_a, world.alpha)
    _, beta_user = world.session(world.admin_a, world.beta)
    assert {d['serial_no'] for d in dev.list_devices(alpha_user)} == {'ALPHA-ZK-1'}
    assert dev.unmapped_punches(alpha_user) == [] and [p['device_user_pin'] for p in dev.unmapped_punches(beta_user)] == ['909']
    assert dev.mappings(alpha_user, beta_kit['device']) == [] and len(dev.mappings(beta_user, beta_kit['device'])) == 1
    assert bio.stats(alpha_user) == [] and bio.stats(beta_user) == [{'modality': 'face', 'active': 1, 'shredded': 0, 'unmapped': 0}]
    with pytest.raises(NotFoundError):
        bio.templates(alpha_user, {'employeeId': beta_kit['emp']})
    assert len(bio.templates(beta_user, {'employeeId': beta_kit['emp']})) == 1


def test_the_overview_counts_only_the_active_company(world, beta_kit):  # noqa: F811
    make_employee(world.beta, name='Second Beta')
    _, exec_alpha = world.session(world.gexec, world.alpha)
    _, exec_beta = world.session(world.gexec, world.beta)
    tiles = lambda user: {t['key']: t['value'] for t in dash.executive(user)['tiles']}  # noqa: E731
    assert tiles(exec_alpha)['headcount'] == 4          # Asha, Sita, Dipak, Kiran
    assert tiles(exec_beta)['headcount'] == 5           # Bimal, Dipak at Beta, Gopal, Bina, Second Beta
    alpha_attention = {n['kind'] for n in dash.executive(exec_alpha)['needsAttention']}
    beta_attention = {n['kind'] for n in dash.executive(exec_beta)['needsAttention']}
    assert 'unmapped_punches' not in alpha_attention and 'device_offline' not in alpha_attention
    assert {'unmapped_punches', 'device_offline'} <= beta_attention
    def labels(c):
        return {n['label'] for n in c.get('/api/v1/dashboard/executive').json()['needsAttention']}
    assert 'Beta gate is offline' in labels(world.signed_in(world.gexec, world.beta))
    assert 'Beta gate is offline' not in labels(world.signed_in(world.gexec, world.alpha))

