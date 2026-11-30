"""
Which payroll periods freeze a day's attendance (AT-4). Locking a period's attendance locks it from the period's start to
its cut-off (RigoHR's "Check for ABS / UPL till"), or to its end when it has none; the days after the cut-off stay open
and are carried to the next period. An employee whose attendance was re-opened in a run that is not locked is not
frozen by that run's period until attendance is locked again.
"""
from __future__ import annotations

from django.db.models import Exists, OuterRef, Q

from empora.db.models import AttendanceReopen


def locked_through(d, prefix: str = '') -> Q:
    """Periods (or, with `prefix`, rows reaching a period through it) whose locked attendance covers the date."""
    p = prefix
    return (Q(**{f'{p}attendance_locked_at__isnull': False, f'{p}start_ad__lte': d})
            & (Q(**{f'{p}attendance_cutoff__isnull': True, f'{p}end_ad__gte': d}) | Q(**{f'{p}attendance_cutoff__gte': d})))


def reopened_for(company_id, employee_id) -> Exists:
    """Exists, on a payroll period: the employee's attendance is re-opened in one of its runs."""
    return Exists(AttendanceReopen.objects.for_company(company_id).filter(run__period_id=OuterRef('pk'), employee_id=employee_id,
                                                                          relocked_at__isnull=True))
