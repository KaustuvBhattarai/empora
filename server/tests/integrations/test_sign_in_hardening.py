"""
Phase 2 WP4 regression tests for sign-in (docs/security/remediation/WP4-WP5-auth-deploy.md): the trusted client address
and shared limiter (SEC-A-08), login CSRF (SEC-A-11), enumeration (SEC-A-14), two-step sign-in for heads (SEC-A-15),
the CSRF model for cookie writes (SEC-A-25), the opt-in token (SEC-A-26), and the proxy scheme (SEC-B-11).
Each test fails on the Phase 1 code, except two guards: the limit constant, and Secure cookies with HSTS when the
HTTPS settings are on (HTTPS_ONLY itself is tested in tests/web/test_deploy_hardening.py).
"""
import json
import statistics
import threading
import time

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import Client

from empora.core import auth
from tests.core.fixtures import PW, bearer
from tests.support.sql import execute, one

LOGIN = '/api/v1/auth/login'
NOT_A_BROWSER = {'HTTP_SEC_FETCH_SITE': None}
WRONG = 'wrong-password-123'
MAX_FAILURES_PER_IP = 30     # failed sign-ins per client network in 15 minutes (auth_api.MAX_FAILURES_PER_IP)


# The Phase 2 modules are imported inside the tests, so this file also runs (and fails) against the Phase 1 code.
def parse_trusted_proxies(value):
    from empora.core.net import parse_trusted_proxies as parse
    return parse(value)


def client_address(request):
    from empora.core.net import client_address as address
    return address(request)


def client_network(ip):
    from empora.core.net import client_network as network
    return network(ip)


def counted(scope):
    from empora.db.models import RateLimitEvent
    return RateLimitEvent.objects.filter(scope=scope).count()


def test_the_per_network_limit_is_thirty():
    """Guard: this file's constant is the endpoint's."""
    from empora.integrations.auth_api import MAX_FAILURES_PER_IP as configured
    assert configured == MAX_FAILURES_PER_IP


def post(c, path, body=None, **extra):
    return c.post(path, json.dumps(body or {}), content_type='application/json', **extra)


def make_user(demo, email, roles=('employee',), **kw):
    return auth.create_user(company_id=demo['company_id'], email=email, name=email, password=PW, roles=list(roles), **kw)


def _request(**meta):
    from django.test import RequestFactory
    return RequestFactory().get('/', **meta)


# ---------------------------------------------------------------- SEC-A-08: client address behind trusted proxies

def test_client_address_believes_forwarded_for_only_from_trusted_proxies(settings):
    settings.TRUSTED_PROXIES = ()
    # Phase 1 trusted the first X-Forwarded-For hop from loopback; nothing is trusted by default now.
    assert client_address(_request(REMOTE_ADDR='127.0.0.1', HTTP_X_FORWARDED_FOR='203.0.113.7')) == '127.0.0.1'
    settings.TRUSTED_PROXIES = parse_trusted_proxies('10.0.0.5, 10.0.1.0/24')
    via = dict(REMOTE_ADDR='10.0.0.5')
    assert client_address(_request(**via, HTTP_X_FORWARDED_FOR='203.0.113.7')) == '203.0.113.7'
    # A client's own (spoofed) hops sit left of what the proxy appended: the right-most untrusted hop wins.
    assert client_address(_request(**via, HTTP_X_FORWARDED_FOR='1.2.3.4, 203.0.113.7')) == '203.0.113.7'
    assert client_address(_request(**via, HTTP_X_FORWARDED_FOR='203.0.113.7, 10.0.1.9')) == '203.0.113.7'
    assert client_address(_request(**via, HTTP_X_FORWARDED_FOR='[2001:db8::7]:4431')) == '2001:db8::7'
    assert client_address(_request(**via)) == '10.0.0.5'
    assert client_address(_request(REMOTE_ADDR='198.51.100.1', HTTP_X_FORWARDED_FOR='203.0.113.7')) == '198.51.100.1'
    assert client_network('2001:db8:1:2:aaaa::1') == client_network('2001:db8:1:2:ffff::9') == '2001:db8:1:2::/64'
    assert client_network('::ffff:198.51.100.1') == '198.51.100.1'


@pytest.mark.parametrize('value', ['*', '0.0.0.0/0', '::/0', 'proxy.local', 'any'])
def test_a_wildcard_or_bad_trusted_proxy_is_refused_at_start_up(value):
    with pytest.raises(ImproperlyConfigured):
        parse_trusted_proxies(value)


