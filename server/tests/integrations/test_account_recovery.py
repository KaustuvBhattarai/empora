"""
Account recovery (docs/security/remediation/account-recovery.md): "Forgot password?" by e-mail, reset links, and the
reset HR or an administrator makes. Mail goes to Django's locmem backend only (nothing leaves the machine); SMTP_URL
is set to a placeholder so that the server believes outgoing mail is configured.

The rules tested here: the request form answers the same status, body and (within reason) time whether or not the
account exists and is throttled in the shared limiter; tokens are random, single-use, short-lived, stored only as
hashes and die when the password changes; a reset signs the account out everywhere, never opens a session, and never
removes or skips two-step sign-in; who may reset whom; refusals and resets are audited without the secret. The
multi-company rules are in tests/multicompany/test_password_reset.py, the sign-in hardening that came with this in
test_recovery_hardening.py.
"""
import json
import re
import statistics
import time
from datetime import datetime, timezone

import pytest
from django.core import mail as outbox
from django.test import Client

from hajiri.core import auth, mail, recovery
from hajiri.core.crypto import sha256_hex
from hajiri.core.totp import totp_at
from hajiri.integrations import recovery_api
from tests.core.fixtures import PW, bearer
from tests.support.sql import execute, one, rows
from tests.web.factories import audit_actions, sign_in

RECOVERY = '/api/v1/auth/password/recovery'
FORGOT = '/api/v1/auth/password/forgot'
CHECK = '/api/v1/auth/password/reset/check'
RESET = '/api/v1/auth/password/reset'
LOGIN = '/api/v1/auth/login'
NEW_PW = 'tea-garden-monsoon-1979'
REAL_FLOOR = recovery_api.FORGOT_MIN_SECONDS
TEMPORARY = re.compile(r'^[a-km-np-z2-9]{4}(-[a-km-np-z2-9]{4}){3}$')


def post(c, path, body=None, **extra):
    return c.post(path, json.dumps(body or {}), content_type='application/json', **extra)


def person(company, email, roles=('employee',), **kw):
    name = kw.pop('name', None) or email.split('@')[0].replace('.', ' ').title()
    return auth.create_user(company_id=str(company.id), email=email, name=name, password=PW, roles=list(roles), **kw)


def admin_reset(c, user, method='temporary', reason='Forgot it; identity checked at the HR desk', **extra):
    return post(c, f'/api/v1/auth/users/{user.id}/password/reset', {'method': method, 'reason': reason}, **extra)


def browser(user) -> Client:
    c = Client()
    sign_in(c, user)
    return c


def link_token(message) -> str:
    return re.search(r'/reset-password#token=([A-Za-z0-9_\-]+)', message.body).group(1)


def token_of(url: str) -> str:
    return url.split('#token=', 1)[1]


def nowhere_in_clear(secret: str) -> None:
    """The secret is in no table that could hold it: the token table keeps a hash, the outbox and the audit log
    nothing."""
    for table in ('password_reset_token', 'notification_outbox', 'audit_log', 'app_user', 'rate_limit_event'):
        assert one(f'SELECT count(*)::int AS n FROM {table} t WHERE t::text LIKE %s', [f'%{secret}%'])['n'] == 0, table


@pytest.fixture
def mail_on(settings, monkeypatch):
    """Outgoing mail 'configured' with the locmem backend (nothing is sent anywhere), links to the test host, and no
    answer floor (the timing test puts it back)."""
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.SMTP_URL = 'smtp://mail.invalid:587'
    settings.PUBLIC_URL = ''
    settings.ALLOWED_HOSTS = ['testserver']
    monkeypatch.setattr(recovery_api, 'FORGOT_MIN_SECONDS', 0)


@pytest.fixture
def forgot(django_capture_on_commit_callbacks):
    """POST the form like a browser, run what waits for the commit (the e-mail) and wait for the mail thread."""
    def ask(email, ip='203.0.113.5', **extra):
        with django_capture_on_commit_callbacks(execute=True):
            r = post(Client(), FORGOT, {'email': email}, REMOTE_ADDR=ip, **extra)
        mail.wait_for_background_mail()
        return r
    return ask


