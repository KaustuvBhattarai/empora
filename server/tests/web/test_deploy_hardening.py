"""
Phase 2 WP5 regression tests (docs/security/remediation/WP4-WP5-auth-deploy.md): headers, generic database errors and
safeNext-style links (SEC-B-21), CSV edge cases (SEC-B-22), task links (SEC-A-27 note 9), the deployment checks
(SEC-B-11, SEC-C-02) and the gateway's hosts (SEC-B-19). Each test fails on the Phase 1 code, except the cases marked
as guards (behaviour Phase 1 already had and that must stay).
"""
import pytest
from django.core.checks import run_checks
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client, override_settings

from empora.core.errors import error_body, from_db_error
from empora.web.csv import csv_cell
from tests.support.sql import execute


@pytest.fixture
def build(tmp_path):
    (tmp_path / 'index.html').write_text('<!doctype html><div id="root"></div>')
    (tmp_path / 'sw.js').write_text('self.addEventListener("fetch", () => {})')
    with override_settings(FRONTEND_BUILD_DIR=tmp_path, WHITENOISE_ROOT=tmp_path):
        yield tmp_path


# ---------------------------------------------------------------- SEC-B-21: headers

@pytest.mark.parametrize('path', ['/', '/sw.js', '/api/v1/auth/me', '/health'])
def test_every_answer_limits_camera_and_location_to_this_site_and_refuses_framing(db, build, path):
    r = Client().get(path)
    policy = r['Permissions-Policy']
    assert 'camera=(self)' in policy and 'geolocation=(self)' in policy and 'microphone=()' in policy
    assert r['X-Frame-Options'] == 'DENY'


# ---------------------------------------------------------------- SEC-B-21: database errors

def _db_error(sql):
    with pytest.raises(DatabaseError) as e, transaction.atomic():
        execute(sql)
    return error_body(from_db_error(e.value))


def test_database_errors_name_no_constraint_table_or_operation(db):
    execute("INSERT INTO company (code, name_en) VALUES ('DUPX', 'A')")
    with pytest.raises(IntegrityError) as e, transaction.atomic():
        execute("INSERT INTO company (code, name_en) VALUES ('DUPX', 'B')")
    assert error_body(from_db_error(e.value)) == {'error': 'already exists'}
    from empora.core.audit import audit
    audit('probe', 'company')
    assert _db_error("UPDATE audit_log SET action = 'x'") == {
        'error': 'This record cannot be changed or deleted. Record a correction instead.'}
    assert _db_error("DO $$ BEGIN RAISE EXCEPTION 'table secret_stuff refused UPDATE'; END $$") == {'error': 'operation not allowed'}


def test_a_database_error_through_the_api_has_the_generic_body(db, settings):
    from empora.core.auth import create_user, login
    from empora.company_settings.demo import DEMO, seed_demo
    seed_demo()
    create_user(company_id=DEMO['company_id'], email='hr.db@test.local', name='HR', password='correct horse battery', roles=['hr'])
    token = login('hr.db@test.local', 'correct horse battery').token
    c = Client(HTTP_AUTHORIZATION=f'Bearer {token}')
    first = c.post('/api/v1/settings/branches', {'code': 'DUPB', 'nameEn': 'One'}, content_type='application/json')
    assert first.status_code == 201
    again = c.post('/api/v1/settings/branches', {'code': 'DUPB', 'nameEn': 'Two'}, content_type='application/json')
    assert again.status_code == 409 and 'constraint' not in again.json()


# ---------------------------------------------------------------- SEC-B-22: CSV edge cases

# '\t=1' and '\r=1' are guards: Phase 1 already neutralised a leading tab or CR.
@pytest.mark.parametrize('cell', [
    ' =1+1', '  @SUM(A1)', '\n=1+1', '\t=1', '\r=1', '　=1', ' +1',
    '＝HYPERLINK("http://evil.example")', '＋1', '－1', '＠x', '﹦x',
])
def test_formula_triggers_after_blanks_or_in_full_width_form_are_neutralised(cell):
    out = csv_cell(cell)
    assert out.lstrip('"').startswith("'"), (cell, out)


