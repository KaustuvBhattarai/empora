"""
SEC-B-16 (WP7): punch signatures. The gateway refuses to start without a signing key outside development mode; new
punches name their key and its public key is recorded; signatures are checked as the gateway stores a punch, as HR
accepts a held one, and on the punch-audit export; punches from before the upgrade are reported as legacy.
"""
from datetime import date, timedelta

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.backends.postgresql.psycopg_any import DateRange

from hajiri.core import auth
from hajiri.core.errors import ConflictError
from hajiri.db.models import Company, Device, DeviceUserMap, Employee, PunchEvent, PunchQuarantine, PunchSigningKey
from hajiri.devices.services import accept_punch
from hajiri.devices.signatures import FIELDS, punch_signature_statuses
from hajiri.gateway.punch import Signer, key_id_of
from hajiri.gateway.runtime import build_gateway
from hajiri.gateway.store import PostgresStore
from hajiri.reports.service import attendance_report
from tests.core.fixtures import PW

pytestmark = pytest.mark.django_db
C = {'company': '00000000-0000-7000-8000-0000000000a1', 'device': '00000000-0000-7000-8000-0000000000a2',
     'emp': '00000000-0000-7000-8000-0000000000a3'}
ATTLOG = '1\t2026-09-21 10:17:03\t0\t1\t0\n1\t2026-09-21 18:02:41\t1\t1\t0\n'


@pytest.fixture
def signed(make_app):
    Company.objects.create(id=C['company'], code='S', name_en='Signed Co')
    Employee.objects.create(id=C['emp'], company_id=C['company'], emp_code='E1', name_en='Sita')
    Device.objects.create(id=C['device'], company_id=C['company'], serial_no='SIG-01', vendor=Device.Vendor.ZKTECO,
                          protocol=Device.Protocol.ADMS, status=Device.Status.ACTIVE)
    DeviceUserMap.objects.create(device_id=C['device'], device_user_pin='1', employee_id=C['emp'],
                                 valid=DateRange(date(2026, 1, 1), None))
    signer = Signer.ephemeral_key()
    app = make_app(PostgresStore(), signer=signer)
    assert app.post('/iclock/cdata?SN=SIG-01&table=ATTLOG&Stamp=1', ATTLOG).text == 'OK: 2'
    return signer


def statuses(**filters) -> list[str]:
    rows = list(PunchEvent.objects.filter(**filters).order_by('punched_at').values(*FIELDS))
    got = punch_signature_statuses(rows)
    return [got[str(r['id'])] for r in rows]


def copy_of(p: PunchEvent, **changes) -> PunchEvent:
    """A new punch_event row like p (the table is append-only, so a 'changed' punch is a forged copy)."""
    fields = {f.attname: getattr(p, f.attname) for f in PunchEvent._meta.concrete_fields
              if getattr(f, 'column', None) and f.attname not in ('id', 'ingested_at')}
    return PunchEvent.objects.create(**{**fields, **changes})


def hr_user(email: str):
    auth.create_user(company_id=C['company'], employee_id=None, email=email, name='HR', password=PW, roles=['hr'])
    return auth.resolve_session(auth.login(email, PW).token)


def test_the_gateway_needs_a_signing_key_unless_in_development_mode(tmp_path):
    env = {'GATEWAY_RAW_DIR': str(tmp_path)}
    with pytest.raises(ImproperlyConfigured, match='GATEWAY_SIGNING_KEY is required'):
        build_gateway(env)
    assert build_gateway({**env, 'GATEWAY_DEV_MODE': 'true'}).signer.ephemeral
    assert build_gateway(env, memory=True).signer.ephemeral                 # run_gateway --memory saves nothing
    with pytest.raises(ImproperlyConfigured, match='NODE_ENV=production'):
        build_gateway({**env, 'GATEWAY_DEV_MODE': 'true', 'NODE_ENV': 'production'})
    from hajiri.gateway.punch import generate_signing_key
    assert not build_gateway({**env, 'GATEWAY_SIGNING_KEY': generate_signing_key()}).signer.ephemeral