# ---------------------------------------------------------------- when "Forgot password?" is offered

def test_by_email_only_with_outgoing_mail_and_a_safe_address_for_the_link(company, settings, forgot):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.ALLOWED_HOSTS = ['testserver']
    settings.PUBLIC_URL = ''
    settings.SMTP_URL = ''
    assert Client().get(RECOVERY).json() == {'byEmail': False}
    r = forgot('someone@test.local')
    assert r.status_code == 404 and 'ask your HR team' in r.json()['error']
    settings.SMTP_URL = 'smtp://mail.invalid:587'
    assert Client().get(RECOVERY).json() == {'byEmail': True}
    # A wildcard host would let a forged Host header aim the link at another site: no e-mailed links then...
    settings.ALLOWED_HOSTS = ['*']
    assert Client().get(RECOVERY).json() == {'byEmail': False}
    assert forgot('someone@test.local').status_code == 404
    # ...until the public address is set.
    settings.PUBLIC_URL = 'https://hr.example.com'
    assert Client().get(RECOVERY).json() == {'byEmail': True}


def test_the_link_uses_the_public_address_when_one_is_set(company, mail_on, settings, forgot):
    person(company, 'sunita.rai@test.local')
    settings.PUBLIC_URL = 'https://hr.example.com'
    forgot('sunita.rai@test.local', HTTP_HOST='testserver')
    assert outbox.outbox[0].body.count('https://hr.example.com/reset-password#token=') == 1


# ---------------------------------------------------------------- the request form

def test_known_and_unknown_addresses_get_the_same_answer_and_only_the_owner_gets_mail(company, mail_on, forgot):
    u = person(company, 'sunita.rai@test.local')
    a = forgot('Sunita.Rai@test.local', ip='203.0.113.10')
    b = forgot('nobody-here@test.local', ip='203.0.113.11')
    assert (a.status_code, a.content, a['Content-Type']) == (b.status_code, b.content, b['Content-Type'])
    assert a.status_code == 200 and a.json() == recovery_api.FORGOT_ANSWER
    assert [m.to for m in outbox.outbox] == [['sunita.rai@test.local']]
    message = outbox.outbox[0]
    assert message.subject == 'Reset your Hajiri password' and 'within 30 minutes' in message.body
    assert message.body.count('http://testserver/reset-password#token=') == 1
    token = link_token(message)
    assert len(token) >= 40
    # Stored only as a hash, issued against the current password, for 30 minutes, and never in the outbox or the log.
    row = one('SELECT user_id, purpose, created_by, expires_at - created_at AS ttl FROM password_reset_token '
              'WHERE token_hash = %s', [sha256_hex(token)])
    assert str(row['user_id']) == u.id and row['purpose'] == 'self' and row['created_by'] is None
    assert row['ttl'].total_seconds() == 30 * 60
    nowhere_in_clear(token)
    assert audit_actions(u.id)[-1] == 'password_reset_requested'
    # Both requests were counted for their network; nothing was changed on the account.
    assert one("SELECT count(*)::int AS n FROM rate_limit_event WHERE scope = 'password_reset'")['n'] == 4
    assert auth.login('sunita.rai@test.local', PW).token


def test_the_form_takes_as_long_for_unknown_addresses_as_for_real_ones(company, mail_on, forgot, monkeypatch):
    monkeypatch.setattr(recovery_api, 'FORGOT_MIN_SECONDS', REAL_FLOOR)
    for i in range(5):
        person(company, f'timing{i}@test.local')

    def timed(email, ip):
        t = time.perf_counter()
        r = forgot(email, ip=ip)
        return r, time.perf_counter() - t

    known, unknown = [], []
    for i in range(5):
        r1, t1 = timed(f'timing{i}@test.local', f'198.51.100.{i + 1}')
        r2, t2 = timed(f'nobody{i}@test.local', f'198.51.100.{i + 101}')
        assert r1.content == r2.content
        known.append(t1)
        unknown.append(t2)
    assert len(outbox.outbox) == 5
    assert min(known + unknown) >= REAL_FLOOR
    gap = abs(statistics.median(known) - statistics.median(unknown))
    assert gap < max(0.025, 0.35 * statistics.median(unknown)), (statistics.median(known), statistics.median(unknown))


