"""
The employee events register (EV-9), as RigoHR's Employee Events: the career events of every employee and the career
changes still waiting for a second HR user, in one list by state (waiting for approval, scheduled, applied, declined,
cancelled), with each event's category, reason, effective date and its before and after values.

Before and after: an applied event keeps the record as it was (career_event.before); a scheduled one is compared with
the record on its date; a waiting or declined request carries the lines the approver read. The register is HR's: it
shows reasons and salary revisions, as the career timeline does for HR.

The rows of a submitted mass event (EV-16, people/mass_events.py) are listed as their own requests: Waiting while the
batch waits for approval, Declined or Cancelled with it; once applied, each row is the event it became.
"""
from __future__ import annotations

from django.db.models import Case, Count, DateField, F, Q, TextField, Value, When
from django.db.models.expressions import RawSQL
from django.db.models.fields.json import KeyTextTransform
from django.http import HttpResponse

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import NotFoundError
from empora.core.scoping import is_uuid
from empora.core.validation import plain, validate
from empora.db.models import CareerBatch, CareerBatchRow, CareerEvent, Employee, ProfileChangeRequest
from empora.reports.csv import Table, cols, table_response
from empora.reports.service import placed_in

from . import career as career_mod
from .serializers import EventsQueryIn
from .service import _hr

Kind = CareerEvent.Kind
EventStatus = CareerEvent.Status
ReqStatus = ProfileChangeRequest.Status

# RigoHR's event categories over Empora's kinds (its Events and Event Reasons master).
CATEGORIES = {
    'hire': ('Hire', (Kind.HIRE, Kind.REHIRE)),
    'position': ('Position change', (Kind.PROMOTION, Kind.DESIGNATION_CHANGE, Kind.GRADE_CHANGE, Kind.EMPLOYMENT_TYPE_CHANGE,
                                     Kind.CONFIRMATION, Kind.LEVEL_CHANGE, Kind.FUNCTIONAL_TITLE_CHANGE, Kind.STATUS_CHANGE)),
    'transfer': ('Transfer', (Kind.TRANSFER, Kind.MANAGER_CHANGE, Kind.UNIT_TRANSFER, Kind.LOCATION_TRANSFER)),
    'salary': ('Salary change', (Kind.SALARY_REVISION,)),
    'assignment': ('Assignment', (Kind.ACTING, Kind.DEPUTATION)),
    'leave': ('Long term leave of absence', (Kind.LEAVE_OF_ABSENCE,)),
    'suspension': ('Suspension', (Kind.SUSPENSION,)),
    'separation': ('Separation', (Kind.SEPARATION,)),
    'note': ('Note', (Kind.NOTE,)),
}
CATEGORY_OF = {k: c for c, (_label, kinds) in CATEGORIES.items() for k in kinds}
STATE_LABEL = {'waiting': 'Waiting', 'scheduled': 'Scheduled', 'applied': 'Applied', 'declined': 'Declined',
               'cancelled': 'Cancelled'}
# A request's state; an approved one has become an event and is listed as that event.
_REQ_STATE = {ReqStatus.PENDING: 'waiting', ReqStatus.REJECTED: 'declined', ReqStatus.CANCELLED: 'cancelled'}
BatchStatus = CareerBatch.Status
_BATCH_STATE = {BatchStatus.PENDING: 'waiting', BatchStatus.DECLINED: 'declined', BatchStatus.CANCELLED: 'cancelled'}
_HEADER_FIELDS = ('kind', 'effectiveDate', 'reason')
_EFFECTIVE = '$.changes[*] ? (@.field == "effectiveDate").to'
CSV_LIMIT = 20000


def categories() -> list[dict]:
    return [{'value': k, 'label': label} for k, (label, _kinds) in CATEGORIES.items()]


def _query(query) -> dict:
    q = plain(validate(EventsQueryIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))
    if q.get('category') and q['category'] not in CATEGORIES:
        q.pop('category')
    return q


