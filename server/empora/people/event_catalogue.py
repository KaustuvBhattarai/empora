"""
Events and reasons catalogue (AD-13; Rigo's Events and Event Reasons): each career event kind with its Rigo category, a
label, whether it shows on the employee's own timeline and whether it can be recorded; and the reasons HR can pick for
each kind.

The catalogue of a company is created the first time it is read or changed (ensure_types), never by a migration. A
reason chosen on a new event is copied onto it as text (resolve_reason), so disabling or renaming a reason leaves past
events as they were. An event kind set to "not shown" leaves the employee's own and their manager's timeline and stays
visible to HR (hidden_kinds).
"""
from __future__ import annotations

import csv
import io

from django.db import IntegrityError, transaction
from django.db.models import Count, Q

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.scoping import is_uuid
from empora.core.validation import plain, validate
from empora.db.models import CareerEvent, CareerEventReason, CareerEventType
from empora.people.events import CATEGORIES, CATEGORY_OF

from .service import _hr
from .serializers import EventReasonIn, EventTypeIn

REASON_CSV_COLUMNS = ('Event', 'Event Reason')
CSV_LIMIT = 2000
# Rigo's event names (its Events and Event Reasons master) for the kinds Empora names otherwise, so an export of Rigo's
# reasons loads as it is. Branch and department transfers are one Empora transfer; the three ways of leaving are one
# separation with its type.
RIGO_EVENT_NAMES = {
    'direct hire': 'hire', 'job title change': 'designation_change', 'pay review': 'salary_revision',
    'branch transfer': 'transfer', 'department transfer': 'transfer', 'unpaid leave': 'leave_of_absence',
    'disciplinary action': 'suspension', 'resignation': 'separation', 'termination': 'separation',
    'retirement': 'separation',
}


def _label(kind: str) -> str:
    return CareerEvent.Kind(kind).label


def ensure_types(company_id: str) -> None:
    """Create the catalogue rows a company does not have yet, one per career event kind. Safe to call again."""
    have = set(CareerEventType.objects.for_company(company_id).values_list('kind', flat=True))
    missing = [k for k in CareerEvent.Kind.values if k not in have]
    if not missing:
        return
    CareerEventType.objects.bulk_create(
        [CareerEventType(company_id=company_id, kind=k, category=CATEGORY_OF.get(k, 'note'), label=_label(k)) for k in missing],
        ignore_conflicts=True)


def hidden_kinds(company_id: str) -> set[str]:
    """Kinds set to not shown on the employee's own timeline."""
    return set(CareerEventType.objects.for_company(company_id).filter(show_in_history=False).values_list('kind', flat=True))


def may_see_hidden(user: AuthUser) -> bool:
    return has_role(user, 'hr')


def _type_row(t: dict) -> dict:
    return {'kind': t['kind'], 'category': t['category'], 'categoryLabel': CATEGORIES.get(t['category'], (t['category'],))[0],
            'label': t['label'], 'showInHistory': t['show_in_history'], 'active': t['active'], 'reasons': t['reasons'],
            'activeReasons': t['active_reasons']}


def list_types(user: AuthUser) -> dict:
    """GET /people/event-types: the catalogue in Rigo's category order, with how many reasons each event has."""
    _hr(user)
    cid = company_id_of(user)
    ensure_types(cid)
    order = {c: i for i, c in enumerate(CATEGORIES)}
    rows = (CareerEventType.objects.for_company(cid).values('kind', 'category', 'label', 'show_in_history', 'active'))
    counts = {r['kind']: r for r in CareerEventReason.objects.for_company(cid).values('kind')
              .annotate(n=Count('id'), live=Count('id', filter=Q(active=True)))}
    out = []
    for r in rows:
        c = counts.get(r['kind'], {})
        out.append(_type_row({**r, 'reasons': c.get('n', 0), 'active_reasons': c.get('live', 0)}))
    out.sort(key=lambda r: (order.get(r['category'], 99), r['label']))
    return {'types': out, 'categories': [{'value': k, 'label': label} for k, (label, _kinds) in CATEGORIES.items()]}