def test_the_form_is_throttled_per_network_with_the_same_answer_for_everyone(company, mail_on, forgot):
    person(company, 'sunita.rai@test.local')
    for i in range(recovery_api.FORGOT_PER_NETWORK):
        assert forgot(f'probe{i}@test.local', ip='192.0.2.50').status_code == 200
    known, unknown = forgot('sunita.rai@test.local', ip='192.0.2.50'), forgot('nobody@test.local', ip='192.0.2.50')
    assert known.status_code == unknown.status_code == 429 and known.content == unknown.content
    assert outbox.outbox == []
    assert forgot('sunita.rai@test.local', ip='192.0.2.51').status_code == 200      # another network
    assert len(outbox.outbox) == 1


def test_an_address_gets_three_links_an_hour_and_only_the_newest_works(company, mail_on, forgot):
    person(company, 'sunita.rai@test.local')
    answers = {forgot('sunita.rai@test.local', ip=f'192.0.2.{i + 1}').content for i in range(5)}
    assert len(answers) == 1
    assert len(outbox.outbox) == 3
    tokens = [link_token(m) for m in outbox.outbox]
    assert [post(Client(), CHECK, {'token': t}).status_code for t in tokens] == [400, 400, 200]


def test_no_link_for_disabled_closed_or_undeliverable_accounts(company, mail_on, forgot):
    person(company, 'gone@test.local')
    execute("UPDATE app_user SET status = 'disabled' WHERE email = 'gone@test.local'")
    person(company, 'placeholder@hulas.test')
    answers = {forgot('gone@test.local').content, forgot('placeholder@hulas.test', ip='203.0.113.9').content}
    assert len(answers) == 1 and outbox.outbox == []
    assert one('SELECT count(*)::int AS n FROM password_reset_token')['n'] == 0


def test_the_form_refuses_other_sites_and_wants_json(company, mail_on):
    evil = post(Client(), FORGOT, {'email': 'a@test.local'}, HTTP_ORIGIN='https://evil.example')
    assert evil.status_code == 403
    form = Client().post(FORGOT, {'email': 'a@test.local'})
    assert form.status_code == 415
    assert post(Client(), RESET, {'token': 'x' * 43, 'newPassword': NEW_PW}, HTTP_ORIGIN='https://evil.example').status_code == 403


# ---------------------------------------------------------------- using a link

def test_a_link_works_once_and_signs_the_account_out_everywhere(company, mail_on, forgot):
    u = person(company, 'sunita.rai@test.local')
    session = auth.login(u.email, PW).token
    execute('UPDATE app_user SET failed_logins = 7 WHERE id = %s', [u.id])
    forgot(u.email)
    token = link_token(outbox.outbox[0])
    check = post(Client(), CHECK, {'token': token})
    assert check.status_code == 200 and check.json()['email'] == u.email and check.json()['expiresAt']
    # A password the policy refuses does not use the link up.
    weak = post(Client(), RESET, {'token': token, 'newPassword': 'short'})
    assert weak.status_code == 400 and 'at least 12' in weak.json()['error']
    named = post(Client(), RESET, {'token': token, 'newPassword': 'sunita-loves-tea-1990'})
    assert named.status_code == 400 and 'name' in named.json()['error']
    ok = post(Client(), RESET, {'token': token, 'newPassword': NEW_PW})
    assert ok.status_code == 200 and ok.json() == {'ok': True} and auth.SESSION_COOKIE not in ok.cookies
    assert Client().get('/api/v1/auth/me', **bearer(session)).status_code == 401
    assert post(Client(), LOGIN, {'email': u.email, 'password': PW}).status_code == 401
    assert post(Client(), LOGIN, {'email': u.email, 'password': NEW_PW}).status_code == 200
    again = post(Client(), RESET, {'token': token, 'newPassword': 'another-fresh-passphrase'})
    assert again.status_code == 400 and 'no longer works' in again.json()['error']
    assert post(Client(), CHECK, {'token': token}).status_code == 400
    assert {'password_reset_requested', 'password_reset'} <= set(audit_actions(u.id))
    entry = one("SELECT actor_id, after FROM audit_log WHERE action = 'password_reset' AND row_id = %s", [u.id])
    assert str(entry['actor_id']) == u.id and entry['after'] == {'method': 'email'}
    told = one("SELECT count(*)::int AS n FROM notification_outbox WHERE template = 'security.password_reset' AND user_id = %s",
               [u.id])
    assert told['n'] == 2          # in the app and by e-mail, with no link in either
    assert one('SELECT failed_logins, must_change_password FROM app_user WHERE id = %s', [u.id]) == \
        {'failed_logins': 0, 'must_change_password': False}
    nowhere_in_clear(token)


