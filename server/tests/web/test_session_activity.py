"""What counts as activity for the one-hour idle limit (UX-002), and what the app is told about its session.

The React app marks its background refreshes (the notification badge, Team today) with X-Hajiri-Background: 1. Those
must not move the session's last_seen_at, or an open tab nobody touches would stay signed in for the whole 12 hours.
"""
from __future__ import annotations

import pytest

from hajiri.core import auth
from tests.support.sql import execute, one
from tests.web.factories import PW, make_company, signed_in_client

BACKGROUND = {'HTTP_X_HAJIRI_BACKGROUND': '1'}


@pytest.fixture
def signed_in(db):
    company = make_company('IDLE', 'Idle Pvt. Ltd.')
    return signed_in_client(company, roles=['employee'])


def _seen_minutes_ago(minutes: int) -> None:
    execute("UPDATE session SET last_seen_at = now() - make_interval(mins => %s)", [minutes])


def _idle_seconds() -> float:
    return one('SELECT extract(epoch FROM now() - last_seen_at)::float AS s FROM session')['s']


def test_a_background_refresh_does_not_count_as_activity(signed_in):
    client, _ = signed_in
    _seen_minutes_ago(30)
    assert client.get('/api/v1/notifications?limit=1', **BACKGROUND).status_code == 200
    assert _idle_seconds() >= 29 * 60


def test_an_ordinary_request_counts_as_activity(signed_in):
    client, _ = signed_in
    _seen_minutes_ago(30)
    assert client.get('/api/v1/notifications?limit=1').status_code == 200
    assert _idle_seconds() < 60


def test_the_idle_limit_holds_for_background_refreshes(signed_in):
    client, _ = signed_in
    _seen_minutes_ago(61)
    assert client.get('/api/v1/notifications?limit=1', **BACKGROUND).status_code == 401
    assert one('SELECT revoked_at IS NOT NULL AS r FROM session')['r']


def test_resolve_session_without_touch_leaves_last_seen_alone(signed_in):
    _, user = signed_in
    token = auth.login(user.email, PW).token
    execute("UPDATE session SET last_seen_at = now() - interval '20 minutes'")
    newest = "SELECT min(extract(epoch FROM now() - last_seen_at))::float AS s FROM session"
    assert auth.resolve_session(token, touch=False).id == user.id
    assert one(newest)['s'] >= 19 * 60
    assert auth.resolve_session(token).id == user.id
    assert one(newest)['s'] < 60


def test_me_reports_the_session_limits(signed_in):
    client, _ = signed_in
    from datetime import datetime, timedelta, timezone
    body = client.get('/api/v1/auth/me').json()
    assert body['session']['idleSeconds'] == 3600
    ends = datetime.fromisoformat(body['session']['expiresAt'])
    assert timedelta(hours=11) < ends - datetime.now(timezone.utc) <= timedelta(hours=12)


def test_the_approvals_badge_has_a_count_endpoint(signed_in):
    client, _ = signed_in
    r = client.get('/api/v1/workflow/inbox/count', **BACKGROUND)
    assert r.status_code == 200
    assert r.json() == {'count': 0}
