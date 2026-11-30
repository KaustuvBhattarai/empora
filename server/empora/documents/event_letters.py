"""
The event letter queue (EV-17), as RigoHR's Employee Event Letters: the applied career events of every kind that has a
letter template (EV-18, letter_template.career_kind), Not processed until HR generates the event's letter or marks the
event processed. A letter is generated only when HR asks for it (issue_event_letter, one event at a time); nothing here
sends anything by itself. The issued letter keeps its event (issued_letter.career_event_id) and its reference number
comes from the company's sequence as for any letter.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import ConflictError, NotFoundError
from empora.core.validation import parse_uuid
from empora.db.models import CareerEvent, IssuedLetter, LetterTemplate
from empora.reports.service import placed_in

from . import services
from .serializers import EventLetterIssueIn, EventLettersQuery, MarkProcessedIn

Kind = CareerEvent.Kind
APPLIED = CareerEvent.Status.APPLIED
# RigoHR's states of an event letter.
STATE_LABEL = {'pending': 'Not processed', 'processed': 'Processed'}


def _templates(company_id: str):
    return LetterTemplate.objects.for_company(company_id).filter(active=True, career_kind__isnull=False)


def _queue(company_id: str, q: dict):
    """The applied events whose kind has an active letter template, matching every filter but the state."""
    linked = _templates(company_id).filter(career_kind=OuterRef('kind'))
    qs = CareerEvent.objects.for_company(company_id).filter(status=APPLIED).filter(Exists(linked))
    if q.get('kind'):
        qs = qs.filter(kind=q['kind'])
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    if q.get('from'):
        qs = qs.filter(effective_date__gte=q['from'])
    if q.get('to'):
        qs = qs.filter(effective_date__lte=q['to'])
    term = (q.get('q') or '').strip()
    if term:
        qs = qs.filter(Q(employee__name_en__icontains=term) | Q(employee__emp_code__icontains=term))
    # The place the person had on the event's date, as the events register filters (EV-9).
    return qs.filter(placed_in(company_id, q, on_ref='effective_date'))


def event_letters(user: AuthUser, query: dict | None = None) -> dict:
    """GET /documents/event-letters: the queue in one state (pending by default), with its counts and the events that
    have a template."""
    from empora.people.career import detail_changes
    services._require_hr(user)
    company_id = company_id_of(user)
    q = services._q(EventLettersQuery, query)
    base = _queue(company_id, q)
    counts = {'pending': base.filter(letter_processed_at__isnull=True).count(),
              'processed': base.filter(letter_processed_at__isnull=False).count()}
    state = q.get('state') or 'pending'
    qs = base if state == 'all' else base.filter(letter_processed_at__isnull=state == 'pending')
    rows = list(qs.order_by('-effective_date', '-created_at').values(
        'id', 'employee_id', 'kind', 'effective_date', 'details', 'before', 'letter_processed_at', name=F('employee__name_en'),
        code=F('employee__emp_code'), processed_by=F('letter_processed_by__name'))[:q['limit']])
    templates = {t['career_kind']: t for t in _templates(company_id).values('id', 'name', 'career_kind', 'inputs')}
    letters: dict = {}
    for r in (IssuedLetter.objects.for_company(company_id).filter(career_event_id__in=[r['id'] for r in rows],
                                                                  voided_at__isnull=True)
              .order_by('issued_at').values('id', 'ref_no', 'career_event_id')):
        letters[r['career_event_id']] = {'id': str(r['id']), 'refNo': r['ref_no']}
    names: dict = {}
    out = []
    for r in rows:
        t = templates.get(r['kind'])
        d = r['details'] or {}
        changes = [{'label': x['label'], 'from': x.get('from'), 'to': x.get('to')}
                   for x in detail_changes(d, r['before'], names) if x['field'] != 'reason']
        st = 'processed' if r['letter_processed_at'] else 'pending'
        out.append({
            'id': str(r['id']), 'employeeId': str(r['employee_id']), 'name': r['name'], 'code': r['code'], 'kind': r['kind'],
            'event': Kind(r['kind']).label, 'effectiveDate': r['effective_date'].isoformat(), 'reason': d.get('reason'),
            'changes': changes, 'state': st, 'stateLabel': STATE_LABEL[st], 'processedAt': r['letter_processed_at'],
            'processedBy': r['processed_by'],
            'template': {'id': str(t['id']), 'name': t['name'], 'inputs': t['inputs'] or []} if t else None,
            'letter': letters.get(r['id']),
        })
    kinds = [{'value': k, 'label': Kind(k).label} for k in Kind.values if k in templates]
    return {'events': out, 'counts': counts, 'kinds': kinds}


def issue_event_letter(user: AuthUser, event_id: str, body: dict | None) -> dict:
    """POST /documents/event-letters/:eventId/issue: the event's letter from the template of its kind, with the event's
    values; the event is then processed (documents.services.issue_letter)."""
    services._require_hr(user)
    company_id = company_id_of(user)
    eid = parse_uuid(event_id)
    b = services._body(EventLetterIssueIn, body or {})
    ev = CareerEvent.objects.for_company(company_id).filter(pk=eid).values('employee_id', 'kind', 'status').first()
    if not ev:
        raise NotFoundError('event not found')
    if ev['status'] != APPLIED:
        raise ConflictError('only an applied event has a letter')
    tid = _templates(company_id).filter(career_kind=ev['kind']).values_list('id', flat=True).first()
    if not tid:
        raise ConflictError('no letter template is linked to this event; choose one under Templates')
    out = {'templateId': str(tid), 'employeeId': str(ev['employee_id']), 'eventId': str(eid),
           'inputs': b.get('inputs') or {}, 'allowMissing': b['allowMissing']}
    if b.get('visibleToEmployee') is not None:
        out['visibleToEmployee'] = b['visibleToEmployee']
    return services.issue_letter(user, out)


def mark_processed(user: AuthUser, body: dict | None) -> dict:
    """POST /documents/event-letters/mark-processed {ids}: RigoHR's Mark as Processed, for one event or many, without
    generating a letter. Events already processed are left as they are."""
    services._require_hr(user)
    company_id = company_id_of(user)
    b = services._body(MarkProcessedIn, body or {})
    ids = [str(i) for i in b['ids']]
    with transaction.atomic():
        found = _queue(company_id, {}).filter(pk__in=ids, letter_processed_at__isnull=True)
        done = [str(i) for i in found.values_list('id', flat=True)]
        n = CareerEvent.objects.for_company(company_id).filter(pk__in=done).update(
            letter_processed_at=Now(), letter_processed_by_id=user.id)
        audit('mark_processed', 'career_event', actor_id=user.id, after={'ids': done, 'count': n})
    return {'ok': True, 'count': n}