def test_thirty_failures_from_one_client_behind_the_proxy_do_not_block_another(demo, settings):
    settings.TRUSTED_PROXIES = parse_trusted_proxies('10.0.0.5')
    make_user(demo, 'y@test.local')
    proxy = dict(REMOTE_ADDR='10.0.0.5')
    for i in range(MAX_FAILURES_PER_IP):
        post(Client(), LOGIN, {'email': f'guess{i}@test.local', 'password': WRONG}, HTTP_X_FORWARDED_FOR='203.0.113.7', **proxy)
    blocked = post(Client(), LOGIN, {'email': 'y@test.local', 'password': PW}, HTTP_X_FORWARDED_FOR='203.0.113.7', **proxy)
    assert blocked.status_code == 429
    ok = post(Client(), LOGIN, {'email': 'y@test.local', 'password': PW}, HTTP_X_FORWARDED_FOR='203.0.113.8', **proxy)
    assert ok.status_code == 200
    # A client that is not the proxy cannot pick another address with the header.
    for i in range(MAX_FAILURES_PER_IP):
        post(Client(), LOGIN, {'email': f'x{i}@test.local', 'password': WRONG}, REMOTE_ADDR='198.51.100.1')
    dodge = post(Client(), LOGIN, {'email': 'y@test.local', 'password': PW}, REMOTE_ADDR='198.51.100.1',
                 HTTP_X_FORWARDED_FOR='203.0.113.99')
    assert dodge.status_code == 429


def test_rotating_through_an_ipv6_prefix_does_not_escape_the_limit(demo):
    for i in range(MAX_FAILURES_PER_IP):
        post(Client(), LOGIN, {'email': f'g{i}@test.local', 'password': WRONG}, REMOTE_ADDR=f'2001:db8:5:6::{i + 1:x}')
    assert post(Client(), LOGIN, {'email': 'g@test.local', 'password': WRONG}, REMOTE_ADDR='2001:db8:5:6::ffff').status_code == 429
    assert post(Client(), LOGIN, {'email': 'g@test.local', 'password': WRONG}, REMOTE_ADDR='2001:db8:5:7::1').status_code == 401


def test_one_account_from_one_network_is_refused_after_ten_even_with_the_right_password(demo):
    make_user(demo, 'target@test.local')
    attacker = dict(REMOTE_ADDR='198.51.100.20')
    for _ in range(10):
        assert post(Client(), LOGIN, {'email': 'target@test.local', 'password': WRONG}, **attacker).status_code == 401
    right = post(Client(), LOGIN, {'email': 'target@test.local', 'password': PW}, **attacker)
    assert (right.status_code, right.json()) == (401, {'error': 'invalid email or password'})
    # The owner, where they signed in before, is not locked out by the attacker.
    owner = dict(REMOTE_ADDR='10.20.30.40')
    execute("INSERT INTO session (token_hash, user_id, expires_at, ip) SELECT 'known-place', id, now(), '10.20.30.40' "
            "FROM app_user WHERE email = 'target@test.local'")
    assert post(Client(), LOGIN, {'email': 'target@test.local', 'password': PW}, **owner).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_the_limit_is_shared_by_every_process_through_the_database():
    """Two connections stand for two web processes: what one counts, the other sees (Phase 1 kept it per process)."""
    def guesses(n):
        try:
            for i in range(n):
                post(Client(), LOGIN, {'email': f'p{i}@test.local', 'password': WRONG}, REMOTE_ADDR='198.51.100.77')
        finally:
            connection.close()

    t = threading.Thread(target=guesses, args=(MAX_FAILURES_PER_IP,))
    t.start()
    t.join()
    assert counted('login_address') == MAX_FAILURES_PER_IP
    assert post(Client(), LOGIN, {'email': 'p@test.local', 'password': WRONG}, REMOTE_ADDR='198.51.100.77').status_code == 429


# ---------------------------------------------------------------- SEC-A-14: no enumeration

