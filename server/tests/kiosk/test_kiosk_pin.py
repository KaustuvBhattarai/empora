"""
Phase 2 WP4 regression tests for kiosk PINs (SEC-A-27 note 3): one answer for an unknown code, a code without a PIN,
a wrong PIN and a paused PIN; wrong PINs pause a PIN on one tablet only, so nobody at a tablet can lock an employee
out. Each test fails on the Phase 1 code ("N tries left", a 429 for a locked PIN, one lock for every tablet).
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.test import Client

from empora.kiosk import services as kiosk
from tests.punch.api import Res, get, post, put
from tests.support.sql import execute, one

# The one answer for every failure (kiosk.WRONG_CODE_OR_PIN); spelled out so this file also runs against Phase 1.
WRONG = {'status': 400, 'error': 'Employee code or PIN is wrong. Set your kiosk PIN in the app under My attendance.'}


def test_the_answer_is_the_services_constant():
    assert WRONG['error'] == kiosk.WRONG_CODE_OR_PIN


def _k(key, url, body=None):
    return Res(Client().post(f'/api/v1/kiosk{url}', json.dumps(body or {}), content_type='application/json',
                             HTTP_X_KIOSK_KEY=key))


def _answer(r):
    return {'status': r.status, 'error': r.body.get('error')}


@pytest.fixture
def tablets(demo, login_as):
    hr = login_as(['hr']).token
    keys = []
    for name in ('Gate', 'Canteen'):
        c = post(hr, '/field/kiosks', {'name': name, 'selfieRequired': False})
        keys.append({'id': c.body['id'], 'key': _k(None, '/pair', {'code': c.body['pairingCode']}).body['key']})
    ram = login_as(['employee'], demo['ram']).token
    assert put(ram, '/field/kiosk-pin', {'pin': '4826'}).status == 200
    return {'hr': hr, 'ram': ram, 'gate': keys[0], 'canteen': keys[1]}


def test_unknown_code_no_pin_wrong_pin_and_paused_pin_get_one_answer(demo, tablets, monkeypatch):
    checks = []
    real = kiosk.verify_password
    monkeypatch.setattr(kiosk, 'verify_password', lambda *a, **k: (checks.append(1), real(*a, **k))[1])
    gate = tablets['gate']['key']
    answers = [_answer(_k(gate, '/identify', {'empCode': 'NOPE', 'pin': '4826'})),        # unknown code
               _answer(_k(gate, '/identify', {'empCode': 'E001', 'pin': '4826'}))]        # Sita has no PIN
    for _ in range(kiosk.PIN_MAX_FAILS):
        answers.append(_answer(_k(gate, '/identify', {'empCode': 'E002', 'pin': '1357'})))   # wrong PIN
    answers.append(_answer(_k(gate, '/identify', {'empCode': 'E002', 'pin': '4826'})))       # right PIN, paused
    assert answers == [WRONG] * len(answers)
    assert len(checks) == len(answers)            # a PIN check (or a dummy one) every time, so timing tells nothing


def test_a_paused_pin_affects_one_tablet_only_and_a_new_pin_lifts_it(demo, tablets):
    gate, canteen = tablets['gate']['key'], tablets['canteen']['key']
    for _ in range(kiosk.PIN_MAX_FAILS):
        assert _answer(_k(gate, '/identify', {'empCode': 'E002', 'pin': '1357'})) == WRONG
    assert _answer(_k(gate, '/identify', {'empCode': 'E002', 'pin': '4826'})) == WRONG
    # Another tablet and the QR badge still work: whoever typed the wrong PINs cannot keep Ram from clocking in.
    assert _k(canteen, '/identify', {'empCode': 'E002', 'pin': '4826'}).status == 200
    qr = get(tablets['ram'], '/field/kiosk-qr').body['token']
    assert _k(gate, '/identify', {'qr': qr}).status == 200
    # Ram is told once, in the app, and sees until when.
    notes = one("SELECT count(*)::int AS n, min(title) AS title FROM notification_outbox WHERE template = 'kiosk.pin_paused'")
    assert notes == {'n': 1, 'title': 'Your kiosk PIN was paused on a tablet'}
    assert get(tablets['ram'], '/field/me').body['kioskPin']['lockedUntil'] is not None
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'kiosk_pin_locked'")['n'] == 1
    # Setting a new PIN lifts the pause at once.
    assert put(tablets['ram'], '/field/kiosk-pin', {'pin': '7391'}).status == 200
    assert _k(gate, '/identify', {'empCode': 'E002', 'pin': '7391'}).status == 200
    assert get(tablets['ram'], '/field/me').body['kioskPin']['lockedUntil'] is None


def test_an_hr_reset_lifts_the_pause_and_a_right_pin_clears_the_count(demo, tablets):
    from empora.core import ratelimit
    gate = tablets['gate']['key']
    for _ in range(kiosk.PIN_MAX_FAILS - 1):
        _k(gate, '/identify', {'empCode': 'E002', 'pin': '1357'})
    assert _k(gate, '/identify', {'empCode': 'E002', 'pin': '4826'}).status == 200      # the count starts again
    for _ in range(kiosk.PIN_MAX_FAILS - 1):
        assert _answer(_k(gate, '/identify', {'empCode': 'E002', 'pin': '1357'})) == WRONG
    assert _k(gate, '/identify', {'empCode': 'E002', 'pin': '4826'}).status == 200
    for _ in range(kiosk.PIN_MAX_FAILS):
        _k(gate, '/identify', {'empCode': 'E002', 'pin': '1357'})
    assert post(tablets['hr'], f"/field/staff/{demo['ram']}/kiosk-reset").status == 200
    assert not ratelimit.locked_buckets(ratelimit.Scope.KIOSK_PIN, demo['ram'], 1, timedelta(days=1))


def test_slow_guessing_meets_the_daily_limit(demo, tablets):
    from empora.core import ratelimit
    gate = tablets['gate']
    bucket = ratelimit.digest('kiosk-pin', gate['id'], demo['ram'])
    for _ in range(getattr(kiosk, 'PIN_MAX_FAILS_DAY', 20) - kiosk.PIN_MAX_FAILS):
        ratelimit.hit(ratelimit.Scope.KIOSK_PIN, bucket, subject=demo['ram'])
    execute("UPDATE rate_limit_event SET created_at = now() - interval '2 hours'")
    for _ in range(kiosk.PIN_MAX_FAILS - 1):
        _k(gate['key'], '/identify', {'empCode': 'E002', 'pin': '1357'})
    execute("UPDATE rate_limit_event SET created_at = created_at - interval '20 minutes'")   # out of the short window
    assert _answer(_k(gate['key'], '/identify', {'empCode': 'E002', 'pin': '1357'})) == WRONG     # the 20th today
    assert _answer(_k(gate['key'], '/identify', {'empCode': 'E002', 'pin': '4826'})) == WRONG     # paused for the day
    assert _k(tablets['canteen']['key'], '/identify', {'empCode': 'E002', 'pin': '4826'}).status == 200
