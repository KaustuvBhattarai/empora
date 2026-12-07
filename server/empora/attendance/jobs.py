"""Periodic job 'closeOpenDays': a first-and-last-scan day stays open (DayOpen, no clock-out yet) until its window
closes; this queues those days for a recompute once it has, so the last scan of the day becomes the clock-out."""
from empora.core import clock
from empora.worker.registry import periodic_job

from .repo import latest_days, to_ms
from .service import enqueue_recompute

OPEN = [{'kind': 'DayOpen'}]


def close_open_days(now=None) -> int:
    """Queue every unlocked open day whose window has closed; returns how many. Open days are few (people who scanned
    today, or last night on a night shift), so their flags are read rather than indexed."""
    now_ms = to_ms(now or clock.now())
    due = []
    for d in (latest_days().filter(flags__contains=OPEN, locked_at__isnull=True)
              .values('employee_id', 'local_date', 'flags')):
        until = next((f.get('untilMs') for f in d['flags'] or [] if isinstance(f, dict) and f.get('kind') == 'DayOpen'), None)
        if until is None or until <= now_ms:
            due.append((d['employee_id'], d['local_date']))
    if due:
        enqueue_recompute(due, 'day_closed')
    return len(due)


@periodic_job('closeOpenDays', every_seconds=300)
def close_open_days_job(now):
    return close_open_days(now)