def test_a_link_expires_and_dies_with_any_password_change(company, mail_on, forgot):
    u = person(company, 'sunita.rai@test.local')
    forgot(u.email, ip='192.0.2.1')
    expired = link_token(outbox.outbox[-1])
    execute("UPDATE password_reset_token SET created_at = now() - interval '2 hours', expires_at = now() - interval '90 minutes'")
    assert post(Client(), CHECK, {'token': expired}).status_code == 400
    # The person changes the password themselves: the open link is revoked.
    forgot(u.email, ip='192.0.2.2')
    changed = link_token(outbox.outbox[-1])
    auth.change_password(u.id, PW, 'my-own-new-passphrase')
    assert post(Client(), CHECK, {'token': changed}).status_code == 400
    # Any other change of the stored hash (a rehash, an operator, ...) kills it too, revoked or not.
    forgot(u.email, ip='192.0.2.3')
    other = link_token(outbox.outbox[-1])
    execute("UPDATE app_user SET password_hash = password_hash || 'x' WHERE id = %s", [u.id])
    assert one('SELECT revoked_at FROM password_reset_token WHERE token_hash = %s', [sha256_hex(other)])['revoked_at'] is None
    assert post(Client(), RESET, {'token': other, 'newPassword': NEW_PW}).status_code == 400


def test_two_step_sign_in_is_still_needed_after_a_reset_and_old_second_steps_die(company, mail_on, forgot):
    u = person(company, 'sunita.rai@test.local')
    secret = auth.begin_setup(u)['secret']
    codes = auth.confirm_setup(u, totp_at(secret, time.time() - 30))
    pending = post(Client(), LOGIN, {'email': u.email, 'password': PW}).json()['challenge']
    forgot(u.email)
    assert post(Client(), RESET, {'token': link_token(outbox.outbox[0]), 'newPassword': NEW_PW}).status_code == 200
    # The second step started with the old password cannot be finished, even with a good code.
    late = post(Client(), '/api/v1/auth/login/2fa', {'challenge': pending, 'code': codes[0]})
    assert late.status_code == 401
    r = post(Client(), LOGIN, {'email': u.email, 'password': NEW_PW})
    assert r.status_code == 200 and r.json()['twoFactorRequired'] is True and auth.SESSION_COOKIE not in r.cookies
    status = auth.two_factor_status(auth.resolve_session(
        post(Client(), '/api/v1/auth/login/2fa', {'challenge': r.json()['challenge'], 'code': codes[1],
                                                  'returnToken': True}, HTTP_SEC_FETCH_SITE=None).json()['token']))
    assert status.enabled is True and status.recovery_codes_left == 9


def test_unusable_links_are_counted_per_network(company, mail_on):
    for i in range(recovery_api.BAD_LINKS_PER_NETWORK):
        bad = post(Client(), CHECK, {'token': f'not-a-real-token-{i:03d}-xxxxxxxx'}, REMOTE_ADDR='192.0.2.77')
        assert bad.status_code == 400
    assert post(Client(), CHECK, {'token': 'not-a-real-token-xxxxxxxxxxxxx'}, REMOTE_ADDR='192.0.2.77').status_code == 429
    assert post(Client(), RESET, {'token': 'not-a-real-token-xxxxxxxxxxxxx', 'newPassword': NEW_PW},
                REMOTE_ADDR='192.0.2.77').status_code == 429
    assert post(Client(), CHECK, {'token': 'not-a-real-token-xxxxxxxxxxxxx'}, REMOTE_ADDR='192.0.2.78').status_code == 400


