"""Periodic job 'lateCheckInReminder': the late check-in reminder batch (late_reminder.py), checked every 5 minutes."""
from empora.worker.registry import periodic_job

from .late_reminder import remind_if_due


@periodic_job('lateCheckInReminder', every_seconds=300)
def late_check_in_reminder(now):
    return remind_if_due(now)
