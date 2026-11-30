"""empora.core.recovery and its helpers (docs/security/remediation/account-recovery.md): temporary passwords, where reset
links point, which mail may carry a secret, the command-line reset, and the database rules of password_reset_token."""
import io
import logging
import re

import pytest
from django.core import mail as outbox
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import RequestFactory

from empora.core import auth, mail, recovery
from empora.core.crypto import password_policy_error
from tests.core.fixtures import PW
from tests.support.sql import execute, one
from tests.web.factories import audit_actions


def test_temporary_passwords_are_random_readable_and_pass_the_policy():
    seen = {recovery.temporary_password(context=('sunita.rai@test.local', 'Sunita Rai')) for _ in range(200)}
    assert len(seen) == 200
    for pw in seen:
        assert re.fullmatch(r'[a-km-np-z2-9]{4}(-[a-km-np-z2-9]{4}){3}', pw)
        assert not set(pw) & set('ilo01')
        assert password_policy_error(pw, context=('sunita.rai@test.local', 'Sunita Rai')) is None


def test_reset_links_point_at_the_public_address_or_at_an_exactly_named_host(settings):
    req = RequestFactory().get('/', HTTP_HOST='hr.acme.test')
    settings.ALLOWED_HOSTS = ['hr.acme.test', '192.168.1.10']
    settings.PUBLIC_URL = ''
    assert recovery.link_base(req, by_email=True) == 'http://hr.acme.test'
    for wildcard in (['*'], ['.acme.test'], ['hr.acme.test', '*']):
        settings.ALLOWED_HOSTS = wildcard
        assert recovery.link_base(req, by_email=True) is None
        # A link shown to HR on screen goes back to the address HR is using.
        assert recovery.link_base(req, by_email=False) == 'http://hr.acme.test'
    settings.PUBLIC_URL = 'https://hr.example.com'
    assert recovery.link_base(req, by_email=True) == 'https://hr.example.com'
    assert recovery.reset_url('https://hr.example.com', 'tok') == 'https://hr.example.com/reset-password#token=tok'


def test_only_real_mail_carries_a_secret(settings):
    settings.SMTP_URL = ''
    assert mail.outgoing_mail_configured() is False      # the console backend would print the link to the log
    settings.SMTP_URL = 'smtp://mail.invalid:587'
    assert mail.outgoing_mail_configured() is True
    assert mail.deliverable('ram@hulas.com.np') and mail.deliverable('ram@factory.local')
    for address in ('', None, 'no-at-sign', 'x@site.test', 'x@a.example', 'x@b.invalid', 'x@localhost.localhost',
                    'x@example.com', 'x@EXAMPLE.org'):
        assert not mail.deliverable(address), address


def test_a_failed_send_is_logged_without_the_address_or_the_body(settings, caplog, monkeypatch):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'

    def broken(self, fail_silently=False):
        raise ConnectionRefusedError('smtp down')
    monkeypatch.setattr('django.core.mail.EmailMessage.send', broken)
    with caplog.at_level(logging.WARNING, logger='empora.mail'):
        mail.send_in_background('Reset your Empora password', 'secret link https://x/#token=abc', 'someone@test.local')
        mail.wait_for_background_mail()
    text = caplog.text
    assert 'ConnectionRefusedError' in text and 'someone@test.local' not in text and 'token=abc' not in text


def test_a_message_is_sent_from_a_background_thread(settings):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    mail.send_in_background('Subject', 'Body', 'someone@test.local')
    mail.wait_for_background_mail()
    assert [(m.subject, m.to) for m in outbox.outbox] == [('Subject', ['someone@test.local'])]


def test_the_command_line_reset_is_audited_and_ends_every_way_in(demo):
    u = auth.create_user(company_id=demo['company_id'], email='cli@test.local', name='Cli', password=PW, roles=['employee'])
    token = auth.login(u.email, PW).token
    execute("INSERT INTO login_challenge (token_hash, user_id, expires_at) VALUES ('pending', %s, now() + interval '5 minutes')",
            [u.id])
    execute("""INSERT INTO password_reset_token (user_id, token_hash, password_fingerprint, purpose, expires_at)
               VALUES (%s, 'open-link', 'x', 'self', now() + interval '10 minutes')""", [u.id])
    execute("UPDATE app_user SET password_expires_at = now() + interval '1 hour' WHERE id = %s", [u.id])
    call_command('reset_password', '--email', u.email, '--password', 'tea-garden-monsoon-1979', stdout=io.StringIO())
    assert auth.resolve_session(token) is None
    assert one("SELECT used_at IS NOT NULL AS done FROM login_challenge WHERE token_hash = 'pending'")['done'] is True
    assert one("SELECT revoked_at IS NOT NULL AS done FROM password_reset_token WHERE token_hash = 'open-link'")['done'] is True
    assert one('SELECT password_expires_at FROM app_user WHERE id = %s', [u.id])['password_expires_at'] is None
    assert audit_actions(u.id)[-1] == 'password_reset'
    assert one("SELECT after FROM audit_log WHERE action = 'password_reset' AND row_id = %s", [u.id])['after'] == \
        {'method': 'command_line'}


def test_the_token_table_refuses_long_lived_reused_or_unattributed_links(demo):
    u = auth.create_user(company_id=demo['company_id'], email='rules@test.local', name='Rules', password=PW, roles=['hr'])
    base = "INSERT INTO password_reset_token (user_id, token_hash, password_fingerprint, purpose, created_by, expires_at"
    bad = [
        (base + ") VALUES (%s, 'a', 'x', 'self', NULL, now() + interval '25 hours')", [u.id]),           # over a day
        (base + ") VALUES (%s, 'b', 'x', 'self', NULL, now() - interval '1 minute')", [u.id]),           # already expired
        (base + ") VALUES (%s, 'c', 'x', 'admin', NULL, now() + interval '1 hour')", [u.id]),            # admin, by nobody
        (base + ") VALUES (%s, 'd', 'x', 'self', %s, now() + interval '1 hour')", [u.id, u.id]),         # self, by someone
        (base + ") VALUES (%s, 'e', 'x', 'other', NULL, now() + interval '1 hour')", [u.id]),
        (base + ", used_at, revoked_at) VALUES (%s, 'f', 'x', 'self', NULL, now() + interval '1 hour', now(), now())", [u.id]),
    ]
    for sql, args in bad:
        with pytest.raises(IntegrityError), transaction.atomic():
            execute(sql, args)
    execute(base + ") VALUES (%s, 'ok', 'x', 'admin', %s, now() + interval '24 hours')", [u.id, u.id])
    with pytest.raises(IntegrityError), transaction.atomic():
        execute(base + ") VALUES (%s, 'ok', 'x', 'self', NULL, now() + interval '1 hour')", [u.id])   # one row per token