def test_new_punches_name_their_key_and_verify(signed):
    assert set(PunchEvent.objects.values_list('signing_key_id', flat=True)) == {signed.key_id}
    assert signed.key_id.startswith('ed25519:') and len(signed.key_id) == 40
    key = PunchSigningKey.objects.get()
    assert (key.key_id, key.public_key) == (signed.key_id, signed.public_key_b64)
    assert key_id_of(__import__('base64').b64decode(key.public_key)) == key.key_id
    assert statuses() == ['valid', 'valid']


def test_a_changed_punch_fails_and_older_or_app_punches_are_marked(signed, settings):
    p = PunchEvent.objects.order_by('punched_at').first()
    moved = copy_of(p, punched_at=p.punched_at - timedelta(hours=1), device_local_time='2026-09-21 09:17:03')
    out_for_in = copy_of(p, punched_at=p.punched_at + timedelta(seconds=1), direction='out')
    legacy = copy_of(p, punched_at=p.punched_at + timedelta(seconds=2), signing_key_id=None)
    app = copy_of(p, punched_at=p.punched_at + timedelta(seconds=3), gateway_signature=None, signing_key_id=None)
    stranger = copy_of(p, punched_at=p.punched_at + timedelta(seconds=4), signing_key_id='ed25519:' + '0' * 32)
    got = punch_signature_statuses(list(PunchEvent.objects.values(*FIELDS)))
    assert [got[str(x.id)] for x in (moved, out_for_in, legacy, app, stranger)] == [
        'invalid', 'invalid', 'legacy', 'unsigned', 'unknown_key']
    settings.GATEWAY_TRUSTED_SIGNING_KEYS = 'ed25519:' + 'f' * 32
    assert statuses(pk=p.pk) == ['untrusted']
    settings.GATEWAY_TRUSTED_SIGNING_KEYS = f'ed25519:{"f" * 32}, {signed.key_id}'
    assert statuses(pk=p.pk) == ['valid']


def test_a_punch_moved_to_another_employee_keeps_a_valid_signature(signed):
    from hajiri.devices.services import _reattributed_key
    p = PunchEvent.objects.order_by('punched_at').first()
    other = Employee.objects.create(company_id=C['company'], emp_code='E2', name_en='Ram')
    once = copy_of(p, employee_id=other.id, idempotency_key=_reattributed_key(p), supersedes_id=p.id)
    twice = copy_of(once, employee_id=C['emp'], idempotency_key=_reattributed_key(once), supersedes_id=once.id)
    assert statuses(pk__in=[once.pk, twice.pk]) == ['valid', 'valid']


def test_the_punch_audit_export_checks_every_signature(signed):
    p = PunchEvent.objects.order_by('punched_at').first()
    copy_of(p, punched_at=p.punched_at + timedelta(minutes=5), device_local_time='2026-09-21 10:22:03')
    hr = hr_user('hr@signed.test')
    table = attendance_report(hr, 'punch-audit', {'employeeId': C['emp'], 'from': '2026-09-21', 'to': '2026-09-21'})
    assert [r['signature'] for r in table.rows] == ['valid', 'invalid', 'valid']
    assert 'Signature' in [c.header for c in table.columns]


def test_a_held_punch_is_verified_before_hr_accepts_it(signed, make_app):
    app = make_app(PostgresStore(), signer=signed)
    assert app.post('/iclock/cdata?SN=SIG-01&table=ATTLOG&Stamp=2', '1\t2026-08-01 09:00:00\t0\t1\t0\n').text == 'OK: 1'
    held = PunchQuarantine.objects.get(reason='stale')
    assert held.signing_key_id == signed.key_id
    fields = {f.attname: getattr(held, f.attname) for f in PunchQuarantine._meta.concrete_fields
              if f.attname not in ('id', 'received_at', 'status', 'detail', 'decided_by_id', 'decided_at',
                                   'decision_note', 'punch_id')}
    forged = PunchQuarantine.objects.create(**{**fields, 'punched_at': held.punched_at + timedelta(seconds=30),
                                               'device_local_time': '2026-08-01 09:00:30'})
    hr = hr_user('hr2@signed.test')
    with pytest.raises(ConflictError, match='signature does not verify'):
        accept_punch(hr, str(forged.id), {})
    assert PunchQuarantine.objects.get(pk=forged.pk).status == 'pending'
    out = accept_punch(hr, str(held.id), {})
    assert statuses(id=out['punchId']) == ['valid']
