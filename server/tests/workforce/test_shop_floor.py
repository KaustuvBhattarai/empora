"""Industrial baseline §5: shop-floor access (docs/industrial-baseline.md). Branch device PINs, HR-issued kiosk PINs,
badges and sign-in PINs, and sign-in with the employee code under the e-mail sign-in's rules."""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import Client
from django.utils import timezone

from hajiri.core import ratelimit
from hajiri.core.clock import npt_today
from hajiri.core.crypto import needs_rehash, verify_password
from hajiri.core.net import client_network
from hajiri.db.models import (
    AppUser, Branch, BranchDeviceUser, Device, DeviceUserMap, EmployeeBadge, KioskCredential, RateLimitEvent, SignInPin,
)
from hajiri.gateway.store import PostgresStore
from hajiri.workforce.shopfloor import INVALID_CODE_LOGIN, SIGN_IN_PIN_MAX_FAILS, badge_employee
from tests.web.factories import PW, make_company, make_employee, make_user, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
CODE = '/api/v1/auth/login/code'


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))[0]


@pytest.fixture
def worker(co):
    e = make_employee(co, code='W0042', name='Ram Worker')
    make_user(co, employee=e, email='ram.worker@plant.test')
    return e


def _sign_in(body):
    return Client().post(CODE, json.dumps(body), content_type=J)


def _unlock(email):
    AppUser.objects.filter(email=email).update(failed_logins=0, locked_until=None)
    RateLimitEvent.objects.all().delete()


def test_code_and_password_sign_in_with_one_generic_answer(co, worker):
    ok = _sign_in({'employeeCode': ' w0042 ', 'secret': PW})
    assert ok.status_code == 200, ok.content
    assert ok.json()['user']['email'] == 'ram.worker@plant.test' and 'hajiri_session' in ok.cookies
    assert _sign_in({'companyCode': 'plant', 'employeeCode': 'W0042', 'secret': PW}).status_code == 200
    for body in ({'employeeCode': 'W0042', 'secret': 'wrong-password-1'}, {'employeeCode': 'NOPE', 'secret': PW},
                 {'companyCode': 'OTHER', 'employeeCode': 'W0042', 'secret': PW}):
        r = _sign_in(body)
        assert (r.status_code, r.json()) == (401, {'error': INVALID_CODE_LOGIN})
    # The same code in a sister company: ambiguous without the company code, which then decides.
    other = make_company('SISTER')
    twin = make_employee(other, code='W0042')
    make_user(other, employee=twin, email='twin@sister.test')
    r = _sign_in({'employeeCode': 'W0042', 'secret': PW})
    assert (r.status_code, r.json()) == (401, {'error': INVALID_CODE_LOGIN})
    assert _sign_in({'companyCode': 'SISTER', 'employeeCode': 'W0042', 'secret': PW}).json()['user']['email'] == 'twin@sister.test'


def test_failures_share_the_e_mail_sign_ins_limiter_and_lock(co, worker):
    bucket = ratelimit.digest('login-account', 'ram.worker@plant.test', client_network('127.0.0.1'))
    for _ in range(3):
        _sign_in({'employeeCode': 'W0042', 'secret': 'wrong-password-1'})
    assert ratelimit.count(ratelimit.Scope.LOGIN_ACCOUNT, bucket, timedelta(minutes=15)) == 3
    assert AppUser.objects.get(email='ram.worker@plant.test').failed_logins == 3
    for _ in range(7):
        _sign_in({'employeeCode': 'W0042', 'secret': 'wrong-password-1'})
    # Ten in a row: refused here even with the right password, by e-mail as by code.
    assert _sign_in({'employeeCode': 'W0042', 'secret': PW}).status_code == 401
    r = Client().post('/api/v1/auth/login', json.dumps({'email': 'ram.worker@plant.test', 'password': PW}), content_type=J)
    assert r.status_code == 401


def test_two_step_sign_in_applies(co, worker):
    AppUser.objects.filter(email='ram.worker@plant.test').update(totp_enabled_at=timezone.now())
    r = _sign_in({'employeeCode': 'W0042', 'secret': PW})
    assert r.status_code == 200 and r.json()['twoFactorRequired'] is True and 'hajiri_session' not in r.cookies


