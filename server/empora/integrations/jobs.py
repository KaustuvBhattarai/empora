"""Daily clean-up of the shared limiter's counted attempts (empora.core.ratelimit): no limit looks back more than a day."""
from empora.core.ratelimit import purge_expired
from empora.worker.registry import daily_job


@daily_job('rateLimitPurged')
def rate_limit_purged(now):
    return purge_expired(now)


@daily_job('leaversClosed')
def leavers_closed(now):
    """The day after an exit date the leaver's account is disabled and its login released (AD-7)."""
    from empora.core.clock import npt_today
    from empora.core.provisioning import close_leavers
    return close_leavers(npt_today(now))
