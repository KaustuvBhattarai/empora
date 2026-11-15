"""
SEC-B-12 (WP6 part 2) regression tests for the purpose-separated subkeys: the PAN index migration, kiosk badges and
survey respondent keys. Nothing switches over until the operator's setting says so.
"""
import base64
import os

import pytest
from django.core.management import call_command

from hajiri.core import crypto
from hajiri.core.blind_index import pan_index, pan_index_candidates
from hajiri.core.crypto import field_cipher
from hajiri.kiosk import tokens

EID = '00000000-0000-7000-8000-0000000000aa'


def _give_pan(employee_id, pan):
    from hajiri.db.models import Employee
    from hajiri.people.profile import secret_aad
    Employee.objects.filter(pk=employee_id).update(pan_enc=field_cipher().encrypt(pan, secret_aad(employee_id, 'pan')),
                                                    pan_bidx=pan_index(pan))


def test_the_pan_index_stays_legacy_until_the_operator_switches(settings):
    assert pan_index('abcde1234f') == field_cipher().blind_index('ABCDE1234F')
    settings.PAN_INDEX_SCHEME = 'derived'
    derived = pan_index('ABCDE1234F ')
    assert derived.startswith('k1:') and len(derived) == 35 and derived != field_cipher().blind_index('ABCDE1234F')
    assert set(pan_index_candidates('abcde1234f')) == {derived, field_cipher().blind_index('ABCDE1234F')}


def test_a_duplicate_pan_is_found_before_during_and_after_the_index_migration(demo, settings):
    from hajiri.db.models import Employee
    from hajiri.employees.service import pan_owner
    cid = demo['company_id']
    _give_pan(demo['sita'], 'ABCDE1234F')                      # legacy index
    settings.PAN_INDEX_SCHEME = 'derived'
    _give_pan(demo['ram'], 'PQRST6789K')                       # derived index, written after the switch
    assert pan_owner(cid, 'abcde1234f') and pan_owner(cid, 'pqrst6789k')

    call_command('rekey_pan_index', '--batch-size', '1')
    indexes = dict(Employee.objects.filter(pk__in=(demo['sita'], demo['ram'])).values_list('pk', 'pan_bidx'))
    assert all(v.startswith('k1:') for v in indexes.values())
    assert pan_owner(cid, 'ABCDE1234F', except_id=demo['ram']) and pan_owner(cid, 'PQRST6789K', except_id=demo['sita'])

    # A key rotation: version 2 becomes active, the rows are still found until they are moved again, and after.
    settings.DATA_ENCRYPTION_KEYS = f'2:{base64.b64encode(os.urandom(32)).decode()}'
    crypto.field_cipher.cache_clear()
    assert pan_owner(cid, 'ABCDE1234F')
    call_command('rekey_pan_index')
    assert Employee.objects.filter(pan_bidx__startswith='k2:').count() == 2 and pan_owner(cid, 'ABCDE1234F')
    # Back to the legacy scheme (a rollback): derived rows are still found.
    settings.PAN_INDEX_SCHEME = 'legacy'
    assert pan_owner(cid, 'PQRST6789K')


def test_the_index_migration_refuses_to_run_before_the_scheme_is_switched(demo):
    from django.core.management.base import CommandError
    with pytest.raises(CommandError, match='PAN_INDEX_SCHEME=derived'):
        call_command('rekey_pan_index')


def test_legacy_badges_verify_until_the_operator_switches_them_off(settings):
    w = tokens.qr_window()
    old = tokens.qr_token(EID, 3, w)
    assert old.startswith('HQ1.') and tokens.verify_qr(tokens.parse_qr(old), 3)
    settings.KIOSK_BADGE_SCHEME = 'derived'
    new = tokens.qr_token(EID, 3, w)
    assert new.startswith('HQ2.') and len(new.rsplit('.', 1)[1]) == 64
    assert tokens.verify_qr(tokens.parse_qr(new), 3) and not tokens.verify_qr(tokens.parse_qr(new), 4)
    assert tokens.verify_qr(tokens.parse_qr(old), 3)            # still accepted after the switch to HQ2 ...
    settings.KIOSK_LEGACY_BADGES = False
    assert not tokens.verify_qr(tokens.parse_qr(old), 3)        # ... until legacy acceptance is switched off
    assert tokens.verify_qr(tokens.parse_qr(new), 3)
    # The HQ2 signature is compared exactly: changing its case does not parse, let alone verify.
    assert tokens.parse_qr(new[:-64] + new[-64:].upper()) is None


def test_hq2_badges_verify_under_every_configured_key_version(settings):
    settings.KIOSK_BADGE_SCHEME = 'derived'
    badge = tokens.qr_token(EID, 1)
    settings.DATA_ENCRYPTION_KEYS = f'2:{base64.b64encode(os.urandom(32)).decode()}'
    crypto.field_cipher.cache_clear()
    assert tokens.verify_qr(tokens.parse_qr(badge), 1)          # minted under version 1, read with version 2 active


def test_survey_respondent_keys_do_not_change_for_existing_surveys(settings):
    from hajiri.engage.surveys import new_survey_key_version, respondent_key
    ring = field_cipher()
    assert respondent_key(ring, 's1', 'u1') == respondent_key(ring, 's1', 'u1', 0) == ring.blind_index('survey:s1:u1')
    assert new_survey_key_version() == 0
    settings.SURVEY_RESPONDENT_KEY_SCHEME = 'derived'
    assert new_survey_key_version() == 1
    key = respondent_key(ring, 's1', 'u1', 1)
    assert key.startswith('k1:') and key != ring.blind_index('survey:s1:u1')
