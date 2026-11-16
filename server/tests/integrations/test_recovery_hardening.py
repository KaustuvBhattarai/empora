"""
Gaps in the existing sign-in flows found while adding account recovery (docs/security/remediation/account-recovery.md,
"Recovery codes and first sign-in"). Each test fails on the code before the fix:

- the second sign-in step did not count against the per-account limit, so from a network where the owner signed in
  before (where the account lockout does not apply) codes could be guessed at the per-network rate;
- a signed-in session could guess the password (password change, turning two-step sign-in off) and two-step codes
  (new recovery codes, which then work at sign-in) without any limit;
- a password change left second steps that were started with the old password open for their five minutes;
- someone signed in with a temporary password could finish a two-step setup started before the reset.
"""
import json
import time

from django.test import Client

from hajiri.core import auth
from hajiri.core.totp import totp_at
from hajiri.integrations import auth_api
from tests.core.fixtures import PW, bearer
from tests.support.sql import execute, one

LOGIN = '/api/v1/auth/login'
SECOND = '/api/v1/auth/login/2fa'
NOT_A_BROWSER = {'HTTP_SEC_FETCH_SITE': None}


def post(c, path, body=None, **extra):
    return c.post(path, json.dumps(body or {}), content_type='application/json', **extra)


def person(company, email, roles=('employee',), **kw):
    return auth.create_user(company_id=str(company.id), email=email, name=email.split('@')[0].title(), password=PW,
                            roles=list(roles), **kw)


def with_two_step(user) -> list[str]:
    secret = auth.begin_setup(user)['secret']
    return auth.confirm_setup(user, totp_at(secret, time.time() - 30))


def unused_codes(user) -> int:
    return one('SELECT count(*)::int AS n FROM user_recovery_code WHERE user_id = %s AND used_at IS NULL', [user.id])['n']


def test_the_second_step_counts_against_the_per_account_limit(company):
    u = person(company, 'owner@test.local')
    codes = with_two_step(u)
    office = '198.51.100.7'
    # The owner signed in from this network before, so the account lockout does not apply here.
    execute("INSERT INTO session (token_hash, user_id, expires_at, ip) VALUES ('seen-before', %s, now() + interval '1 hour', %s)",
            [u.id, office])
    kept = post(Client(), LOGIN, {'email': u.email, 'password': PW}, REMOTE_ADDR=office).json()['challenge']
    for _ in range(auth_api.ACCOUNT_LIMITS[0][0]):
        challenge = post(Client(), LOGIN, {'email': u.email, 'password': PW}, REMOTE_ADDR=office).json()['challenge']
        assert post(Client(), SECOND, {'challenge': challenge, 'code': '000000'}, REMOTE_ADDR=office).status_code == 401
    # A good recovery code on a challenge still open is refused like a wrong one, and is not used up.
    refused = post(Client(), SECOND, {'challenge': kept, 'code': codes[0]}, REMOTE_ADDR=office)
    assert refused.status_code == 401 and 'not correct' in refused.json()['error']
    assert unused_codes(u) == 10
    # The password step from that network is refused too (the same limit).
    assert post(Client(), LOGIN, {'email': u.email, 'password': PW}, REMOTE_ADDR=office).status_code == 401
    assert one("SELECT count(*)::int AS n FROM rate_limit_event WHERE scope = 'login_account'")['n'] >= 10


def test_a_signed_in_session_cannot_guess_the_password(company):
    u = person(company, 'owner@test.local')
    token = auth.login(u.email, PW).token
    limit = auth_api.REAUTH_LIMITS[0][0]
    for _ in range(limit):
        r = post(Client(), '/api/v1/auth/change-password', {'currentPassword': 'a-wrong-guess-123',
                                                            'newPassword': 'tea-garden-monsoon-1979'}, **bearer(token))
        assert r.status_code == 401 and r.json() == {'error': 'current password is incorrect'}
    assert Client().get('/api/v1/auth/me', **bearer(token)).status_code == 200      # still signed in
    blocked = post(Client(), '/api/v1/auth/change-password', {'currentPassword': PW, 'newPassword': 'tea-garden-monsoon-1979'},
                   **bearer(token))
    assert blocked.status_code == 429 and blocked.json() == {'error': auth_api.REAUTH_THROTTLED}
    assert auth.login(u.email, PW).token                                              # the password did not change


