"""WP1 (docs/security/remediation/WP1-gateway.md): the gateway's own defences, on the in-memory store.

SEC-B-03 linear-time event parsing, the 64 KB cap and a /health that stays responsive; SEC-B-01 source binding,
trusted proxies and per-source rate limits; SEC-B-02 protocol routing; SEC-B-04 command delivery only to the bound
source."""
import hashlib
import threading
import time

import pytest

from empora.gateway.app import SourceLimiter
from empora.gateway.hikvision import MAX_EVENT_BYTES, extract_event_json
from empora.gateway.store import MemoryStore

from .conftest import GwClient, npt_now

KEY = 's3cret-key'


def _hostile(size: int) -> list[str]:
    """XML shaped to make the old regular expressions backtrack: tags that never close, attribute lists without '>',
    an event block that never ends, a value that runs to the end of the body."""
    n = size
    head = '<EventNotificationAlert>'
    return [
        head + '<dateTime ' * (n // 10),
        head + '<AccessControllerEvent>' * (n // 23),
        head + '<eventType>' + 'x' * n,
        '<EventNotificationAlert ' + 'a' * n,
        head + '<AccessControllerEvent><employeeNoString>' + '<' * n,
    ]


def _parse_seconds(body: str) -> float:
    best = float('inf')
    for _ in range(3):
        t = time.perf_counter()
        try:
            extract_event_json(body.encode(), 'application/xml')
        except Exception:  # noqa: BLE001 - a refusal is fine; only the time matters here
            pass
        best = min(best, time.perf_counter() - t)
    return best


class TestEventParsing:
    def test_hostile_xml_parses_in_linear_time(self):
        # SEC-B-03: the regex parser took 0.85-1.7 s on 64 KB of such input and held the gateway's interpreter meanwhile.
        for small, large in zip(_hostile(16 * 1024), _hostile(60 * 1024)):
            t_small, t_large = _parse_seconds(small), _parse_seconds(large)
            assert t_large < 0.25, f'{large[:40]!r}: {t_large:.3f}s'
            # Four times the input may take about four times as long, never sixteen (quadratic).
            assert t_large < 10 * t_small + 0.02, (t_small, t_large)

    def test_an_event_over_64_kb_is_refused_before_parsing_and_bodies_must_be_json_or_xml(self, make_app):
        store = MemoryStore()
        store.add_device('HIK-1', vendor='hikvision', protocol='isapi')
        app = make_app(store)
        big = '<EventNotificationAlert>' + 'x' * MAX_EVENT_BYTES
        r = app.post('/hikvision/event?sn=HIK-1', big, content_type='application/xml')
        assert (r.status, r.text) == (413, 'ERROR: event too large')
        r = app.post('/hikvision/event?sn=HIK-1', 'eventType=heartBeat', content_type='text/plain')
        assert (r.status, r.text) == (400, 'ERROR: event body must be JSON or XML')
        assert store.punches == []

    def test_health_stays_responsive_while_hostile_events_arrive(self, make_app):
        store = MemoryStore()
        # A limiter that never refuses, so every hostile body really is parsed.
        app = make_app(store, limiter=SourceLimiter(per_min=10**6, failures_per_min=10**6))
        hostile = _hostile(60 * 1024)
        stop = threading.Event()

        def flood():
            other = GwClient(app.gw)
            while not stop.is_set():
                for body in hostile:
                    other.post('/hikvision/event', body, content_type='application/xml')

        t = threading.Thread(target=flood)
        t.start()
        try:
            for _ in range(5):
                started = time.perf_counter()
                assert app.get('/health').status == 200
                assert time.perf_counter() - started < 1.0
        finally:
            stop.set()
            t.join(10)


class TestSourceBinding:
    @pytest.fixture
    def bound(self, make_app):
        store = MemoryStore()
        d = store.add_device('ZK-1')
        store.mappings[f'{d.id}:1'] = 'emp-1'
        return store, d, make_app(store)

    def test_the_first_contact_binds_the_terminal_and_other_addresses_are_refused(self, bound):
        store, d, app = bound
        assert app.get('/iclock/cdata?SN=ZK-1&options=all', REMOTE_ADDR='10.0.0.5').status == 200
        assert (d.source_cidr, d.source_confirmed) == ('10.0.0.5/32', False)
        line = f'1\t{npt_now(-60_000)}\t0\t1\n'
        r = app.post('/iclock/cdata?SN=ZK-1&table=ATTLOG', line, REMOTE_ADDR='10.0.0.66')
        assert (r.status, r.text) == (403, 'ERROR: source address not allowed for this device')
        assert store.punches == [] and store.source_refusals == [('ZK-1', '10.0.0.66')]
        assert app.post('/iclock/cdata?SN=ZK-1&table=ATTLOG', line, REMOTE_ADDR='10.0.0.5').text == 'OK: 1'

    def test_a_network_binding_accepts_any_address_inside_it(self, bound):
        store, d, app = bound
        d.source_cidr = '192.168.10.0/24'
        assert app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='192.168.10.77').text == 'OK'
        assert app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='192.168.11.77').status == 403

    def test_commands_are_neither_delivered_to_nor_acknowledged_from_another_address(self, bound):
        # SEC-B-04: a spoofed poll used to receive PIN-to-name commands and could mark them done.
        store, d, app = bound
        d.source_cidr = '10.0.0.5/32'
        store.enqueue_command(d.id, 'DATA UPDATE USERINFO PIN=1\tName=Sita Sharma\tPri=0')
        assert app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='10.0.0.9').status == 403
        assert store.commands[0].status == 'queued'
        text = app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='10.0.0.5').text
        nonce = store.commands[0].nonce
        assert text == f'C:{nonce}:DATA UPDATE USERINFO PIN=1\tName=Sita Sharma\tPri=0\n'
        assert app.post('/iclock/devicecmd?SN=ZK-1', f'ID={nonce}&Return=0', REMOTE_ADDR='10.0.0.9').status == 403
        assert store.commands[0].status == 'sent'

    def test_x_forwarded_for_counts_only_from_a_trusted_proxy(self, bound, make_app):
        store, d, _ = bound
        from ipaddress import ip_network
        app = make_app(store, trusted_proxies=(ip_network('10.9.0.1/32'),))
        gw = app.gw
        assert gw.client_ip('10.9.0.1', '6.6.6.6, 10.0.0.5') == '10.0.0.5'       # rightmost hop not a proxy
        assert gw.client_ip('10.9.0.1', '10.0.0.5, 10.9.0.1') == '10.0.0.5'
        assert gw.client_ip('10.0.0.66', '10.0.0.5') == '10.0.0.66'                # not from the proxy: ignored
        assert gw.client_ip('::ffff:10.9.0.1', 'junk') == '10.9.0.1'
        d.source_cidr = '10.0.0.5/32'
        ok = app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='10.9.0.1', headers={'x-forwarded-for': '10.0.0.5'})
        assert ok.text == 'OK'
        spoofed = app.get('/iclock/getrequest?SN=ZK-1', REMOTE_ADDR='10.0.0.66', headers={'x-forwarded-for': '10.0.0.5'})
        assert spoofed.status == 403

    def test_a_source_that_keeps_failing_is_slowed_down(self, make_app):
        store = MemoryStore()
        app = make_app(store, limiter=SourceLimiter(per_min=600, failures_per_min=3))
        codes = [app.get(f'/iclock/cdata?SN=GUESS-{i}&options=all', REMOTE_ADDR='10.0.0.99').status for i in range(5)]
        assert codes == [403, 403, 403, 429, 429]
        assert app.get('/iclock/cdata?SN=GUESS-9&options=all', REMOTE_ADDR='10.0.0.98').status == 403   # others unaffected
        assert app.get('/iclock/cdata?SN=GUESS-9&options=all', REMOTE_ADDR='10.0.0.99').text == \
            'ERROR: too many requests, retry later'


class TestProtocolRouting:
    def test_each_protocol_has_its_own_endpoints(self, make_app):
        # SEC-B-02: a Hikvision serial used to be accepted on the ADMS endpoints, which never asked for its key.
        store = MemoryStore()
        hik = store.add_device('HIK-1', vendor='hikvision', protocol='isapi',
                               comm_key_hash=hashlib.sha256(KEY.encode()).hexdigest())
        store.mappings[f'{hik.id}:1'] = 'emp-1'
        store.add_device('ZK-1')
        app = make_app(store)
        line = f'1\t{npt_now(-60_000)}\t0\t1\n'
        for r in (app.post('/iclock/cdata?SN=HIK-1&table=ATTLOG', line, headers={'x-device-key': KEY}),
                  app.get('/iclock/getrequest?SN=HIK-1', headers={'x-device-key': KEY}),
                  app.post('/iclock/devicecmd?SN=HIK-1', 'ID=1&Return=0', headers={'x-device-key': KEY}),
                  app.post('/hikvision/event?sn=ZK-1', {'eventType': 'heartBeat'})):
            assert (r.status, r.text) == (403, 'ERROR: wrong protocol for this device')
        assert store.punches == []