def test_known_and_unknown_accounts_get_the_same_answer_writes_and_time(demo, monkeypatch):
    make_user(demo, 'known@test.local')
    from empora.core import crypto
    calls = []
    real = crypto.verify_password
    monkeypatch.setattr(auth, 'verify_password', lambda *a, **k: (calls.append(1), real(*a, **k))[1])

    def attempt(email, ip):
        t = time.perf_counter()
        r = post(Client(), LOGIN, {'email': email, 'password': WRONG}, REMOTE_ADDR=ip)
        return r, time.perf_counter() - t

    a, _ = attempt('known@test.local', '198.51.100.31')
    b, _ = attempt('nobody@test.local', '198.51.100.32')
    assert (a.status_code, a.json()) == (b.status_code, b.json()) == (401, {'error': 'invalid email or password'})
    assert len(calls) == 2           # the password is checked in both cases (a dummy hash for the unknown address)
    for scope in ('login_address', 'login_account'):
        assert counted(scope) == 2
    known, unknown = [], []
    for i in range(8):
        known.append(attempt('known@test.local', f'198.51.101.{i}')[1])
        unknown.append(attempt(f'nobody{i}@test.local', f'198.51.102.{i}')[1])
    gap = abs(statistics.median(known) - statistics.median(unknown))
    assert gap < max(0.025, 0.35 * statistics.median(unknown)), (statistics.median(known), statistics.median(unknown))


# ---------------------------------------------------------------- SEC-A-11: login CSRF

def test_a_cross_site_form_post_cannot_sign_a_browser_in(demo, settings):
    settings.CORS_ORIGINS = 'http://localhost:5173'
    make_user(demo, 'victim@test.local')
    form = {'email': 'victim@test.local', 'password': PW}
    evil = Client().post(LOGIN, form, HTTP_ORIGIN='http://evil.example', HTTP_SEC_FETCH_SITE='cross-site')
    assert evil.status_code == 403 and auth.SESSION_COOKIE not in evil.cookies
    assert evil.json() == {'error': 'cross-site request refused'}
    assert post(Client(), LOGIN, form, HTTP_ORIGIN='http://evil.example').status_code == 403
    assert post(Client(), LOGIN, form, HTTP_ORIGIN='null').status_code == 403
    assert post(Client(), LOGIN, form, HTTP_SEC_FETCH_SITE='cross-site').status_code == 403
    # JSON only, even from this site: a form cannot send it without a CORS preflight.
    assert Client().post(LOGIN, form, HTTP_ORIGIN='http://testserver').status_code == 415
    ok = post(Client(), LOGIN, form, HTTP_ORIGIN='http://testserver')
    assert ok.status_code == 200 and auth.SESSION_COOKIE in ok.cookies
    assert post(Client(), LOGIN, form, HTTP_ORIGIN='http://localhost:5173').status_code == 200   # a CORS origin
    assert post(Client(), LOGIN, form, **NOT_A_BROWSER).status_code == 200                       # an integration


def test_the_second_step_has_the_same_origin_check(demo):
    r = post(Client(), '/api/v1/auth/login/2fa', {'challenge': 'x' * 30, 'code': '123456'}, HTTP_ORIGIN='http://evil.example')
    assert r.status_code == 403
    assert Client().post('/api/v1/auth/login/2fa', {'challenge': 'x' * 30, 'code': '123456'}).status_code == 415


# ---------------------------------------------------------------- SEC-A-25: cookie writes must name their origin

def test_cookie_writes_need_an_origin_or_same_origin_fetch_metadata(demo):
    make_user(demo, 'writer@test.local')
    c = Client()
    assert post(c, LOGIN, {'email': 'writer@test.local', 'password': PW}).status_code == 200
    path = '/api/v1/auth/sessions/revoke-others'
    refused = [
        {'HTTP_SEC_FETCH_SITE': None},                                                        # neither header
        {'HTTP_SEC_FETCH_SITE': None, 'HTTP_REFERER': 'http://testserver/me'},                  # Referer alone
        {'HTTP_ORIGIN': 'null', 'HTTP_REFERER': 'http://testserver/me'},                        # Origin: null
        {'HTTP_SEC_FETCH_SITE': 'cross-site'},
        {'HTTP_SEC_FETCH_SITE': 'same-site'},
        {'HTTP_REFERER': 'http://evil.example/page'},
        {'HTTP_ORIGIN': 'http://testserver.evil.example'},
    ]
    for headers in refused:
        r = post(c, path, **headers)
        assert (r.status_code, r.json()) == (403, {'error': 'cross-site request refused'}), headers
    assert post(c, path, HTTP_SEC_FETCH_SITE='same-origin').status_code == 200
    assert post(c, path, HTTP_ORIGIN='http://testserver', HTTP_SEC_FETCH_SITE=None).status_code == 200
    assert c.get('/api/v1/auth/me', HTTP_SEC_FETCH_SITE=None).status_code == 200       # reads are not affected


