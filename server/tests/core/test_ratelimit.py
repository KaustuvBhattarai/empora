"""The shared limiter (empora.core.ratelimit) behind sign-in, careers and kiosk PIN limits (Phase 2 WP4)."""
from datetime import timedelta

import pytest

from empora.core import ratelimit as rl
from empora.db.models import RateLimitEvent
from tests.support.sql import execute, one

pytestmark = pytest.mark.django_db


def test_scopes_match_the_table_check():
    assert {v for k, v in vars(rl.Scope).items() if k.isupper()} == set(RateLimitEvent.Scope.values)


def test_buckets_are_keyed_hashes_and_counts_slide():
    b = rl.digest('login-address', '198.51.100.7')
    assert len(b) == 40 and '198.51.100.7' not in b and b == rl.digest('login-address', '198.51.100.7')
    assert b != rl.digest('login-address', '198.51.100.8')
    for _ in range(3):
        rl.hit(rl.Scope.LOGIN_ADDRESS, b)
    assert rl.count(rl.Scope.LOGIN_ADDRESS, b, timedelta(minutes=15)) == 3
    assert rl.over(rl.Scope.LOGIN_ADDRESS, b, ((3, timedelta(minutes=15)),))
    execute("UPDATE rate_limit_event SET created_at = now() - interval '16 minutes'")
    assert not rl.over(rl.Scope.LOGIN_ADDRESS, b, ((3, timedelta(minutes=15)),))
    assert rl.over(rl.Scope.LOGIN_ADDRESS, b, ((3, timedelta(minutes=15)), (3, timedelta(days=1))))


def test_clear_by_bucket_or_subject_and_the_daily_purge():
    from empora.worker.registry import daily_jobs
    rl.hit(rl.Scope.KIOSK_PIN, 'a', subject='emp-1')
    rl.hit(rl.Scope.KIOSK_PIN, 'b', subject='emp-1')
    rl.hit(rl.Scope.KIOSK_PIN, 'c', subject='emp-2')
    assert rl.clear(rl.Scope.KIOSK_PIN, subject='emp-1') == 2
    with pytest.raises(ValueError):
        rl.clear(rl.Scope.KIOSK_PIN)
    execute("UPDATE rate_limit_event SET created_at = now() - interval '3 days'")
    rl.hit(rl.Scope.KIOSK_PIN, 'd')
    job = next(j for j in daily_jobs() if j.name == 'rateLimitPurged')
    from datetime import datetime, timezone
    job.fn(datetime.now(timezone.utc))
    assert one('SELECT count(*)::int AS n FROM rate_limit_event')['n'] == 1
