"""
Reminders HR sends to employees about what is missing: their record or documents (Reports > Record completeness,
Document checklist) and their self-onboarding. In the app only, never by mail; at most one per person in 20 hours,
whichever kind it was; an audit row for each person reminded. Nothing sends them on a schedule.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Callable

from django.db import transaction
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.db.models import Employee, NotificationOutbox
from empora.notifications.service import notify, user_id_for_employee

#: Every reminder template; the 20-hour limit counts all of them together.
TEMPLATES = ('reports.records.reminder', 'reports.documents.reminder', 'onboarding.reminder')
EVERY = timedelta(hours=20)


def send(user: AuthUser, company_id: str, employee_ids: list[str], gaps: dict[str, list[str]], *, kind: str,
         template: str, title: str, body: Callable[[list[str]], str], link: str, audit_table: str,
         audit_rows: dict[str, str] | None = None) -> dict:
    """Remind each person in `employee_ids` of what `gaps` says they lack (nothing listed: they are complete). Returns
    how many were reminded and why the others were not: reminded in the last 20 hours, nothing missing, no account."""
    counts = {'reminded': 0, 'recent': 0, 'complete': 0, 'noAccount': 0}
    with transaction.atomic():
        # One reminder run per person at a time.
        list(Employee.objects.for_company(company_id).filter(pk__in=employee_ids).select_for_update().values_list('pk', flat=True))
        recent = set(str(e) for e in NotificationOutbox.objects.for_company(company_id)
                     .filter(employee_id__in=employee_ids, template__in=TEMPLATES, created_at__gte=Now() - EVERY)
                     .values_list('employee_id', flat=True))
        for eid in employee_ids:
            missing = gaps.get(eid)
            uid = user_id_for_employee(eid) if missing else None
            if eid in recent:
                counts['recent'] += 1
            elif not missing:
                counts['complete'] += 1
            elif not uid:
                counts['noAccount'] += 1
            else:
                notify(company_id=company_id, user_id=uid, employee_id=eid, template=template, title=title,
                       body=body(missing), payload={'link': link, 'missing': missing})
                audit('remind', audit_table, actor_id=user.id, row_id=(audit_rows or {}).get(eid, eid),
                      after={'kind': kind, 'employeeId': eid, 'missing': missing})
                counts['reminded'] += 1
    return {**counts, 'skipped': len(employee_ids) - counts['reminded']}
