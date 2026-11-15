"""Gateway test helpers: the gateway URLconf with no middleware (as run_gateway serves it) and a small client that
plays the part of supertest's request(app)."""
from __future__ import annotations

import contextlib
import json
import os

import pytest
from django.db import connection
from django.test import Client

from hajiri.devices.jobs import append_gateway_audit
from hajiri.gateway import app as gateway_app
from hajiri.gateway import runtime
from hajiri.gateway.app import Gateway
from hajiri.gateway.archive import RawArchive
from hajiri.gateway.jsutil import iso_ms, utc_ms
from hajiri.gateway.punch import Signer
from hajiri.gateway.store import PostgresStore
from hajiri.gateway.wsgi import GATEWAY_MIDDLEWARE, GATEWAY_URLCONF

SIGNER = Signer.ephemeral_key()
#: The gateway's clock in these tests: 20:00 Nepal time on 2026-09-21, the day the fixture punches were written for,
#: so those punches are hours old and inside the gateway's time window (SEC-B-05 quarantines anything outside it).
#: Tests that need "now" use npt_now(), which reads the same clock.
FIXED_NOW_MS = utc_ms(2026, 9, 21, 14, 15)


class Resp:
    def __init__(self, r):
        self.status = r.status_code
        self.content = r.content
        self.text = r.content.decode('utf-8')
        self.headers = r

    def json(self):
        return json.loads(self.text)


#: The least-privileged roles proof (docs/security/DATABASE_ROLES.md, "Proving it"): each request to a PostgreSQL-backed
#: gateway runs as this database role, so a query the gateway's role may not run fails the test.
GATEWAY_ROLE = os.environ.get('HAJIRI_TEST_GATEWAY_ROLE', '')


@contextlib.contextmanager
def gateway_role(store):
    """Around one request: as the gateway's role in the proof, and afterwards what the worker does next for a
    PostgreSQL-backed gateway (its queued audit events appended to the audit log, hajiri.devices.jobs)."""
    if not isinstance(store, PostgresStore):
        yield
        return
    if GATEWAY_ROLE:
        with connection.cursor() as cur:
            cur.execute(f'SET ROLE {connection.ops.quote_name(GATEWAY_ROLE)}')
    try:
        yield
    finally:
        if GATEWAY_ROLE:
            with connection.cursor() as cur:
                cur.execute('RESET ROLE')
    append_gateway_audit()


class GwClient:
    """request(app) for one configured Gateway."""

    def __init__(self, gw: Gateway):
        self.gw = gw
        self.c = Client()

    def get(self, path: str, headers: dict | None = None, **environ) -> Resp:
        """`environ` sets WSGI keys such as REMOTE_ADDR (the terminal's address; the test client's is 127.0.0.1)."""
        runtime.configure(self.gw)
        with gateway_role(self.gw.store):
            return Resp(self.c.get(path, headers=headers or {}, **environ))

    def post(self, path: str, body: str | bytes | dict = b'', content_type: str = 'text/plain',
             headers: dict | None = None, **environ) -> Resp:
        runtime.configure(self.gw)
        if isinstance(body, dict):
            body, content_type = json.dumps(body), 'application/json'
        data = body.encode('utf-8') if isinstance(body, str) else body
        with gateway_role(self.gw.store):
            return Resp(self.c.generic('POST', path, data, content_type=content_type, headers=headers or {}, **environ))


@pytest.fixture(autouse=True)
def gateway_clock(monkeypatch):
    monkeypatch.setattr(gateway_app, 'now_ms', lambda: FIXED_NOW_MS)
    return FIXED_NOW_MS


@pytest.fixture(autouse=True)
def gateway_settings(settings):
    settings.ROOT_URLCONF = GATEWAY_URLCONF
    settings.MIDDLEWARE = GATEWAY_MIDDLEWARE
    settings.ALLOWED_HOSTS = ['*']
    yield
    runtime.configure(None)


@pytest.fixture
def make_app():
    """make_app(store, signer=..., cipher=..., archive=..., max_clock_skew_min=...) -> GwClient (createGatewayApp)."""
    def make(store, signer: Signer = SIGNER, archive: RawArchive | None = None, **kw) -> GwClient:
        gw = Gateway(store=store, signer=signer, archive=archive or RawArchive(None), **kw)
        return GwClient(gw)
    return make


def npt_now(offset_ms: int = 0) -> str:
    """The gateway's current Nepal wall-clock time (FIXED_NOW_MS) as a device would print it."""
    return iso_ms(FIXED_NOW_MS + 345 * 60_000 + offset_ms)[:19].replace('T', ' ')
