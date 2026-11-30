"""Daily job of the shifts app (empora.worker.registry)."""
from empora.worker.registry import daily_job

from . import versions


@daily_job('shiftHours')
def shift_hours_daily(now):
    """Office time versions that start today take over their shift's row (shifts/versions.py), so the pages that show a
    shift's hours show today's."""
    return {'shiftsUpdated': versions.sync_all()}