def test_sign_in_pin_is_for_employee_only_accounts_and_retires_after_wrong_attempts(co, hr, worker):
    r = hr.post(f'/api/v1/workforce/employees/{worker.id}/sign-in-pin')
    assert r.status_code == 200, r.content
    pin = r.json()['pin']
    assert len(pin) == 6 and pin.isdigit()
    stored = SignInPin.objects.get(user__email='ram.worker@plant.test')
    assert stored.pin_hash != pin and verify_password(pin, stored.pin_hash)
    assert _sign_in({'employeeCode': 'W0042', 'secret': pin}).status_code == 200
    assert Client().post('/api/v1/auth/login', json.dumps({'email': 'ram.worker@plant.test', 'password': pin}),
                         content_type=J).status_code == 401           # the PIN is not a password
    _unlock('ram.worker@plant.test')
    for _ in range(SIGN_IN_PIN_MAX_FAILS):
        assert _sign_in({'employeeCode': 'W0042', 'secret': '000000'}).status_code == 401
    assert SignInPin.objects.get(user__email='ram.worker@plant.test').retired_at is not None
    _unlock('ram.worker@plant.test')
    assert _sign_in({'employeeCode': 'W0042', 'secret': pin}).status_code == 401
    assert _sign_in({'employeeCode': 'W0042', 'secret': PW}).status_code == 200
    view = hr.get(f'/api/v1/workforce/employees/{worker.id}/shop-floor').json()
    assert view['signInPin']['retiredAt'] and view['account'] == {'exists': True, 'employeeOnly': True, 'active': True}
    # Anyone with more than the employee role signs in with their password.
    boss = make_employee(co, code='M0001')
    make_user(co, employee=boss, roles=('employee', 'manager'), email='boss@plant.test')
    r = hr.post(f'/api/v1/workforce/employees/{boss.id}/sign-in-pin')
    assert r.status_code == 400 and 'employee role alone' in r.json()['error']
    AppUser.objects.filter(email='ram.worker@plant.test').update(roles=['employee', 'manager'])
    new_pin = hr.post(f'/api/v1/workforce/employees/{worker.id}/sign-in-pin')
    assert new_pin.status_code == 400
    # Only HR issues; not for oneself; and a person without an account has none to give.
    assert signed_in_client(co, roles=('attendance_admin',))[0].post(
        f'/api/v1/workforce/employees/{worker.id}/sign-in-pin').status_code == 403
    loner = make_employee(co, code='W0099')
    r = hr.post(f'/api/v1/workforce/employees/{loner.id}/sign-in-pin')
    assert r.status_code == 400 and 'no Empora account' in r.json()['error']


def test_a_pin_stops_working_when_the_account_gains_a_role(co, hr, worker):
    pin = hr.post(f'/api/v1/workforce/employees/{worker.id}/sign-in-pin').json()['pin']
    AppUser.objects.filter(email='ram.worker@plant.test').update(roles=['employee', 'manager'])
    assert _sign_in({'employeeCode': 'W0042', 'secret': pin}).status_code == 401


def _pair(hr):
    from hajiri.kiosk.tokens import reset_rate_limits
    reset_rate_limits()
    code = hr.post('/api/v1/field/kiosks', {'name': 'Gate 1', 'selfieRequired': False}, content_type=J).json()['pairingCode']
    return Client().post('/api/v1/kiosk/pair', json.dumps({'code': code}), content_type=J).json()['key']


def _identify(key, body):
    return Client().post('/api/v1/kiosk/identify', json.dumps(body), content_type=J, HTTP_X_KIOSK_KEY=key)


def test_hr_issued_kiosk_pin_and_badge_work_at_the_kiosk(co, hr, worker):
    key = _pair(hr)
    pin = hr.post(f'/api/v1/workforce/employees/{worker.id}/kiosk-pin').json()['pin']
    assert verify_password(pin, KioskCredential.objects.get(employee=worker).pin_hash)
    r = _identify(key, {'empCode': 'W0042', 'pin': pin})
    assert r.status_code == 200, r.content
    assert r.json()['selfieRequired'] is False
    badge = hr.post(f'/api/v1/workforce/employees/{worker.id}/badge').json()
    code = badge['code']
    assert code.startswith('HJB1-') and len(code) == 34 and badge['number'] == code[5:14]
    secret = code[15:].replace('-', '')
    stored = EmployeeBadge.objects.get(employee=worker, revoked_at__isnull=True)
    assert stored.selector == code[5:14].replace('-', '') and secret not in str(list(EmployeeBadge.objects.values()))
    assert stored.secret_hash.startswith('scrypt2$') and verify_password(secret, stored.secret_hash)
    r = _identify(key, {'qr': code.lower()})                          # the case does not matter
    assert r.status_code == 200, r.content
    assert r.json()['employee']['empCode'] == 'W0042' and r.json()['selfieRequired'] is True
    assert r.json()['ticket'].startswith('KT2.') and '.qr.' in r.json()['ticket']
    # The right selector with a wrong secret is refused.
    assert _identify(key, {'qr': code[:15] + ('0000' if code[15:19] != '0000' else '1111') + code[19:]}).status_code == 400
    # Another company's kiosk does not know the badge; a new badge revokes the old; revoking ends it.
    assert badge_employee(make_company('ELSE').id, code) is None
    second = hr.post(f'/api/v1/workforce/employees/{worker.id}/badge').json()
    assert _identify(key, {'qr': code}).status_code == 400
    assert hr.delete(f'/api/v1/workforce/employees/{worker.id}/badge').status_code == 200
    assert _identify(key, {'qr': second['code']}).status_code == 400
    assert hr.delete(f'/api/v1/workforce/employees/{worker.id}/badge').status_code == 404
    view = hr.get(f'/api/v1/workforce/employees/{worker.id}/shop-floor').json()
    assert view['kioskPin']['set'] is True and view['badge'] is None


