"""
SEC-B-12 (WP6 part 2) regression tests: the data-key keyring, its deploy check and the resumable re-encryption command.
Every key here is generated inside the test process.
"""
import base64
import json
import os
from pathlib import Path

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import models

from hajiri.core import crypto
from hajiri.core.checks import data_keys
from hajiri.core.crypto import FieldCipher, Keyring, KeyVersionError, field_cipher, parse_keyring
from hajiri.core.encrypted_columns import COLUMNS

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / 'parity' / 'fixtures' / 'crypto.json').read_text())


def b64key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def test_a_version_1_ciphertext_still_decrypts_after_version_2_is_added():
    v2 = b64key()
    ring = parse_keyring(FIXTURE['key'], f'2:{v2}')
    for case in FIXTURE['cipher']:
        assert ring.decrypt(base64.b64decode(case['blob']), case['aad']) == case['plain']
    sealed = ring.encrypt('ABCDE1234F', 'employee:x:pan')
    assert sealed[0] == 2 and ring.decrypt(sealed, 'employee:x:pan') == 'ABCDE1234F'
    # Version 2 seals with its HKDF field subkey, not the key itself.
    with pytest.raises(Exception):
        FieldCipher(base64.b64decode(v2), 2).decrypt(sealed, 'employee:x:pan')
    # Without version 2 configured the new ciphertext is refused by name, not misread with another key.
    with pytest.raises(KeyVersionError, match='version 2 is not configured'):
        parse_keyring(FIXTURE['key']).decrypt(sealed, 'employee:x:pan')


def test_the_active_version_can_lag_behind_a_newly_distributed_key():
    ring = parse_keyring(b64key(), f'2:{b64key()}', active='1')
    assert ring.encrypt('x', 'a')[0] == 1 and ring.versions == [1, 2]


def test_version_1_alone_behaves_exactly_as_before():
    ring = parse_keyring(FIXTURE['key'])
    old = FieldCipher.from_base64(FIXTURE['key'])
    assert ring.blind_index(' abc123 ') == old.blind_index(' abc123 ')
    assert ring.encrypt('x', 'a')[0] == 1 and old.decrypt(ring.encrypt('x', 'a'), 'a') == 'x'


@pytest.mark.parametrize('primary, extra, active, message', [
    ('{k}', '1:{k2}', '', 'configured twice'),
    ('', '2:{k2},2:{k3}', '', 'configured twice'),
    ('{k}', '2:{k}', '', 'same key'),
    ('{k}', '3:{k3}', '', 'missing between 1 and 3'),
    ('{k}', '2:{k2}', '3', 'not a configured'),
    ('{k}', '2:not-base64!', '', 'not valid base64'),
    ('{k}', '2:' + base64.b64encode(b'short').decode(), '', '32 bytes'),
    ('{k}', '{k2}', '', 'version>:<base64'),
])
def test_the_keyring_refuses_duplicate_missing_or_malformed_versions(primary, extra, active, message):
    keys = {'k': b64key(), 'k2': b64key(), 'k3': b64key()}
    with pytest.raises(ImproperlyConfigured, match=message):
        parse_keyring(primary.format(**keys), extra.format(**keys), active)


def test_the_deploy_check_reports_a_misconfigured_keyring(settings):
    assert data_keys(None) == []
    settings.DATA_ENCRYPTION_KEYS = f'2:{settings.DATA_ENCRYPTION_KEY}'
    [err] = data_keys(None)
    assert err.id == 'hajiri.E010' and 'same key' in err.msg


def test_no_key_at_all_keeps_failing_at_first_use(settings):
    settings.DATA_ENCRYPTION_KEY = ''
    crypto.field_cipher.cache_clear()
    with pytest.raises(RuntimeError, match='DATA_ENCRYPTION_KEY is not set'):
        field_cipher()


def test_subkeys_are_separate_per_purpose_and_version():
    ring = Keyring({1: os.urandom(32), 2: os.urandom(32)})
    keys = {(v, p): ring.subkey(p, v) for v in (1, 2) for p in crypto.PURPOSES}
    assert len(set(keys.values())) == len(keys)
    assert ring.subkey('audit-mac') == ring.subkey('audit-mac', 2)
    with pytest.raises(ValueError):
        ring.subkey('not-a-purpose')
    with pytest.raises(KeyVersionError):
        ring.subkey('audit-mac', 3)


