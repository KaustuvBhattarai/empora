"""
SEC-C-08 (WP7): biometric templates are sealed to a public key, so the gateway stores them without being able to read
them and needs no data key. Templates the gateway encrypted with the data key before still open (dual read) and are
resealed by reencrypt_data.
"""
import base64
import os
from datetime import date

import pytest
from django.core.management import call_command
from django.db.backends.postgresql.psycopg_any import DateRange

from empora.core import crypto
from empora.core.sealing import (SEALED, TemplateSealer, is_sealed, open_template, public_key_setting,
                                 reseal_template)
from empora.db.models import BiometricTemplate, Company, ConsentRecord, Device, DeviceUserMap, Employee
from empora.gateway.punch import Signer, TemplateCipher, template_aad
from empora.gateway.runtime import build_gateway, forget_data_keys
from empora.gateway.store import PostgresStore

pytestmark = pytest.mark.django_db
C = {'company': '00000000-0000-7000-8000-0000000000b1', 'device': '00000000-0000-7000-8000-0000000000b2',
     'emp': '00000000-0000-7000-8000-0000000000b3'}
AAD = f"template:{C['emp']}:fingerprint:attendance"


def sealer() -> TemplateSealer:
    return TemplateSealer.from_setting(public_key_setting(crypto.field_cipher()))


def test_a_sealed_template_opens_only_with_the_private_key_and_its_own_aad(db):
    ring = crypto.field_cipher()
    blob = sealer().encrypt('dGVtcGxhdGU=', AAD)
    assert blob[0] == SEALED + 1 and is_sealed(blob) and b'dGVtcGxhdGU=' not in blob
    assert open_template(blob, AAD, ring) == 'dGVtcGxhdGU='
    with pytest.raises(Exception):
        open_template(blob, AAD.replace('fingerprint', 'face'), ring)        # moved to another modality
    with pytest.raises(Exception):
        open_template(bytes([SEALED + 1]) + blob[1:-1] + bytes([blob[-1] ^ 1]), AAD, ring)
    with pytest.raises(ValueError, match='TEMPLATE_SEALING_PUBLIC_KEY'):
        TemplateSealer.from_setting('not-a-key')


def test_templates_encrypted_with_the_data_key_still_open_and_are_resealed(db):
    ring = crypto.field_cipher()
    old = TemplateCipher.from_base64(base64.b64encode(bytes(range(32))).decode()).encrypt('b2xk', AAD)
    assert not is_sealed(old) and open_template(old, AAD, ring) == 'b2xk'
    new = reseal_template(old, AAD, ring)
    assert is_sealed(new) and open_template(new, AAD, ring) == 'b2xk'
    assert reseal_template(new, AAD, ring) is None


@pytest.fixture
def enrolled(make_app):
    Company.objects.create(id=C['company'], code='B', name_en='Bio Co')
    Employee.objects.create(id=C['emp'], company_id=C['company'], emp_code='E1', name_en='Sita')
    Device.objects.create(id=C['device'], company_id=C['company'], serial_no='BIO-01', vendor=Device.Vendor.ZKTECO,
                          protocol=Device.Protocol.ADMS, status=Device.Status.ACTIVE)
    DeviceUserMap.objects.create(device_id=C['device'], device_user_pin='1', employee_id=C['emp'],
                                 valid=DateRange(date(2026, 1, 1), None))
    ConsentRecord.objects.create(employee_id=C['emp'], purpose='attendance', modality='fingerprint', notice_version='v1')

    def post(cipher, raw: bytes):
        app = make_app(PostgresStore(), signer=Signer.ephemeral_key(), cipher=cipher)
        b64 = base64.b64encode(raw).decode()
        app.post('/iclock/fdata?SN=BIO-01&table=FINGERTMP', f'PIN=1\tFID=6\tSize=1\tValid=1\tTMP={b64}\n',
                 content_type='application/octet-stream')
        return b64
    return post


def test_the_gateway_seals_what_it_stores_and_holds_nothing_that_opens_it(enrolled):
    b64 = enrolled(sealer(), b'fingerprint-template-bytes')
    t = BiometricTemplate.objects.get()
    blob = bytes(t.ciphertext)
    assert t.key_version == SEALED + 1 and blob[0] == SEALED + 1
    assert open_template(blob, template_aad(C['emp'], 'fingerprint'), crypto.field_cipher()) == b64
    with pytest.raises(Exception):
        crypto.field_cipher().decrypt(blob, AAD)            # not a data-key ciphertext at all


def test_reencrypt_data_reseals_templates_the_gateway_encrypted_with_the_data_key(enrolled, capsys):
    b64 = enrolled(TemplateCipher.from_base64(base64.b64encode(bytes(range(32))).decode()), b'legacy-template')
    assert not is_sealed(bytes(BiometricTemplate.objects.get().ciphertext))
    call_command('reencrypt_data', '--only', 'biometric_template')
    t = BiometricTemplate.objects.get()
    assert is_sealed(bytes(t.ciphertext))
    assert open_template(bytes(t.ciphertext), AAD, crypto.field_cipher()) == b64


def test_a_gateway_with_the_public_key_needs_no_data_key(tmp_path, monkeypatch, settings):
    env = {'GATEWAY_RAW_DIR': str(tmp_path), 'GATEWAY_DEV_MODE': 'true',
           'TEMPLATE_SEALING_PUBLIC_KEY': public_key_setting(crypto.field_cipher())}
    gw = build_gateway(env)
    assert gw.sealed and gw.health()['templates'] == 'sealed'
    legacy = build_gateway({**env, 'TEMPLATE_SEALING_PUBLIC_KEY': '', 'DATA_ENCRYPTION_KEY': settings.DATA_ENCRYPTION_KEY})
    assert legacy.health()['templates'] == 'encrypted'                 # an older gateway.env keeps working
    for name in ('DATA_ENCRYPTION_KEY', 'DATA_ENCRYPTION_KEYS'):
        monkeypatch.setenv(name, base64.b64encode(os.urandom(32)).decode())   # restored after the test
    settings.DATA_ENCRYPTION_KEYS, settings.DATA_ENCRYPTION_KEY_ACTIVE = '', ''    # so the settings are restored too
    forget_data_keys()                                                 # what run_gateway does once templates are sealed
    assert 'DATA_ENCRYPTION_KEY' not in os.environ and not settings.DATA_ENCRYPTION_KEY
    with pytest.raises(RuntimeError, match='DATA_ENCRYPTION_KEY is not set'):
        crypto.field_cipher()


def test_the_public_key_command_prints_what_the_gateway_needs_and_changes_no_key(settings):
    from io import StringIO
    out = StringIO()
    call_command('template_sealing_key', stdout=out)
    printed = out.getvalue().strip()
    assert printed == public_key_setting(crypto.field_cipher()) and printed.startswith('1:')
    again = StringIO()
    call_command('template_sealing_key', stdout=again)
    assert again.getvalue().strip() == printed                          # derived, so the same every time
    assert TemplateSealer.from_setting(printed).key_version == SEALED + 1
    with pytest.raises(Exception, match='version 2 is not configured'):
        call_command('template_sealing_key', '--key-version', '2')