def _sides(user: AuthUser, q: dict):
    """The events, the waiting, declined or cancelled career requests and the rows of submitted mass events that have
    not become events, matching every filter but the state, as querysets with the same columns (rid, src, emp, knd,
    eff, st, created)."""
    _hr(user)
    cid = company_id_of(user)
    ev = (CareerEvent.objects.for_company(cid)
          .annotate(rid=F('id'), src=Value('event', output_field=TextField()), emp=F('employee_id'), knd=F('kind'),
                    eff=F('effective_date'), st=F('status'), created=F('created_at')))
    req = (ProfileChangeRequest.objects.for_company(cid).filter(section='career', status__in=list(_REQ_STATE))
           .annotate(rid=F('id'), src=Value('request', output_field=TextField()), emp=F('employee_id'),
                     knd=KeyTextTransform('kind', 'summary'),
                     eff=RawSQL('''(jsonb_path_query_first("profile_change_request"."summary", %s::jsonpath) #>> '{}')::date''',
                                [_EFFECTIVE], output_field=DateField()),
                     st=Case(*(When(status=s, then=Value(v)) for s, v in _REQ_STATE.items()), output_field=TextField()),
                     created=F('created_at')))
    bat = (CareerBatchRow.objects.for_company(cid)
           .filter(batch__status__in=list(_BATCH_STATE), batch__submitted_at__isnull=False)
           .annotate(rid=F('id'), src=Value('batch', output_field=TextField()), emp=F('employee_id'), knd=F('batch__kind'),
                     eff=F('batch__effective_date'),
                     st=Case(*(When(batch__status=s, then=Value(v)) for s, v in _BATCH_STATE.items()), output_field=TextField()),
                     created=F('batch__submitted_at')))
    sides = []
    for qs in (ev, req, bat):
        if q.get('employeeId'):
            qs = qs.filter(employee_id=q['employeeId'])
        if q.get('from'):
            qs = qs.filter(eff__gte=q['from'])
        if q.get('to'):
            qs = qs.filter(eff__lte=q['to'])
        if q.get('category'):
            qs = qs.filter(knd__in=[str(k) for k in CATEGORIES[q['category']][1]])
        # The place the person had on the event's date: a transfer is found under the branch it moved them to.
        sides.append(qs.filter(placed_in(cid, q, on_ref='eff')))
    return cid, sides[0], sides[1], sides[2]


_COLS = ('rid', 'src', 'emp', 'knd', 'eff', 'st', 'created')


def _selected(ev, req, bat, state: str | None):
    """One list (a SQL union) of the events, requests and mass-event rows in `state` (every state when None)."""
    if state in ('waiting', 'declined'):
        ev = ev.none()
    elif state in ('scheduled', 'applied'):
        req, bat = req.none(), bat.none()
    if state:
        ev, req, bat = ev.filter(st=state), req.filter(st=state), bat.filter(st=state)
    return ev.values(*_COLS).union(req.values(*_COLS), bat.values(*_COLS), all=True).order_by('-eff', '-created')


def _counts(ev, req, bat) -> dict:
    e = ev.aggregate(**{s: Count('pk', filter=Q(status=s)) for s in ('scheduled', 'applied', 'cancelled')})
    r = req.aggregate(**{v: Count('pk', filter=Q(status=s)) for s, v in _REQ_STATE.items()})
    b = bat.aggregate(**{v: Count('pk', filter=Q(batch__status=s)) for s, v in _BATCH_STATE.items()})
    return {'waiting': r['waiting'] + b['waiting'], 'scheduled': e['scheduled'], 'applied': e['applied'],
            'declined': r['declined'] + b['declined'], 'cancelled': e['cancelled'] + r['cancelled'] + b['cancelled']}


def _rows(cid: str, picked: list[dict]) -> list[dict]:
    """The register's rows for a page of (rid, src, ...): the employee, event, reason, before and after."""
    ev_ids = [r['rid'] for r in picked if r['src'] == 'event']
    req_ids = [r['rid'] for r in picked if r['src'] == 'request']
    bat_ids = [r['rid'] for r in picked if r['src'] == 'batch']
    evs = {r['id']: r for r in CareerEvent.objects.for_company(cid).filter(pk__in=ev_ids).values(
        'id', 'employee_id', 'details', 'before', 'note', 'file_id', 'created_at', file_name=F('file__filename'),
        by=F('created_by__name'))}
    reqs = {r['id']: r for r in ProfileChangeRequest.objects.for_company(cid).filter(pk__in=req_ids).values(
        'id', 'summary', 'reason', 'proof_file_id', 'decided_at', 'decision_reason', file_name=F('proof_file__filename'),
        by=F('requested_by__name'), decided_by_name=F('decided_by__name'))}
    bats = {r['id']: r for r in CareerBatchRow.objects.for_company(cid).filter(pk__in=bat_ids).values(
        'id', 'details', 'note', 'file_id', 'batch_id', file_name=F('file__filename'), reason=F('batch__reason'),
        by=F('batch__submitted_by__name'), decided_at=F('batch__decided_at'), decision_reason=F('batch__decision_reason'),
        decided_by_name=F('batch__decided_by__name'))}
    people = {r['id']: r for r in Employee.objects.for_company(cid).filter(pk__in={r['emp'] for r in picked})
              .values('id', 'name_en', 'emp_code')}
    names: dict = {}
    out = []
    for p in picked:
        kind = p['knd'] or 'note'
        person = people.get(p['emp']) or {}
        row = {'id': str(p['rid']), 'source': p['src'], 'employeeId': str(p['emp']), 'name': person.get('name_en'),
               'code': person.get('emp_code'), 'kind': kind, 'event': Kind(kind).label if kind in Kind.values else kind,
               'category': CATEGORY_OF.get(kind), 'categoryLabel': CATEGORIES.get(CATEGORY_OF.get(kind), ('',))[0] or None,
               'effectiveDate': p['eff'], 'state': p['st'], 'requestedOn': p['created']}
        if p['src'] == 'event':
            e = evs[p['rid']]
            d = e['details'] or {}
            if e['before'] is not None:
                now = e['before']
            elif p['st'] == EventStatus.SCHEDULED:
                now = career_mod._snapshot(str(e['employee_id']), p['eff'])
            else:
                now = None
            changes = career_mod.detail_changes(d, now, names)
            row.update(reason=d.get('reason'), note=e['note'], requestedBy=e['by'],
                       file={'id': str(e['file_id']), 'filename': e['file_name']} if e['file_id'] else None)
        elif p['src'] == 'batch':
            b = bats[p['rid']]
            now = career_mod._snapshot(str(p['emp']), p['eff']) if p['st'] == 'waiting' else None
            changes = career_mod.detail_changes(b['details'] or {}, now, names)
            row.update(reason=b['reason'], note=b['note'], requestedBy=b['by'], decidedBy=b['decided_by_name'],
                       decidedAt=b['decided_at'], decisionReason=b['decision_reason'], batchId=str(b['batch_id']),
                       file={'id': str(b['file_id']), 'filename': b['file_name']} if b['file_id'] else None)
        else:
            r = reqs[p['rid']]
            lines = (r['summary'] or {}).get('changes') or []
            changes = [x for x in lines if x.get('field') not in _HEADER_FIELDS]
            reason = next((x.get('to') for x in lines if x.get('field') == 'reason'), None)
            row.update(reason=reason, note=r['reason'], requestedBy=r['by'], decidedBy=r['decided_by_name'],
                       decidedAt=r['decided_at'], decisionReason=r['decision_reason'],
                       file={'id': str(r['proof_file_id']), 'filename': r['file_name']} if r['proof_file_id'] else None)
        row['changes'] = [{'label': x['label'], 'from': x.get('from'), 'to': x.get('to')} for x in changes
                          if x.get('field') != 'reason']
        out.append(row)
    return out


