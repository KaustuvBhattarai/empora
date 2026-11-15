"""
SEC-B-17 (WP6 part 2) regression tests: Django's secret key at start-up, pepper ids in password hashes with rehashing
at sign-in, and keyed recovery codes. Secrets here are made up inside the test.
"""
import base64
import hashlib
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hajiri.core import auth
from hajiri.core.checks import password_peppers
from hajiri.core.crypto import (SCRYPT_N, SCRYPT_R, hash_password, needs_rehash, recovery_hash, sha256_hex,
                                verify_password)
from hajiri.core.totp import normalise_recovery_code

SERVER = Path(__file__).resolve().parents[2]
PW = 'a long passphrase for testing'


def _run(code: str, **env) -> subprocess.CompletedProcess:
    # PYTHON_DOTENV_DISABLED: settings load server/.env, which would hand a checkout's own secrets (and DJANGO_DEBUG) to
    # these processes; each case must see only the variables it sets.
    base = {'PATH': os.environ['PATH'], 'DJANGO_SETTINGS_MODULE': 'config.settings', 'RUN_WORKER': 'false',
            'PYTHON_DOTENV_DISABLED': '1',
            'DATABASE_URL': 'postgres://nobody@127.0.0.1:1/none', 'HOME': os.environ.get('HOME', '/tmp')}
    return subprocess.run([sys.executable, '-c', code], cwd=SERVER, env={**base, **env}, capture_output=True, text=True,
                          timeout=120)


def _legacy_hash(password: str, pepper: str) -> str:
    """A hash exactly as Phase 1 wrote it (no pepper id, p=1)."""
    salt = os.urandom(16)
    key = hashlib.scrypt((password + pepper).encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=1,
                         maxmem=128 * 1024 * 1024, dklen=64)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}$1${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}'


# ---------------------------------------------------------------- DJANGO_SECRET_KEY

SHOW = 'from django.conf import settings as s; print(s.SECRET_KEY_SOURCE, len(s.SECRET_KEY), len(s.SECRET_KEY_FALLBACKS))'


def test_the_dedicated_key_is_used_and_the_pepper_key_kept_as_a_fallback():
    dedicated = 'd' * 30 + 'x' * 37
    out = _run(f'import django; django.setup(); {SHOW}', DJANGO_SECRET_KEY=dedicated, PASSWORD_PEPPER='pep-123')
    assert out.stdout.split() == ['dedicated', '67', '1'], out.stderr
    out = _run(f'import django; django.setup(); {SHOW}', DJANGO_SECRET_KEY='  ', PASSWORD_PEPPER='pep-123')
    assert out.stdout.split() == ['pepper', '7', '0'], out.stderr          # blank counts as unset, as before


def test_no_secret_at_all_stops_the_web_app_outside_debug():
    out = _run('import config.wsgi')
    assert out.returncode != 0 and 'No secret is configured' in out.stderr
    assert _run('import config.wsgi', DJANGO_DEBUG='true').returncode == 0
    assert _run('import config.wsgi', PASSWORD_PEPPER='pep-123').returncode == 0     # pepper only: keeps working


def test_check_deploy_reports_a_missing_dedicated_key_and_w009_is_gone_once_it_is_set():
    cmd = 'import sys; from django.core.management import execute_from_command_line as e; e(["m", "check", "--deploy"])'
    out = _run(cmd, PASSWORD_PEPPER='p' * 32, DATA_ENCRYPTION_KEY=base64.b64encode(bytes(32)).decode())
    assert 'hajiri.W011' in out.stderr
    key = secrets.token_urlsafe(50)
    out = _run(cmd, PASSWORD_PEPPER='p' * 32, DJANGO_SECRET_KEY=key, DATA_ENCRYPTION_KEY=base64.b64encode(bytes(32)).decode())
    assert 'hajiri.W011' not in out.stderr and 'security.W009' not in out.stderr
    assert 'security.W025' in out.stderr                                # the short pepper key kept as a fallback ...
    out = _run(cmd, PASSWORD_PEPPER='p' * 32, DJANGO_SECRET_KEY=key, SECRET_KEY_PEPPER_FALLBACK='false',
               DATA_ENCRYPTION_KEY=base64.b64encode(bytes(32)).decode())
    assert 'security.W025' not in out.stderr and 'security.W009' not in out.stderr   # ... until it is dropped
    out = _run(cmd)
    assert 'hajiri.E011' in out.stderr


# ---------------------------------------------------------------- pepper ids and rehashing

def test_new_hashes_carry_the_pepper_id_and_the_production_cost(settings):
    settings.PASSWORD_SCRYPT_P = 3
    h = hash_password(PW)
    assert h.startswith(f'scrypt2$0${SCRYPT_N}${SCRYPT_R}$3$') and verify_password(PW, h) and not needs_rehash(h)
    out = _run('import django; django.setup(); from django.conf import settings as s; print(s.PASSWORD_SCRYPT_P)')
    assert out.stdout.strip() == '3', out.stderr                          # the production default


def test_a_phase_1_hash_verifies_as_before_and_needs_a_rehash(settings):
    legacy = _legacy_hash(PW, settings.PASSWORD_PEPPER)
    assert verify_password(PW, legacy) and not verify_password('wrong', legacy) and needs_rehash(legacy)