@pytest.mark.parametrize('cell, expected', [('-12.5', '-12.5'), ('42', '42'), ('plain text', 'plain text'),
                                            ('a = b', 'a = b'), ('x@y.z', 'x@y.z')])
def test_numbers_and_ordinary_text_are_unchanged(cell, expected):
    """Guard: the wider check must not touch numbers or ordinary text."""
    assert csv_cell(cell) == expected


# ---------------------------------------------------------------- SEC-A-27 note 9: task links

@pytest.mark.parametrize('link, ok', [
    ('/me/documents', True), ('/employees?tab=probation', True), ('/', True),
    # Phase 1 took these: a browser reads '//3232235777' as http://192.168.1.1 (a host written as one number) and
    # '//intranet-host' as that host.
    ('//3232235777/login', False), ('//intranet-host/x', False), ('//', False),
    # Refused before as well (a dot or a scheme is not allowed at all); kept as guards.
    ('//evil.example/x', False), ('///evil.example', False), ('https://evil.example', False), ('/\\evil.example', False),
])
def test_task_links_are_pages_of_this_site_only(link, ok):
    from empora.lifecycle.serializers import AddTaskIn
    s = AddTaskIn(data={'title': 'Sign the handbook', 'assigneeType': 'employee', 'link': link})
    assert s.is_valid() is ok, (link, s.errors)


# ---------------------------------------------------------------- SEC-B-11 / SEC-C-02: deployment checks

def _ids():
    return {m.id for m in run_checks(include_deployment_checks=False) if m.id.startswith('empora.')}


def test_forwarded_proto_without_trusted_proxies_is_flagged(settings):
    settings.SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    settings.TRUSTED_PROXIES = ()
    assert 'empora.W001' in _ids()
    from empora.core.net import parse_trusted_proxies
    settings.TRUSTED_PROXIES = parse_trusted_proxies('127.0.0.1')
    assert 'empora.W001' not in _ids()


def test_refused_or_unsigned_webhooks_are_flagged(monkeypatch):
    monkeypatch.setenv('PUSH_WEBHOOK_URL', 'http://push.example.com/hook')
    monkeypatch.delenv('PUSH_WEBHOOK_SECRET', raising=False)
    assert {'empora.W002', 'empora.W003'} <= _ids()
    monkeypatch.setenv('PUSH_WEBHOOK_URL', 'https://push.example.com/hook')
    monkeypatch.setenv('PUSH_WEBHOOK_SECRET', 'test-only')
    assert not {'empora.W002', 'empora.W003'} & _ids()


def test_https_only_switches_on_secure_cookies_redirect_and_hsts(monkeypatch):
    """Settings are read at start-up: load them again in a subprocess-free way with the environment set."""
    import importlib
    import config.settings as conf
    monkeypatch.setenv('HTTPS_ONLY', '1')
    try:
        fresh = importlib.reload(conf)
        assert fresh.SESSION_COOKIE_SECURE and fresh.SECURE_SSL_REDIRECT and fresh.SECURE_HSTS_SECONDS == 3600
        assert fresh.SECURE_PROXY_SSL_HEADER == ('HTTP_X_FORWARDED_PROTO', 'https')
    finally:
        monkeypatch.delenv('HTTPS_ONLY')
        importlib.reload(conf)


# ---------------------------------------------------------------- SEC-B-19: the gateway's hosts

def test_the_gateway_can_be_narrowed_to_its_own_addresses(monkeypatch, settings):
    from empora.gateway.wsgi import apply_gateway_settings
    monkeypatch.setenv('GATEWAY_ALLOWED_HOSTS', '192.168.10.5, gateway.lan')
    apply_gateway_settings()
    assert settings.ALLOWED_HOSTS == ['192.168.10.5', 'gateway.lan']
    monkeypatch.delenv('GATEWAY_ALLOWED_HOSTS')
    apply_gateway_settings()
    assert settings.ALLOWED_HOSTS == ['*']