# ---------------------------------------------------------------- HR and administrators

def test_hr_gives_a_temporary_password_shown_once_that_must_be_changed(company):
    hr = browser(person(company, 'hr.desk@test.local', ['hr']))
    worker = person(company, 'bikash.worker@test.local')
    session = auth.login(worker.email, PW).token
    r = admin_reset(hr, worker)
    assert r.status_code == 200 and r['Cache-Control'] == 'private, no-store'
    body = r.json()
    temp = body['temporaryPassword']
    assert body['method'] == 'temporary' and TEMPORARY.match(temp) and body['expiresAt']
    assert body['user'] == {'id': worker.id, 'name': worker.name, 'email': worker.email} and 'resetUrl' not in body
    assert Client().get('/api/v1/auth/me', **bearer(session)).status_code == 401           # signed out everywhere
    assert post(Client(), LOGIN, {'email': worker.email, 'password': PW}).status_code == 401  # the old password is gone
    row = one('SELECT must_change_password, password_expires_at FROM app_user WHERE id = %s', [worker.id])
    left = (row['password_expires_at'] - datetime.now(timezone.utc)).total_seconds()
    assert row['must_change_password'] is True and 23 * 3600 < left <= 24 * 3600
    signed = post(Client(), LOGIN, {'email': worker.email, 'password': temp})
    assert signed.status_code == 200 and signed.json()['user']['mustChangePassword'] is True
    # One sign-in: the next one with it is refused, while the session it opened can still choose the password.
    again = post(Client(), LOGIN, {'email': worker.email, 'password': temp})
    assert again.status_code == 401 and again.json() == {'error': auth.TEMPORARY_PASSWORD_EXPIRED}
    opened = signed.cookies[auth.SESSION_COOKIE].value
    entry = one("SELECT actor_id, after FROM audit_log WHERE action = 'password_reset' AND row_id = %s", [worker.id])
    assert entry['after']['method'] == 'temporary' and entry['after']['reason'].startswith('Forgot it')
    nowhere_in_clear(temp)
    assert one("SELECT body FROM notification_outbox WHERE template = 'security.password_reset' AND user_id = %s LIMIT 1",
               [worker.id])['body'].startswith('Hr Desk reset the password')
    # The person chooses their own in that session; the expiry goes with the temporary password.
    changed = post(Client(), '/api/v1/auth/change-password', {'currentPassword': temp, 'newPassword': NEW_PW}, **bearer(opened))
    assert changed.status_code == 200, changed.content
    assert one('SELECT password_expires_at FROM app_user WHERE id = %s', [worker.id])['password_expires_at'] is None
    assert post(Client(), LOGIN, {'email': worker.email, 'password': NEW_PW}).json()['user']['mustChangePassword'] is False


def test_an_expired_temporary_password_says_so_only_after_the_right_password(company):
    admin = browser(person(company, 'boss@test.local', ['admin']))
    worker = person(company, 'bikash.worker@test.local')
    temp = admin_reset(admin, worker).json()['temporaryPassword']
    execute("UPDATE app_user SET password_expires_at = now() - interval '1 minute' WHERE id = %s", [worker.id])
    right = post(Client(), LOGIN, {'email': worker.email, 'password': temp})
    assert right.status_code == 401 and right.json() == {'error': auth.TEMPORARY_PASSWORD_EXPIRED}
    wrong = post(Client(), LOGIN, {'email': worker.email, 'password': 'not-the-temporary-one'})
    assert wrong.json() == {'error': 'invalid email or password'}