def events(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/events: a page of the register in one state, the count of each state from the same filters, and
    the categories to filter by."""
    q = _query(query)
    cid, ev, req, bat = _sides(user, q)
    union = _selected(ev, req, bat, q.get('state'))
    total = union.count()
    size, page = q['pageSize'], q['page']
    picked = list(union[(page - 1) * size:page * size])
    return {'events': _rows(cid, picked), 'total': total, 'page': page, 'pageSize': size, 'counts': _counts(ev, req, bat),
            'categories': categories()}


def _lines(changes: list[dict], side: str) -> str:
    return '; '.join(f"{c['label']}: {c[side]}" for c in changes if c.get(side) not in (None, ''))


CSV_COLUMNS = (
    ('code', 'Employee code'), ('name', 'Employee'), ('categoryLabel', 'Event category'), ('event', 'Event'),
    ('reason', 'Event reason'), ('effectiveDate', 'Effective date', 'date'), ('before', 'Before'), ('after', 'After'),
    ('stateLabel', 'State'), ('requestedBy', 'Requested by'), ('requestedOnDate', 'Requested on', 'date'),
)


def events_csv(user: AuthUser, query: dict | None = None) -> HttpResponse:
    """GET /people/events.csv: every row of the state and filters (no paging), dates in Bikram Sambat."""
    from empora.core.clock import NPT
    q = _query(query)
    cid, ev, req, bat = _sides(user, q)
    rows = _rows(cid, list(_selected(ev, req, bat, q.get('state'))[:CSV_LIMIT]))
    for r in rows:
        r.update(before=_lines(r['changes'], 'from'), after=_lines(r['changes'], 'to'), stateLabel=STATE_LABEL.get(r['state']),
                 requestedOnDate=r['requestedOn'].astimezone(NPT).date() if r['requestedOn'] else None)
    audit('export', 'career_event', actor_id=user.id,
          after={'rows': len(rows), 'filters': {k: v for k, v in q.items() if k not in ('page', 'pageSize')}})
    return table_response(Table(cols(*CSV_COLUMNS), rows, f"employee-events-{q.get('state') or 'all'}"))


def event_file(user: AuthUser, id_: str) -> dict:
    """GET /people/events/<id>/file: the document of an event or of a career request waiting for approval (HR)."""
    from empora.files.store import read_file
    _hr(user)
    cid = company_id_of(user)
    if not is_uuid(str(id_)):
        raise NotFoundError('event not found')
    file_id = (CareerEvent.objects.for_company(cid).filter(pk=id_).values_list('file_id', flat=True).first()
               or ProfileChangeRequest.objects.for_company(cid).filter(pk=id_, section='career')
               .values_list('proof_file_id', flat=True).first()
               or CareerBatchRow.objects.for_company(cid).filter(pk=id_).values_list('file_id', flat=True).first())
    if not file_id:
        raise NotFoundError('no document on this event')
    audit('view_file', 'career_event', actor_id=user.id, row_id=str(id_))
    return read_file(cid, str(file_id))