def test_sign_in_rewrites_an_old_cost_hash_with_the_current_pepper_and_cost(demo, settings):
    from hajiri.db.models import AppUser, AuditLog
    u = auth.create_user(company_id=demo['company_id'], email='old@test.local', name='Old', password=PW, roles=['hr'])
    AppUser.objects.filter(pk=u.id).update(password_hash=_legacy_hash(PW, settings.PASSWORD_PEPPER))
    settings.PASSWORD_SCRYPT_P = 3
    auth.login('old@test.local', PW)
    stored = AppUser.objects.get(pk=u.id).password_hash
    assert stored.startswith('scrypt2$0$32768$8$3$') and not needs_rehash(stored)
    assert AuditLog.objects.filter(action='password_rehash', row_id=str(u.id)).count() == 1
    auth.login('old@test.local', PW)                                     # current: not rewritten again
    assert AppUser.objects.get(pk=u.id).password_hash == stored


def test_an_install_without_a_pepper_can_add_one_without_breaking_sign_in(demo, settings):
    from hajiri.db.models import AppUser
    settings.PASSWORD_PEPPER = ''
    a = auth.create_user(company_id=demo['company_id'], email='a@test.local', name='A', password=PW, roles=['hr'])
    b = auth.create_user(company_id=demo['company_id'], email='b@test.local', name='B', password=PW, roles=['hr'])
    AppUser.objects.filter(pk=b.id).update(password_hash=_legacy_hash(PW, ''))
    # The operator adds a pepper as id 1 and records that id 0 had none.
    settings.PASSWORD_PEPPER, settings.PASSWORD_PEPPER_ID, settings.PASSWORD_PEPPER_HISTORY = 'new-pepper', 1, '0:'
    assert password_peppers(None) == []
    for email, uid in (('a@test.local', a.id), ('b@test.local', b.id)):
        auth.login(email, PW)
        stored = AppUser.objects.get(pk=uid).password_hash
        assert stored.startswith('scrypt2$1$') and verify_password(PW, stored, pepper='new-pepper')
    # Forgetting the history is refused by the system check rather than locking people out silently.
    settings.PASSWORD_PEPPER_HISTORY = ''
    [err] = password_peppers(None)
    assert err.id == 'hajiri.E012'


def test_a_pepper_rotation_keeps_old_hashes_working_until_they_are_rewritten(settings):
    old = hash_password(PW)                                              # id 0, the original pepper
    settings.PASSWORD_PEPPER_HISTORY = f'0:{settings.PASSWORD_PEPPER}'
    settings.PASSWORD_PEPPER, settings.PASSWORD_PEPPER_ID = 'rotated-pepper', 1
    assert verify_password(PW, old) and needs_rehash(old)
    new = hash_password(PW)
    assert new.startswith('scrypt2$1$') and verify_password(PW, new) and not verify_password(PW, new, pepper='other')
    settings.PASSWORD_PEPPER_HISTORY = '0:wrong-pepper'
    assert not verify_password(PW, old)


def test_an_old_cheaper_hash_takes_as_long_to_check_as_a_current_one(settings):
    settings.PASSWORD_SCRYPT_P = 3
    current, legacy = hash_password(PW), _legacy_hash(PW, settings.PASSWORD_PEPPER)

    def took(h):
        t = time.perf_counter()
        verify_password('wrong password here', h)
        return time.perf_counter() - t
    a, b = min(took(current) for _ in range(2)), min(took(legacy) for _ in range(2))
    assert b > 0.7 * a, (a, b)


# ---------------------------------------------------------------- recovery codes

def test_recovery_hashes_need_the_pepper_and_old_codes_still_work(demo, settings):
    from hajiri.db.models import UserRecoveryCode
    code = normalise_recovery_code('7KQ4-M2XD-PA9C')
    uid = auth.create_user(company_id=demo['company_id'], email='r@test.local', name='R', password=PW, roles=['hr']).id
    h = recovery_hash(uid, code)
    public = sha256_hex(f'recovery:{uid}:{code}')
    assert h.startswith('rc2$0$') and h != public
    settings.PASSWORD_PEPPER = 'another-pepper'
    assert recovery_hash(uid, code) != h                                # not computable without the pepper
    settings.PASSWORD_PEPPER = 'test-pepper-0123456789'
    # A code stored the Phase 1 way is consumed once, like a new one.
    UserRecoveryCode.objects.bulk_create([UserRecoveryCode(user_id=uid, code_hash=public),
                                          UserRecoveryCode(user_id=uid, code_hash=recovery_hash(uid, 'AAAABBBBCCCC'))])
    from hajiri.db.models import AppUser
    AppUser.objects.filter(pk=uid).update(totp_enabled_at='2026-01-01T00:00:00Z')
    assert auth.consume_code(uid, '7kq4-m2xd-pa9c') == 'recovery' and auth.consume_code(uid, '7KQ4M2XDPA9C') is None
    assert auth.consume_code(uid, 'AAAA-BBBB-CCCC') == 'recovery'