def test_hr_hands_over_a_single_use_link_and_the_old_password_stops_at_once(company):
    hr = browser(person(company, 'hr.desk@test.local', ['hr']))
    worker = person(company, 'bikash.worker@test.local')
    r = admin_reset(hr, worker, method='link')
    assert r.status_code == 200 and 'temporaryPassword' not in r.json()
    url = r.json()['resetUrl']
    assert url.startswith('http://testserver/reset-password#token=')
    token = token_of(url)
    row = one('SELECT purpose, created_by, expires_at - created_at AS ttl FROM password_reset_token WHERE token_hash = %s',
              [sha256_hex(token)])
    assert row['purpose'] == 'admin' and row['created_by'] is not None and row['ttl'].total_seconds() == 24 * 3600
    assert post(Client(), LOGIN, {'email': worker.email, 'password': PW}).status_code == 401
    assert post(Client(), CHECK, {'token': token}).json()['email'] == worker.email
    assert post(Client(), RESET, {'token': token, 'newPassword': NEW_PW}).status_code == 200
    assert post(Client(), RESET, {'token': token, 'newPassword': 'another-fresh-passphrase'}).status_code == 400
    signed = post(Client(), LOGIN, {'email': worker.email, 'password': NEW_PW})
    assert signed.status_code == 200 and signed.json()['user']['mustChangePassword'] is False
    entry = one("SELECT after FROM audit_log WHERE action = 'password_reset' AND row_id = %s ORDER BY id DESC LIMIT 1",
                [worker.id])
    assert entry['after']['method'] == 'link' and entry['after']['issuedBy']
    nowhere_in_clear(token)
    # A second reset by HR revokes a link that was not used yet.
    second = token_of(admin_reset(hr, worker, method='link').json()['resetUrl'])
    admin_reset(hr, worker, method='temporary')
    assert post(Client(), CHECK, {'token': second}).status_code == 400


def test_who_may_reset_whom_in_one_company(company):
    hr_user = person(company, 'hr.desk@test.local', ['hr'])
    admin_user = person(company, 'boss@test.local', ['admin'])
    hr, admin = browser(hr_user), browser(admin_user)
    other_admin = person(company, 'deputy@test.local', ['admin'])
    peer = person(company, 'hr.peer@test.local', ['hr'])
    payroll = person(company, 'pay.clerk@test.local', ['employee', 'payroll_admin'])
    exec_ = person(company, 'md.office@test.local', ['executive'])
    worker = person(company, 'bikash.worker@test.local')
    boss = person(company, 'line.boss@test.local', ['manager', 'employee'])
    for target in (other_admin, peer, payroll, exec_):
        r = admin_reset(hr, target)
        assert r.status_code == 403 and 'only an administrator' in r.json()['error'], target.email
        assert audit_actions(target.id)[-1] == 'refused'
    for target in (worker, boss):
        assert admin_reset(hr, target).status_code == 200, target.email
    for target in (other_admin, peer, payroll):
        assert admin_reset(admin, target).status_code == 200, target.email
    me = admin_reset(admin, admin_user)
    assert me.status_code == 400 and 'your own password' in me.json()['error']
    assert admin_reset(hr, hr_user).status_code == 400
    staff = browser(person(company, 'staff@test.local'))
    assert admin_reset(staff, worker).json() == {'error': 'requires role hr'}
    gone = person(company, 'gone@test.local')
    execute("UPDATE app_user SET status = 'disabled' WHERE id = %s", [gone.id])
    assert admin_reset(hr, gone).status_code == 400
    assert post(hr, '/api/v1/auth/users/00000000-0000-7000-8000-00000000dead/password/reset',
                {'method': 'temporary', 'reason': 'test'}).status_code == 404
    assert admin_reset(hr, worker, method='email').status_code == 400
    assert admin_reset(hr, worker, reason='x').status_code == 400
    # The Users page shows the action where the server would allow it.
    listed = {u['email']: u['can_reset_password'] for u in hr.get('/api/v1/auth/users').json()['users']}
    assert listed[worker.email] and listed[boss.email]
    assert not any(listed[e] for e in (other_admin.email, peer.email, payroll.email, exec_.email, hr_user.email, gone.email))