def test_a_signed_in_session_cannot_guess_two_step_codes(company):
    u = person(company, 'owner@test.local')
    codes = with_two_step(u)
    token = post(Client(), LOGIN, {'email': u.email, 'password': PW}).json()['challenge']
    token = post(Client(), SECOND, {'challenge': token, 'code': codes[0], 'returnToken': True}, **NOT_A_BROWSER).json()['token']
    for i in range(auth_api.REAUTH_LIMITS[0][0]):
        wrong = post(Client(), '/api/v1/auth/2fa/recovery-codes', {'code': f'{100000 + i}'}, **bearer(token))
        assert wrong.status_code == 400
    # Past the limit even a good code gets nothing (no new recovery codes for a guesser), and turning it off is blocked.
    assert post(Client(), '/api/v1/auth/2fa/recovery-codes', {'code': codes[1]}, **bearer(token)).status_code == 429
    assert post(Client(), '/api/v1/auth/2fa/disable', {'password': PW, 'code': codes[1]}, **bearer(token)).status_code == 429
    assert unused_codes(u) == 9


def test_a_wrong_password_when_turning_two_step_off_is_counted(company):
    u = person(company, 'owner@test.local')
    codes = with_two_step(u)
    challenge = post(Client(), LOGIN, {'email': u.email, 'password': PW}).json()['challenge']
    token = post(Client(), SECOND, {'challenge': challenge, 'code': codes[0], 'returnToken': True}, **NOT_A_BROWSER).json()['token']
    r = post(Client(), '/api/v1/auth/2fa/disable', {'password': 'a-wrong-guess-123', 'code': codes[1]}, **bearer(token))
    assert r.status_code == 401
    assert one("SELECT count(*)::int AS n FROM rate_limit_event WHERE scope = 'reauth'")['n'] == 1
    assert unused_codes(u) == 9                 # the code was not tried with a wrong password


def test_a_password_change_ends_second_steps_started_with_the_old_password(company):
    u = person(company, 'owner@test.local')
    codes = with_two_step(u)
    stolen = post(Client(), LOGIN, {'email': u.email, 'password': PW}).json()['challenge']
    auth.change_password(u.id, PW, 'tea-garden-monsoon-1979')
    late = post(Client(), SECOND, {'challenge': stolen, 'code': codes[0]})
    assert late.status_code == 401 and 'expired' in late.json()['error']
    assert unused_codes(u) == 10


def test_two_step_setup_waits_for_the_new_password(company):
    u = person(company, 'owner@test.local')
    secret = auth.begin_setup(u)['secret']                  # started before HR gave a temporary password
    execute('UPDATE app_user SET must_change_password = true WHERE id = %s', [u.id])
    token = auth.login(u.email, PW).token
    r = post(Client(), '/api/v1/auth/2fa/enable', {'code': totp_at(secret, time.time())}, **bearer(token))
    assert r.status_code == 400 and r.json() == {'error': 'choose a new password first'}
    assert one('SELECT totp_enabled_at FROM app_user WHERE id = %s', [u.id])['totp_enabled_at'] is None


def test_second_step_guesses_are_capped_per_day_across_networks(company):
    """SEC-A-34 (Phase 7 runtime retest): with the password, the per-network limit and the 15-minute pause still let
    someone guess codes from one new network after another, about 960 a day. Wrong codes now also count per account over
    every network: past the daily cap the second step answers like a wrong code without trying it (so no recovery code
    is used up), until the owner signs in, the password changes or the day has passed."""
    u = person(company, 'many-networks@test.local')
    codes = with_two_step(u)
    cap = auth_api.SECOND_STEP_LIMITS[0][0]

    def from_new_network(i):
        # Each guess from a network the owner never used; the account's 15-minute pause is taken as over.
        execute("UPDATE app_user SET locked_until = now() - interval '1 second' WHERE id = %s AND locked_until IS NOT NULL",
                [u.id])
        ip = f'198.18.{i // 250}.{i % 250 + 1}'
        challenge = post(Client(), LOGIN, {'email': u.email, 'password': PW}, REMOTE_ADDR=ip).json()['challenge']
        return ip, challenge

    for i in range(cap):
        ip, challenge = from_new_network(i)
        assert post(Client(), SECOND, {'challenge': challenge, 'code': '000000'}, REMOTE_ADDR=ip).status_code == 401
    ip, challenge = from_new_network(cap)
    refused = post(Client(), SECOND, {'challenge': challenge, 'code': codes[0]}, REMOTE_ADDR=ip)
    assert refused.status_code == 401 and 'not correct' in refused.json()['error']
    assert unused_codes(u) == 10
    # A password change (here HR's reset path clears the same counters) lets the owner in again.
    from hajiri.core import ratelimit
    ratelimit.clear(ratelimit.Scope.LOGIN_ACCOUNT, subject=ratelimit.digest('login-account', u.email))
    ip, challenge = from_new_network(cap + 1)
    assert post(Client(), SECOND, {'challenge': challenge, 'code': codes[0]}, REMOTE_ADDR=ip).status_code == 200