def test_every_encrypted_column_is_known_to_the_re_encryption_command():
    listed = {(c.table, c.column) for c in COLUMNS}
    found = {(m._meta.db_table, f.column) for m in apps.get_app_config('hajiri').get_models()
             for f in m._meta.concrete_fields if isinstance(f, models.BinaryField)}
    assert found <= listed, found - listed


# ---------------------------------------------------------------- re-encryption command

def _secret_rows(demo):
    from hajiri.db.models import Employee
    from hajiri.people.profile import secret_aad
    ring = field_cipher()
    for i, eid in enumerate((demo['sita'], demo['ram'])):
        Employee.objects.filter(pk=eid).update(
            pan_enc=ring.encrypt(f'PAN{i}', secret_aad(eid, 'pan')),
            bank_account_enc=ring.encrypt(f'0100{i}', secret_aad(eid, 'bankAccount')),
            citizenship_no_enc=ring.encrypt(f'C-{i}', secret_aad(eid, 'citizenshipNo')))


def _versions(demo):
    from hajiri.db.models import Employee
    rows = Employee.objects.filter(pk__in=(demo['sita'], demo['ram'])).values_list(
        'pan_enc', 'bank_account_enc', 'citizenship_no_enc')
    return sorted(bytes(b)[0] for r in rows for b in r)


def _plain(demo):
    from hajiri.db.models import Employee
    from hajiri.people.profile import secret_aad
    ring = field_cipher()
    out = []
    for e in Employee.objects.filter(pk__in=(demo['sita'], demo['ram'])).order_by('pk'):
        eid = str(e.pk)
        out += [ring.decrypt(e.pan_enc, secret_aad(eid, 'pan')), ring.decrypt(e.bank_account_enc, secret_aad(eid, 'bankAccount')),
                ring.decrypt(e.citizenship_no_enc, secret_aad(eid, 'citizenshipNo'))]
    return out


def test_re_encryption_can_stop_and_resume_and_leaves_every_value_readable(demo, settings, capsys):
    from hajiri.db.models import AuditLog
    _secret_rows(demo)
    before = _plain(demo)
    assert set(_versions(demo)) == {1}
    settings.DATA_ENCRYPTION_KEYS = f'2:{b64key()}'
    crypto.field_cipher.cache_clear()

    call_command('reencrypt_data', '--dry-run', '--only', 'employee')
    assert 'employee.pan_enc' in capsys.readouterr().out and set(_versions(demo)) == {1}

    # Stopped after one batch of one row: one value moved, the rest still under version 1, all readable.
    call_command('reencrypt_data', '--only', 'employee', '--batch-size', '1', '--max-batches', '1')
    assert 'stopped before the end' in capsys.readouterr().out
    assert _versions(demo) == [1, 1, 1, 1, 1, 2] and _plain(demo) == before

    call_command('reencrypt_data', '--only', 'employee', '--batch-size', '1')
    assert 'every column is under the active key version' in capsys.readouterr().out
    assert set(_versions(demo)) == {2} and _plain(demo) == before
    assert AuditLog.objects.filter(action='reencrypt', table_name='employee').exists()

    # Running it again finds nothing to do.
    call_command('reencrypt_data', '--only', 'employee')
    assert 'rewritten 0' in capsys.readouterr().out


def test_the_command_refuses_to_go_on_when_a_version_in_use_is_not_configured(demo, settings):
    settings.DATA_ENCRYPTION_KEYS = f'2:{b64key()}'
    crypto.field_cipher.cache_clear()
    _secret_rows(demo)                      # written under version 2
    settings.DATA_ENCRYPTION_KEYS = ''
    crypto.field_cipher.cache_clear()
    with pytest.raises(SystemExit) as e:
        call_command('reencrypt_data', '--dry-run', '--only', 'employee')
    assert e.value.code == 2