def test_a_trusted_origin_may_write_with_the_cookie(demo, settings):
    settings.CSRF_TRUSTED_ORIGINS = ['https://hr.example.com']
    make_user(demo, 'trusted@test.local')
    c = Client()
    post(c, LOGIN, {'email': 'trusted@test.local', 'password': PW})
    assert post(c, '/api/v1/auth/sessions/revoke-others', HTTP_ORIGIN='https://hr.example.com').status_code == 200


# ---------------------------------------------------------------- SEC-A-26: the token only on request

def test_the_login_body_has_no_token_unless_a_client_asks_for_it(demo):
    make_user(demo, 'tok@test.local')
    body = {'email': 'tok@test.local', 'password': PW}
    assert 'token' not in post(Client(), LOGIN, body).json()                              # the web app
    assert 'token' not in post(Client(), LOGIN, body, **NOT_A_BROWSER).json()              # did not ask
    assert 'token' not in post(Client(), LOGIN, {**body, 'returnToken': True}).json()      # a browser asking
    asked = post(Client(), LOGIN, {**body, 'returnToken': True}, **NOT_A_BROWSER)
    assert Client().get('/api/v1/auth/me', **bearer(asked.json()['token'])).status_code == 200
    assert auth.SESSION_COOKIE in asked.cookies


# ---------------------------------------------------------------- SEC-A-15: two-step sign-in for heads

def test_heads_must_set_up_two_step_sign_in_where_managers_must(demo):
    from empora.db.models import OrgUnit
    from tests.web.factories import require_two_factor_for
    from empora.db.models import Company
    co = Company.objects.get(pk=demo['company_id'])
    require_two_factor_for(co, 'manager')
    head = make_user(demo, 'head@test.local', ('employee',), employee_id=demo['ram'])
    OrgUnit.objects.create(company=co, kind='department', code='OPS', name_en='Operations', head_employee_id=demo['ram'])
    r = auth.login('head@test.local', PW)
    assert 'manager' in r.user.roles and r.user.must_set_up_two_factor is True
    assert auth.resolve_session(r.token).must_set_up_two_factor is True
    assert auth.two_factor_status(auth.resolve_session(r.token)).required is True
    assert head.must_set_up_two_factor is False                     # created before becoming head
    blocked = Client().get('/api/v1/employees', **bearer(r.token))
    assert blocked.status_code == 403 and blocked.json() == {'error': auth.TWO_FACTOR_SETUP_MESSAGE}


# ---------------------------------------------------------------- SEC-B-11: the scheme behind a proxy

def test_x_forwarded_proto_counts_only_from_a_trusted_proxy(demo, settings):
    settings.SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    settings.TRUSTED_PROXIES = parse_trusted_proxies('10.0.0.5')
    settings.ALLOWED_HOSTS = ['hr.example.com']
    make_user(demo, 'tls@test.local')
    https = dict(HTTP_HOST='hr.example.com', HTTP_X_FORWARDED_PROTO='https', HTTP_ORIGIN='https://hr.example.com')
    c = Client()
    assert post(c, LOGIN, {'email': 'tls@test.local', 'password': PW}, REMOTE_ADDR='10.0.0.5', **https).status_code == 200
    # Behind the proxy the browser's https Origin matches: the write goes through.
    assert post(c, '/api/v1/auth/sessions/revoke-others', REMOTE_ADDR='10.0.0.5', **https).status_code == 200
    # The same header from any other peer is dropped: the request stays http and the https Origin is foreign.
    assert post(c, '/api/v1/auth/sessions/revoke-others', REMOTE_ADDR='198.51.100.3', **https).status_code == 403


def test_secure_settings_give_a_secure_session_cookie_and_hsts(demo, settings):
    """Guard: with the settings HTTPS_ONLY turns on, sign-in sets a Secure cookie and HSTS."""
    settings.SESSION_COOKIE_SECURE = True
    settings.SECURE_HSTS_SECONDS = 3600
    make_user(demo, 'secure@test.local')
    r = post(Client(), LOGIN, {'email': 'secure@test.local', 'password': PW}, secure=True)
    assert r.cookies[auth.SESSION_COOKIE]['secure'] is True
    assert r['Strict-Transport-Security'] == 'max-age=3600'
    assert one('SELECT count(*)::int AS n FROM session')['n'] == 1