def test_nobody_issues_their_own(co):
    client, me = signed_in_client(co, roles=('hr',))
    for path in ('kiosk-pin', 'badge', 'sign-in-pin'):
        assert client.post(f'/api/v1/workforce/employees/{me.employee_id}/{path}').status_code == 403, path


def test_branch_device_pins_are_the_gateways_fallback(co, hr, worker):
    branch = Branch.objects.create(company=co, code='P1', name_en='Plant 1')
    gate = Device.objects.create(company=co, branch=branch, serial_no='GATE-01', vendor='zkteco', protocol='adms', status='active')
    line = Device.objects.create(company=co, branch=branch, serial_no='LINE-01', vendor='zkteco', protocol='adms', status='active')
    today = npt_today()
    url = f'/api/v1/workforce/employees/{worker.id}/device-pin'
    r = hr.put(url, {'branchId': str(branch.id), 'pin': '42', 'from': (today - timedelta(days=1)).isoformat()}, content_type=J)
    assert r.status_code == 400 and 'from today on' in r.json()['error']
    r = hr.put(url, {'branchId': str(branch.id), 'pin': '42', 'from': today.isoformat()}, content_type=J)
    assert r.status_code == 200, r.content
    assert r.json()['devicePins'][0]['pin'] == '42'
    store = PostgresStore()
    assert store.resolve_employee(str(gate.id), '42', today.isoformat()) == str(worker.id)
    rec = store.get_device('LINE-01')
    assert store.resolve_for_punch(rec, '42', today.isoformat()) == (str(worker.id), False)
    # The terminal's own mapping wins.
    other = make_employee(co, code='W0043')
    DeviceUserMap.objects.create(device=line, device_user_pin='42', employee=other, valid=DateRange(date(2020, 1, 1), None))
    assert store.resolve_employee(str(line.id), '42', today.isoformat()) == str(other.id)
    # One number per branch at a time, and it ends from a date.
    r = hr.put(f'/api/v1/workforce/employees/{other.id}/device-pin',
               {'branchId': str(branch.id), 'pin': '42', 'from': today.isoformat()}, content_type=J)
    assert r.status_code == 409 and 'W0042' in r.json()['error']
    tomorrow = today + timedelta(days=1)
    r = hr.post(f'{url}/end', {'branchId': str(branch.id), 'from': tomorrow.isoformat()}, content_type=J)
    assert r.status_code == 200, r.content
    assert store.resolve_employee(str(gate.id), '42', tomorrow.isoformat()) is None
    assert store.resolve_employee(str(gate.id), '42', today.isoformat()) == str(worker.id)
    assert list(BranchDeviceUser.objects.values_list('valid', flat=True)) == [DateRange(today, tomorrow)]


def test_older_hashes_are_rewritten_when_a_pin_password_or_badge_checks_out(co, hr, worker, settings):
    """SEC-B-17 for the shop floor: after a pepper rotation, the sign-in PIN, the password used with the employee code
    and a badge secret are each rewritten with the current pepper id the next time they check out."""
    pin = hr.post(f'/api/v1/workforce/employees/{worker.id}/sign-in-pin').json()['pin']
    code = hr.post(f'/api/v1/workforce/employees/{worker.id}/badge').json()['code']
    settings.PASSWORD_PEPPER_HISTORY = f'0:{settings.PASSWORD_PEPPER}'
    settings.PASSWORD_PEPPER, settings.PASSWORD_PEPPER_ID = 'rotated-pepper', 1
    assert _sign_in({'employeeCode': 'W0042', 'secret': pin}).status_code == 200
    stored = SignInPin.objects.get(user__email='ram.worker@plant.test').pin_hash
    assert stored.startswith('scrypt2$1$') and not needs_rehash(stored) and verify_password(pin, stored)
    assert _sign_in({'employeeCode': 'W0042', 'secret': PW}).status_code == 200
    assert AppUser.objects.get(email='ram.worker@plant.test').password_hash.startswith('scrypt2$1$')
    assert badge_employee(co.id, code) == str(worker.id)
    assert EmployeeBadge.objects.get(employee=worker, revoked_at__isnull=True).secret_hash.startswith('scrypt2$1$')
    assert badge_employee(co.id, code) == str(worker.id)                    # and keeps working
