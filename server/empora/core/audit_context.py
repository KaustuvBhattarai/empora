"""
Where an audit row is written from (docs/rigo-parity/10-admin.md AD-8): the active company, the client address, the
user agent and the channel of the web request. AuthMiddleware opens a context for each request (`for_request`) and
closes it afterwards; empora.core.audit.audit() adds one audit_context row for each audit row written inside it, in the
same transaction. Outside a request (the worker, commands, tests calling services) there is no context and no row.

The audit log, its hash chain and hj_audit_append do not change.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace

UA_MAX = 200


@dataclass(frozen=True)
class Context:
    company_id: str | None
    ip: str | None
    user_agent: str | None
    channel: str              # web, mobile, api (worker rows are not written yet)


_current: ContextVar[Context | None] = ContextVar('empora_audit_context', default=None)


def current() -> Context | None:
    return _current.get()


def channel_of(request) -> str:
    """'api' for a Bearer-token client, else 'web' (the web app, in a browser or on a phone)."""
    return 'api' if request.headers.get('Authorization', '').startswith('Bearer ') else 'web'


def from_request(request, company_id=None) -> Context:
    from .net import client_address
    try:
        ip = client_address(request)
    except Exception:  # noqa: BLE001 - an address that cannot be read is simply not recorded
        ip = None
    ua = (request.headers.get('User-Agent') or '')[:UA_MAX] or None
    return Context(company_id=str(company_id) if company_id else None, ip=(ip or None) and str(ip)[:64],
                   user_agent=ua, channel=channel_of(request))


@contextmanager
def for_request(request, company_id=None):
    token = _current.set(from_request(request, company_id))
    try:
        yield
    finally:
        _current.reset(token)


def set_company(company_id) -> None:
    """The company the rest of this request acts in (a sign-in starts a session in one; a switch moves to another)."""
    ctx = _current.get()
    if ctx is not None:
        _current.set(replace(ctx, company_id=str(company_id) if company_id else None))


def record(audit_id: int, using: str = 'default') -> None:
    """The context row of one audit row, when there is a request context."""
    ctx = _current.get()
    if ctx is None:
        return
    from django.db import connections
    with connections[using].cursor() as cur:
        cur.execute('INSERT INTO audit_context (audit_id, company_id, ip, user_agent, channel) VALUES (%s, %s, %s, %s, %s)',
                    [audit_id, ctx.company_id, ctx.ip, ctx.user_agent, ctx.channel])