def test_a_reset_by_hr_never_touches_two_step_sign_in(company):
    hr = browser(person(company, 'hr.desk@test.local', ['hr']))
    worker = person(company, 'bikash.worker@test.local')
    secret = auth.begin_setup(worker)['secret']
    auth.confirm_setup(worker, totp_at(secret, time.time() - 30))
    temp = admin_reset(hr, worker).json()['temporaryPassword']
    r = post(Client(), LOGIN, {'email': worker.email, 'password': temp})
    assert r.status_code == 200 and r.json()['twoFactorRequired'] is True and auth.SESSION_COOKIE not in r.cookies
    assert one('SELECT totp_enabled_at IS NOT NULL AS on, (SELECT count(*)::int FROM user_recovery_code WHERE user_id = %s) AS codes '
               'FROM app_user WHERE id = %s', [worker.id, worker.id]) == {'on': True, 'codes': 10}
    # The password step alone does not use the temporary password up (a wrong code costs nothing); the session does.
    second = post(Client(), LOGIN, {'email': worker.email, 'password': temp}).json()['challenge']
    done = post(Client(), '/api/v1/auth/login/2fa', {'challenge': second, 'code': totp_at(secret, time.time())})
    assert done.status_code == 200 and done.json()['user']['mustChangePassword'] is True
    assert post(Client(), LOGIN, {'email': worker.email, 'password': temp}).json() == {'error': auth.TEMPORARY_PASSWORD_EXPIRED}


def test_a_reset_ends_sessions_opened_with_the_employee_code_and_leaves_the_sign_in_pin(company):
    from tests.web.factories import make_employee, make_user
    hr = browser(person(company, 'hr.desk@test.local', ['hr']))
    e = make_employee(company, code='W0042', name='Ram Worker')
    worker = make_user(company, employee=e, email='ram.worker@test.local')
    pin = post(hr, f'/api/v1/workforce/employees/{e.id}/sign-in-pin').json()['pin']

    def by_code(secret):
        return post(Client(), '/api/v1/auth/login/code', {'employeeCode': 'W0042', 'secret': secret})

    opened = [by_code(secret).cookies[auth.SESSION_COOKIE].value for secret in (pin, PW)]
    temp = admin_reset(hr, worker).json()['temporaryPassword']
    assert [Client().get('/api/v1/auth/me', **bearer(t)).status_code for t in opened] == [401, 401]
    # The temporary password works with the employee code too, once.
    first = by_code(temp)
    assert first.status_code == 200 and first.json()['user']['mustChangePassword'] is True
    assert by_code(temp).json() == {'error': auth.TEMPORARY_PASSWORD_EXPIRED}
    assert by_code(PW).status_code == 401
    # The sign-in PIN is HR's other secret for this account: a password reset leaves it as it is.
    assert by_code(pin).status_code == 200


def test_the_last_administrator_who_can_sign_in_is_never_reset(company, monkeypatch):
    from hajiri.core import users
    admin = browser(person(company, 'boss@test.local', ['admin']))
    other = person(company, 'deputy@test.local', ['admin'])
    monkeypatch.setattr(users, 'admins_who_could_sign_in', lambda company_id, exclude_user=None: 0)
    r = admin_reset(admin, other)
    assert r.status_code == 400 and 'last administrator' in r.json()['error']
    assert post(Client(), LOGIN, {'email': other.email, 'password': PW}).status_code == 200


def test_resets_and_refusals_never_store_the_secret_in_the_audit_log(company):
    admin = browser(person(company, 'boss@test.local', ['admin']))
    worker = person(company, 'bikash.worker@test.local')
    temp = admin_reset(admin, worker).json()['temporaryPassword']
    link = token_of(admin_reset(admin, worker, method='link').json()['resetUrl'])
    entries = rows("SELECT after::text AS after FROM audit_log WHERE action = 'password_reset' AND row_id = %s", [worker.id])
    assert len(entries) == 2 and not any(temp in e['after'] or link in e['after'] for e in entries)
    assert recovery.reset_url('https://x', 'abc') == 'https://x/reset-password#token=abc'
