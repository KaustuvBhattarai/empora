"""
SEC-A-16 (WP6): kiosk identification tickets. Their own subkey, case kept and compared exactly, the identification
method signed as a field of its own, and one punch per ticket whichever web process serves it.
"""
import base64
import os
import time

import pytest

from empora.core import crypto
from empora.kiosk import tokens
from tests.core.fixtures import demo, login_as  # noqa: F401
from tests.kiosk.test_kiosk import _k, paired  # noqa: F401
from tests.support.sql import execute, one
from tests.punch.api import put

KID = '00000000-0000-7000-8000-0000000000aa'
EID = '00000000-0000-7000-8000-000000000011'


def swap_case(s: str) -> str:
    return s.swapcase()


def test_a_ticket_signs_the_method_and_keeps_its_case(db):
    now = int(time.time() * 1000)
    t = tokens.issue_ticket(KID, EID, now=now, method='pin')
    head, kiosk, emp, exp, method, nonce, mac = t.split('.')
    assert (head, kiosk, emp, method, len(nonce), len(mac)) == ('KT2', KID, EID, 'pin', 22, 64)
    assert tokens.verify_ticket(t, KID, now=now) == {'employeeId': EID, 'nonce': nonce, 'method': 'pin', 'viaQr': False,
                                                     'expiresMs': int(exp)}
    as_qr = '.'.join([head, kiosk, emp, exp, 'qr', nonce, mac])
    assert tokens.verify_ticket(as_qr, KID, now=now) is None              # the method cannot be switched
    recased = '.'.join([head, kiosk, emp, exp, method, swap_case(nonce), mac])
    assert nonce != swap_case(nonce) and tokens.verify_ticket(recased, KID, now=now) is None
    assert tokens.verify_ticket('.'.join([head, kiosk, emp, exp, method, nonce, mac.upper()]), KID, now=now) is None
    assert tokens.verify_ticket(t, KID, now=int(exp) + 1) is None
    assert tokens.verify_ticket(t, EID, now=now) is None


def test_tickets_of_the_earlier_format_are_refused(db):
    old = f"{KID}.{EID}.{int(time.time() * 1000) + 60_000}.Pabcdefghijk.{tokens._sign('x')}"
    assert tokens.verify_ticket(old, KID) is None


def test_a_ticket_signed_with_an_earlier_key_version_verifies_during_a_rotation(db, settings):
    t = tokens.issue_ticket(KID, EID, method='qr')
    settings.DATA_ENCRYPTION_KEYS = f'2:{base64.b64encode(os.urandom(32)).decode()}'
    crypto.field_cipher.cache_clear()
    assert tokens.verify_ticket(t, KID)['method'] == 'qr'


def test_a_ticket_punches_once_even_re_cased_and_is_purged_later(demo, paired, login_as):  # noqa: F811
    ram = login_as(['employee', 'manager'], demo['ram']).token
    assert put(ram, '/field/kiosk-pin', {'pin': '4826'}).status == 200
    key = paired['key']
    ticket = _k(key, '/identify', {'empCode': 'E002', 'pin': '4826'}).body['ticket']
    first = _k(key, '/punch', {'ticket': ticket})
    assert first.status == 201
    again = _k(key, '/punch', {'ticket': ticket})              # a retry after a lost response: the same punch
    assert again.status == 200 and again.body['message'].startswith('Already recorded at ')
    parts = ticket.split('.')
    parts[5] = swap_case(parts[5])
    recased = _k(key, '/punch', {'ticket': '.'.join(parts)})
    assert recased.status == 400 and recased.body['details'] == {'code': 'ticket_expired'}
    made = one("SELECT count(*) AS n, min(raw->>'identifiedBy') AS m FROM punch_event WHERE raw->>'kioskId' = %s",
               [paired['id']])
    assert (made['n'], made['m']) == (1, 'pin')
    used = one('SELECT nonce, kiosk_id, employee_id FROM kiosk_ticket_use')
    assert used['nonce'] == ticket.split('.')[5] and str(used['kiosk_id']) == paired['id']
    # A second process sees the same store: the row, not memory, decides.
    t = tokens.verify_ticket(ticket, paired['id'], now=int(ticket.split('.')[3]) - 1000)
    assert tokens.use_ticket(t, paired['id']) is False
    execute("UPDATE kiosk_ticket_use SET expires_at = now() - interval '2 hours'")
    assert tokens.purge_used_tickets() == 1
    assert one('SELECT count(*) AS n FROM kiosk_ticket_use')['n'] == 0


def test_a_punch_refused_for_a_missing_photo_leaves_the_ticket_usable(demo, paired, login_as):  # noqa: F811
    ram = login_as(['employee', 'manager'], demo['ram']).token
    assert put(ram, '/field/kiosk-pin', {'pin': '4826'}).status == 200
    execute('UPDATE kiosk SET selfie_required = true WHERE id = %s', [paired['id']])
    ticket = _k(paired['key'], '/identify', {'empCode': 'E002', 'pin': '4826'}).body['ticket']
    refused = _k(paired['key'], '/punch', {'ticket': ticket})
    assert refused.status == 400 and refused.body['details'] == {'code': 'photo_required'}
    assert one('SELECT count(*) AS n FROM kiosk_ticket_use')['n'] == 0
