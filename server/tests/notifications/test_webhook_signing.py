"""
Phase 2 WP5 regression tests for outbound webhooks (SEC-C-02): signed with a per-endpoint secret over the timestamp and
the raw body, https only (loopback and listed hosts aside), never redirected. Each test fails on the Phase 1 code.
"""
import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from hajiri.notifications.service import LogSender, OutboxRow, WebhookSender, senders_from_env


# Imported inside the tests, so this file also runs (and fails) against the Phase 1 code.
def sign_webhook(secret, timestamp, body):
    from hajiri.notifications.service import sign_webhook as sign
    return sign(secret, timestamp, body)


def webhook_url_problem(url, allowed):
    from hajiri.notifications.service import webhook_url_problem as problem
    return problem(url, allowed)


def _row(**kw):
    base = dict(id='42', company_id=None, user_id=None, employee_id=None, channel='sms', template='t', title='T', body='B',
                payload={}, attempts=0, recipient_email='a@b.c', recipient_phone='9800000000')
    return OutboxRow(**{**base, **kw})


class _Bridge(BaseHTTPRequestHandler):
    """A receiving bridge on 127.0.0.1 that records what arrives and answers with `status`."""
    seen: list = []
    status = 200

    def do_POST(self):  # noqa: N802 - http.server API
        body = self.rfile.read(int(self.headers['Content-Length']))
        type(self).seen.append((dict(self.headers), body))
        self.send_response(type(self).status)
        if type(self).status in (301, 302, 307, 308):
            self.send_header('Location', 'http://198.51.100.1/elsewhere')
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def bridge():
    _Bridge.seen, _Bridge.status = [], 200
    server = HTTPServer(('127.0.0.1', 0), _Bridge)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{server.server_port}/hook', _Bridge
    server.shutdown()
    server.server_close()


def test_a_signed_request_reaches_the_bridge_and_verifies(bridge):
    url, b = bridge
    secret = 'test-only-secret'
    sender = senders_from_env({'SMS_WEBHOOK_URL': url, 'SMS_WEBHOOK_SECRET': secret})[0]
    assert isinstance(sender, WebhookSender) and sender.problem is None        # loopback may use http
    sender._clock = lambda: 1_790_000_000
    sender.send(_row())
    headers, body = b.seen[0]
    assert headers['X-Hajiri-Timestamp'] == '1790000000' and headers['X-Hajiri-Delivery'] == '42'
    expected = hmac.new(secret.encode(), b'1790000000.' + body, hashlib.sha256).hexdigest()
    assert headers['X-Hajiri-Signature'] == f'v1={expected}' == sign_webhook(secret, 1_790_000_000, body)
    assert json.loads(body)['to'] == '9800000000'
    # A forged body or another secret does not verify.
    assert sign_webhook(secret, 1_790_000_000, body + b' ') != headers['X-Hajiri-Signature']
    assert sign_webhook('other', 1_790_000_000, body) != headers['X-Hajiri-Signature']


def test_each_endpoint_has_its_own_secret(bridge):
    url, b = bridge
    senders = senders_from_env({'SMS_WEBHOOK_URL': url, 'SMS_WEBHOOK_SECRET': 'one', 'WEBHOOK_URL': url, 'WEBHOOK_SECRET': 'two'})
    sms, hook = senders[0], senders[3]
    assert (sms.secret, hook.secret) == ('one', 'two')
    assert isinstance(senders[2], LogSender)


def test_a_redirect_is_a_failed_delivery_not_followed(bridge):
    url, b = bridge
    b.status = 302
    with pytest.raises(RuntimeError, match='sms gateway responded 302'):
        senders_from_env({'SMS_WEBHOOK_URL': url, 'SMS_WEBHOOK_SECRET': 's'})[0].send(_row())
    assert len(b.seen) == 1


@pytest.mark.parametrize('url, allowed, ok', [
    ('https://sms.example.com/hook', '', True),
    ('http://127.0.0.1:9000/hook', '', True),
    ('http://localhost/hook', '', True),
    ('http://[::1]/hook', '', True),
    ('http://sms.example.com/hook', '', False),
    ('http://192.168.1.50/hook', '', False),
    ('http://192.168.1.50/hook', '192.168.1.50, sms-box.lan', True),
    ('ftp://sms.example.com/hook', '', False),
    ('https://user:pass@sms.example.com/hook', '', False),
    ('sms.example.com/hook', '', False),
])
def test_plain_http_only_to_loopback_or_listed_hosts(url, allowed, ok):
    from hajiri.notifications.service import _allowed_http_hosts
    assert (webhook_url_problem(url, _allowed_http_hosts({'WEBHOOK_ALLOW_HTTP_HOSTS': allowed})) is None) is ok


def test_a_refused_address_fails_deliveries_with_the_reason_and_sends_nothing():
    calls = []
    s = senders_from_env({'PUSH_WEBHOOK_URL': 'http://push.example.com/hook'})[2]
    s._post = lambda *a: (calls.append(a), 200)[1]
    with pytest.raises(RuntimeError, match='plain http is allowed only'):
        s.send(_row(channel='push'))
    assert calls == []