def update_type(user: AuthUser, kind: str, body: dict) -> dict:
    """PUT /people/event-types/:kind: the label, whether the event shows in the employee's history, whether it is on."""
    _hr(user)
    cid = company_id_of(user)
    if kind not in CareerEvent.Kind.values:
        raise NotFoundError('event not found')
    ensure_types(cid)
    b = plain(validate(EventTypeIn, body))
    fields = {col: b[k] for k, col in (('label', 'label'), ('showInHistory', 'show_in_history'), ('active', 'active')) if k in b}
    before = CareerEventType.objects.for_company(cid).filter(kind=kind).values('label', 'show_in_history', 'active').first()
    CareerEventType.objects.for_company(cid).filter(kind=kind).update(**fields)
    audit('update', 'career_event_type', actor_id=user.id, row_id=kind, before=before, after=fields)
    return next(t for t in list_types(user)['types'] if t['kind'] == kind)


# ---------------------------------------------------------------- reasons

def _reason(r: dict) -> dict:
    return {'id': str(r['id']), 'kind': r['kind'], 'event': _label(r['kind']) if r['kind'] in CareerEvent.Kind.values else r['kind'],
            'text': r['text'], 'sortOrder': r['sort_order'], 'active': r['active']}


def list_reasons(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/event-reasons[?kind=&all=1]: HR sees every reason; anyone else only the active ones of a kind (the
    reason select of the event form)."""
    cid = company_id_of(user)
    q = query or {}
    qs = CareerEventReason.objects.for_company(cid)
    if q.get('kind'):
        qs = qs.filter(kind=q['kind'])
    if not (has_role(user, 'hr') and q.get('all')):
        qs = qs.filter(active=True)
    return {'reasons': [_reason(r) for r in qs.order_by('kind', 'sort_order', 'text').values('id', 'kind', 'text', 'sort_order', 'active')]}


def _kind_or_400(kind: str) -> str:
    if kind not in CareerEvent.Kind.values:
        raise BadRequestError('choose an event from the list')
    return kind


def create_reason(user: AuthUser, body: dict) -> dict:
    _hr(user)
    cid = company_id_of(user)
    b = plain(validate(EventReasonIn, body))
    _kind_or_400(b['kind'])
    try:
        with transaction.atomic():
            row = CareerEventReason.objects.create(company_id=cid, kind=b['kind'], text=b['text'], sort_order=b.get('sortOrder', 0),
                                                   active=b.get('active', True))
    except IntegrityError as e:
        raise BadRequestError('that reason already exists for this event') from e
    audit('create', 'career_event_reason', actor_id=user.id, row_id=str(row.pk), after=b)
    return {'id': str(row.pk)}


def update_reason(user: AuthUser, id_: str, body: dict) -> dict:
    _hr(user)
    cid = company_id_of(user)
    if not is_uuid(id_):
        raise NotFoundError('reason not found')
    b = plain(validate(EventReasonIn, body, partial=True))
    b.pop('kind', None)
    fields = {col: b[k] for k, col in (('text', 'text'), ('sortOrder', 'sort_order'), ('active', 'active')) if k in b}
    try:
        with transaction.atomic():
            n = CareerEventReason.objects.for_company(cid).filter(pk=id_).update(**fields) if fields else \
                CareerEventReason.objects.for_company(cid).filter(pk=id_).count()
    except IntegrityError as e:
        raise BadRequestError('that reason already exists for this event') from e
    if not n:
        raise NotFoundError('reason not found')
    audit('update', 'career_event_reason', actor_id=user.id, row_id=id_, after=fields)
    return {'ok': True}


def delete_reason(user: AuthUser, id_: str) -> dict:
    """A reason can be removed: events already recorded keep its text. Disable it instead to keep it in the list."""
    _hr(user)
    cid = company_id_of(user)
    if not is_uuid(id_) or not CareerEventReason.objects.for_company(cid).filter(pk=id_).delete()[0]:
        raise NotFoundError('reason not found')
    audit('delete', 'career_event_reason', actor_id=user.id, row_id=id_)
    return {'ok': True}


def resolve_reason(company_id: str, kind: str, reason_id: str) -> str:
    """The text of a reason chosen on an event of this kind; refused when it is of another event or disabled."""
    r = (CareerEventReason.objects.for_company(company_id).filter(pk=reason_id).values('kind', 'text', 'active').first()
         if is_uuid(str(reason_id)) else None)
    if not r or r['kind'] != kind:
        raise BadRequestError('that reason does not belong to this event')
    if not r['active']:
        raise BadRequestError('that reason is switched off')
    return r['text']


def has_reasons(company_id: str, kind: str) -> bool:
    """Whether the catalogue offers reasons (switched on) for this kind of event."""
    return CareerEventReason.objects.for_company(company_id).filter(kind=kind, active=True).exists()


def pick_reason(company_id: str, kind: str, *, reason_id=None, text: str | None = None, required: bool = False) -> str | None:
    """
    The reason of a new event of `kind`, as the text kept on it (CH-6, AD-13). When the catalogue has reasons for the
    kind, the reason is one of them: `reason_id`, or `text` naming one (case and outer spaces aside). Free text is then
    refused, and so is no reason at all when `required` (Rigo: "A reason must be chosen"). A kind with no reasons takes
    `text` as typed, or none.
    """
    if reason_id:
        return resolve_reason(company_id, kind, str(reason_id))
    text = (text or '').strip() or None
    live = {t.strip().lower(): t for t in CareerEventReason.objects.for_company(company_id).filter(kind=kind, active=True)
            .values_list('text', flat=True)}
    if not live:
        return text
    if text is None:
        if required:
            raise BadRequestError('a reason must be chosen')
        return None
    found = live.get(text.lower())
    if found is None:
        raise BadRequestError('choose a reason from the list')
    return found


def import_reasons(user: AuthUser, body: dict) -> dict:
    """POST /people/event-reasons/import {csv, dryRun}: Rigo's reasons from a CSV with the columns Event and Event Reason
    (the event as named in Empora, for example Promotion). Reasons already there are skipped."""
    _hr(user)
    cid = company_id_of(user)
    text = (body or {}).get('csv')
    if not isinstance(text, str) or not text.strip():
        raise BadRequestError('csv is required')
    reader = csv.DictReader(io.StringIO(text.lstrip('﻿')))
    header = {h.strip().lower(): h for h in (reader.fieldnames or [])}
    if not all(c.lower() in header for c in REASON_CSV_COLUMNS):
        raise BadRequestError(f"the file needs the columns {', '.join(REASON_CSV_COLUMNS)}")
    labels = {**RIGO_EVENT_NAMES, **{k.lower(): k for k in CareerEvent.Kind.values},
              **{_label(k).lower(): k for k in CareerEvent.Kind.values}}
    labels.update({t['label'].lower(): t['kind'] for t in list_types(user)['types']})
    have = {(r['kind'], r['text'].strip().lower()) for r in CareerEventReason.objects.for_company(cid).values('kind', 'text')}
    rows, errors, added, skipped = [], [], 0, 0
    for n, rec in enumerate(reader, start=2):
        if n > CSV_LIMIT:
            errors.append({'row': n, 'message': f'at most {CSV_LIMIT} rows'})
            break
        ev = (rec.get(header['event']) or '').strip()
        reason = (rec.get(header['event reason']) or '').strip()
        if not ev and not reason:
            continue
        kind = labels.get(ev.lower())
        if not kind:
            errors.append({'row': n, 'message': f'unknown event "{ev}"'})
        elif not reason:
            errors.append({'row': n, 'message': 'the reason is empty'})
        elif (kind, reason.lower()) in have:
            skipped += 1
        else:
            have.add((kind, reason.lower()))
            rows.append(CareerEventReason(company_id=cid, kind=kind, text=reason[:200], sort_order=len(rows)))
    added = len(rows)
    if not (body or {}).get('dryRun') and rows and not errors:
        CareerEventReason.objects.bulk_create(rows)
        audit('import', 'career_event_reason', actor_id=user.id, row_id='csv', after={'added': added, 'skipped': skipped})
    return {'added': added, 'skipped': skipped, 'errors': errors, 'applied': bool(rows) and not errors and not (body or {}).get('dryRun')}
