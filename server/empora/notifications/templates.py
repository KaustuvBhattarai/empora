"""
Editable wording of automatic notifications (AT-14), as Rigo's "Edit template" on Reminders › Automation: a Subject,
a Message with placeholders such as {EmployeeName}, "Reset to default". The same text is used for the in-app
notification and the e-mail.

A company with no notification_template row uses the default wording below. HR and admin read and save a company's
template; the save is audited.

Public interface:
- TEMPLATES (key -> default subject, body and placeholders)
- template_for(company_id, key) -> {'subject', 'body'}; render(text, values)
- get_template(user, key), put_template(user, key, body)
"""
from __future__ import annotations

import re

from django.db import transaction
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError
from empora.core.validation import validate
from empora.db.models import NotificationTemplate

TEMPLATES = {
    'late_check_in': {
        'name': 'Late check-ins',
        'usedFor': 'Used for late check-in reminders: in-app and email.',
        'subject': 'Late Check-in Notification',
        'body': ('Dear {EmployeeName},\n\n'
                 'You checked in at {CheckInTime} today, {LateMinutes} minutes after the office time of {OfficeInTime}. '
                 'Please be on time.\n\n'
                 'If the delay was due to official work, please submit a time request.\n\n'
                 '{CompanyName}'),
        'placeholders': ('EmployeeName', 'CheckInTime', 'OfficeInTime', 'LateMinutes', 'CompanyName'),
    },
}
_TOKEN = re.compile(r'\{([A-Za-z]+)\}')


class TemplateIn(serializers.Serializer):
    subject = serializers.CharField(min_length=1, max_length=200)
    body = serializers.CharField(min_length=1, max_length=5000, trim_whitespace=False)


def _known(key: str) -> dict:
    t = TEMPLATES.get(key)
    if not t:
        raise NotFoundError(f'unknown notification template {key}')
    return t


def template_for(company_id: str, key: str) -> dict:
    """The company's subject and message for this notification, or the default."""
    t = _known(key)
    row = (NotificationTemplate.objects.for_company(company_id).filter(key=key).values('subject', 'body').first())
    return row or {'subject': t['subject'], 'body': t['body']}


def render(text: str, values: dict) -> str:
    """Fill the {Placeholder}s (plain replacement: nothing in a value is read as a placeholder or a format)."""
    return _TOKEN.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr or admin')
    return company_id_of(user)


def _view(company_id: str, key: str) -> dict:
    t = _known(key)
    row = (NotificationTemplate.objects.for_company(company_id).filter(key=key)
           .values('subject', 'body', 'updated_at').first())
    return {'key': key, 'name': t['name'], 'usedFor': t['usedFor'],
            'subject': row['subject'] if row else t['subject'], 'body': row['body'] if row else t['body'],
            'placeholders': list(t['placeholders']), 'custom': row is not None,
            'updatedAt': row['updated_at'].isoformat() if row else None,
            'default': {'subject': t['subject'], 'body': t['body']}}


def get_template(user: AuthUser, key: str) -> dict:
    return _view(_hr(user), key)


def put_template(user: AuthUser, key: str, body) -> dict:
    """Save the company's subject and message. Only the template's own placeholders may be used."""
    cid = _hr(user)
    t = _known(key)
    v = validate(TemplateIn, body)
    unknown = sorted({m for m in _TOKEN.findall(v['subject'] + v['body']) if m not in t['placeholders']})
    if unknown:
        raise BadRequestError(f"unknown placeholder {', '.join('{' + u + '}' for u in unknown)}",
                              {'fields': {'body': 'use only the placeholders listed'}, 'unknown': unknown})
    with transaction.atomic():
        before = template_for(cid, key)
        NotificationTemplate.objects.for_company(cid).update_or_create(
            company_id=cid, key=key,
            defaults={'subject': v['subject'], 'body': v['body'], 'updated_by_id': user.id, 'updated_at': Now()})
        audit('update', 'notification_template', actor_id=user.id, row_id=key, before=before,
              after={'subject': v['subject'], 'body': v['body']})
    return _view(cid, key)
