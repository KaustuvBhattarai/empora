"""
The company-wide approval tracker (EV-7), as RigoHR's Approval Tracker: every request of every employee that went
through approvals, pending or finished, for HR and administrators, with HR's overrides.

States: pending; waiting additional approval (a later level); approval overdue (pending longer than the company's
approval reminder time, notifications.policy slaHours, 24 hours unless set); event crossed (the request's own date,
such as a leave's first day, has passed while it waits); approved; rejected or cancelled. Each row has the employee and
their place today, the request, its dates, each level's state, who it is pending on, and the flags.

Overrides, each with a note that is kept on the request and in the audit log:
- Force approve: HR approves the level whose own approver cannot (recorded as an override; never their own request).
- Change approver: the pending level is given to a named person, who is told.
- Cancel: the module's own cancel (leave, attendance corrections, overtime, travel, letters, resignations, profile and
  HR changes); a module without one is cancelled from its own page.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.db.models import Case, Count, DateField, F, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Now
from django.http import HttpResponse
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import NPT, now as clock_now, npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.settings_store import get_setting
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import (AppUser, Employee, EmployeeAssignment, LeaveRequest, OtRequest, ProfileChangeRequest,
                              RegularisationRequest, TravelRequest, WorkflowInstance)
from empora.reports.csv import Table, cols, table_response
from empora.reports.service import placed_in

from .flows import REQUEST_TYPES, employee_users, step_label
from .service import (INSTANCE_FIELDS, _append_routing, _current_step, _inst, _iso_ms, _notify_step_approvers, _recompute_after,
                      act, approvers_for_step, decided_earlier_step, instance_in, maker_users, party_users, summaries)

State = WorkflowInstance.State
TYPE_LABEL = {t.type: t.label for t in REQUEST_TYPES}
TRACKER_STATES = ('pending', 'further', 'overdue', 'crossed', 'approved', 'declined')
STATE_LABEL = {'pending': 'Pending', 'further': 'Waiting additional approval', 'overdue': 'Approval overdue',
               'crossed': 'Event crossed', 'approved': 'Approved', 'declined': 'Rejected or cancelled'}
CSV_LIMIT = 20000


class TrackerQueryIn(serializers.Serializer):
    state = serializers.ChoiceField(TRACKER_STATES, required=False)
    objectType = serializers.ChoiceField(tuple(TYPE_LABEL), required=False)
    leaveTypeId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=200, default=50)


TrackerQueryIn._declared_fields['from'] = IsoDateField(required=False)
TrackerQueryIn._declared_fields['to'] = IsoDateField(required=False)


class NoteIn(serializers.Serializer):
    note = serializers.CharField(min_length=3, max_length=500)


class ReassignIn(NoteIn):
    userId = serializers.UUIDField()


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def sla_hours(company_id: str) -> int:
    """The company's approval reminder time (Settings, notifications), the tracker's 'overdue'."""
    v = (get_setting(company_id, 'notifications.policy') or {}).get('slaHours')
    return int(v) if isinstance(v, (int, float)) and v > 0 else 24


def _own_date(model, field: str) -> Subquery:
    return Subquery(model.objects.for_company(OuterRef('company_id')).filter(pk=OuterRef('object_id')).values(field)[:1])


def _event_date() -> Case:
    """The request's own date: a leave's first day, the day a correction or overtime is for, a trip's start."""
    return Case(When(object_type='leave_request', then=_own_date(LeaveRequest, 'from_date')),
                When(object_type='regularisation_request', then=_own_date(RegularisationRequest, 'local_date')),
                When(object_type='ot_request', then=_own_date(OtRequest, 'local_date')),
                When(object_type='travel_request', then=_own_date(TravelRequest, 'from_date')),
                default=Value(None), output_field=DateField())


def _state_q(today, cutoff) -> dict:
    pending = Q(state=State.PENDING)
    return {'pending': pending, 'further': pending & Q(current_step__gt=0), 'overdue': pending & Q(created_at__lt=cutoff),
            'crossed': pending & Q(event_date__lt=today), 'approved': Q(state=State.APPROVED),
            'declined': Q(state__in=(State.REJECTED, State.CANCELLED))}


def _filtered(cid: str, q: dict):
    qs = WorkflowInstance.objects.for_company(cid).annotate(event_date=_event_date())
    if q.get('objectType'):
        qs = qs.filter(object_type=q['objectType'])
    if q.get('leaveTypeId'):
        leave = LeaveRequest.objects.for_company(cid).filter(leave_type_id=q['leaveTypeId']).values('id')
        qs = qs.filter(object_type='leave_request', object_id__in=leave)
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    if q.get('from'):
        qs = qs.filter(created_at__gte=datetime.combine(date_of(q['from']), time(0), tzinfo=NPT))
    if q.get('to'):
        qs = qs.filter(created_at__lt=datetime.combine(date_of(q['to']) + timedelta(days=1), time(0), tzinfo=NPT))
    return qs.filter(placed_in(cid, q, on=npt_today()))


def date_of(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _query(query) -> dict:
    return plain(validate(TrackerQueryIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))


def _selected(user: AuthUser, q: dict):
    cid = _hr(user)
    today = npt_today()
    cutoff = clock_now() - timedelta(hours=sla_hours(cid))
    base = _filtered(cid, q)
    sq = _state_q(today, cutoff)
    qs = base.filter(sq[q['state']]) if q.get('state') else base
    return cid, base, sq, qs.order_by('-created_at', '-id'), today, cutoff


def _progress(inst: dict) -> list[dict]:
    """Each level (L1, L2, ...) as approved, pending, waiting, rejected or cancelled."""
    cur, st = inst['current_step'], inst['state']
    out = []
    for i, s in enumerate(inst['steps']):
        if st == State.APPROVED or i < cur:
            v = 'approved'
        elif i == cur:
            v = {'pending': 'pending', 'rejected': 'rejected', 'cancelled': 'cancelled'}.get(st, 'pending')
        else:
            v = 'waiting' if st == State.PENDING else 'skipped'
        out.append({'level': i + 1, 'label': step_label(s), 'state': v})
    return out


def _title(inst: dict, summary: dict) -> str:
    label = TYPE_LABEL.get(inst['object_type'], inst['object_type'].replace('_', ' ').capitalize())
    if inst['object_type'] == 'leave_request' and summary.get('leaveTypeName'):
        days = summary.get('days')
        return f"{label}: {summary['leaveTypeName']}" + (f" ({days} {'day' if days == 1 else 'days'})" if days else '')
    return label


def _rows(cid: str, page: list[dict], today, sla: int) -> list[dict]:
    insts = [_inst(r) for r in page]
    cards = summaries(insts) if insts else {}
    on_today = EmployeeAssignment.objects.for_company(cid).filter(employee=OuterRef('pk'), valid__contains=today)
    people = {str(e['id']): e for e in Employee.objects.for_company(cid).filter(pk__in={i['employee_id'] for i in insts if i['employee_id']})
              .annotate(branch_name=Subquery(on_today.values('branch__name_en')[:1]),
                        unit_name=Subquery(on_today.values('org_unit__name_en')[:1]))
              .values('id', 'name_en', 'emp_code', 'designation', 'job_level', 'branch_name', 'unit_name')}
    cache: dict = {}
    waiting_on = {}
    for i in insts:
        if i['state'] == State.PENDING and 0 <= i['current_step'] < len(i['steps']):
            waiting_on[i['id']] = approvers_for_step(cid, i.get('employee_id'), _current_step(i), cache)
    names = dict(AppUser.objects.for_company(cid).filter(pk__in={u for v in waiting_on.values() for u in v})
                 .values_list('id', 'name'))
    names = {str(k): v for k, v in names.items()}
    now = clock_now()
    out = []
    for i, raw in zip(insts, page):
        e = people.get(i['employee_id'] or '') or {}
        pending = i['state'] == State.PENDING
        ev = raw.get('event_date')
        flags = []
        if pending and ev and ev < today:
            flags.append('crossed')
        if pending and i['created_at'] < now - timedelta(hours=sla):
            flags.append('overdue')
        summary = cards.get(i['id']) or {}
        out.append({
            'id': i['id'], 'objectType': i['object_type'], 'objectId': i['object_id'],
            'typeLabel': TYPE_LABEL.get(i['object_type'], i['object_type']), 'title': _title(i, summary),
            'employee': {'id': i['employee_id'], 'name': e.get('name_en'), 'code': e.get('emp_code'), 'level': e.get('job_level'),
                         'designation': e.get('designation'), 'branch': e.get('branch_name'), 'department': e.get('unit_name')}
            if i['employee_id'] else None,
            'eventDate': ev, 'requestedAt': i['created_at'], 'completedAt': i['completed_at'], 'state': i['state'],
            'progress': _progress(i),
            'pendingOn': [{'id': u, 'name': names.get(u)} for u in waiting_on.get(i['id'], [])],
            'flags': flags, 'summary': summary,
            # What HR can do from the tracker: Force approve and Change approver while it waits; Cancel through the
            # request's own module unless it already ended.
            'canForce': pending, 'canReassign': pending,
            'canCancel': i['state'] in (State.PENDING, State.APPROVED) and _canceller(i['object_type']) is not None,
        })
    return out


def tracker(user: AuthUser, query: dict | None = None) -> dict:
    """GET /workflow/tracker: a page of requests in a state, the count of each state from the same filters, and the
    request types to filter by."""
    q = _query(query)
    cid, base, sq, qs, today, _cutoff = _selected(user, q)
    counts = base.aggregate(**{k: Count('pk', filter=v) for k, v in sq.items()})
    total = qs.count()
    size, page = q['pageSize'], q['page']
    rows = list(qs[(page - 1) * size:page * size].values(*INSTANCE_FIELDS, 'event_date'))
    return {'requests': _rows(cid, rows, today, sla_hours(cid)), 'total': total, 'page': page, 'pageSize': size, 'counts': counts,
            'types': [{'value': t.type, 'label': t.label} for t in REQUEST_TYPES], 'slaHours': sla_hours(cid)}


CSV_COLUMNS = (
    ('code', 'Employee code'), ('name', 'Employee'), ('level', 'Level'), ('designation', 'Job title'), ('branch', 'Branch'),
    ('department', 'Department'), ('title', 'Request'), ('eventDate', 'Event date', 'date'), ('requestedOn', 'Requested on', 'date'),
    ('progressText', 'Progress'), ('pendingOnText', 'Pending on'), ('flagsText', 'Flags'), ('stateLabel', 'State'),
)
_LEVEL_WORD = {'approved': 'approved', 'pending': 'pending', 'waiting': 'waiting', 'rejected': 'rejected', 'cancelled': 'cancelled',
               'skipped': 'not reached'}
_STATE_WORD = {'pending': 'Pending', 'approved': 'Approved', 'rejected': 'Rejected', 'cancelled': 'Cancelled'}


def tracker_csv(user: AuthUser, query: dict | None = None) -> HttpResponse:
    """GET /workflow/tracker.csv: every request the state and filters select (no paging), dates in Bikram Sambat."""
    q = _query(query)
    cid, _base, _sq, qs, today, _cutoff = _selected(user, q)
    rows = _rows(cid, list(qs[:CSV_LIMIT].values(*INSTANCE_FIELDS, 'event_date')), today, sla_hours(cid))
    for r in rows:
        e = r['employee'] or {}
        r.update(code=e.get('code'), name=e.get('name'), level=e.get('level'), designation=e.get('designation'),
                 branch=e.get('branch'), department=e.get('department'),
                 requestedOn=r['requestedAt'].astimezone(NPT).date() if r['requestedAt'] else None,
                 progressText=', '.join(f"L{p['level']} {_LEVEL_WORD[p['state']]}" for p in r['progress']),
                 pendingOnText=', '.join(p['name'] or '' for p in r['pendingOn']),
                 flagsText=', '.join(STATE_LABEL[f] for f in r['flags']), stateLabel=_STATE_WORD.get(r['state'], r['state']))
    audit('export', 'workflow_instance', actor_id=user.id,
          after={'rows': len(rows), 'filters': {k: v for k, v in q.items() if k not in ('page', 'pageSize')}})
    return table_response(Table(cols(*CSV_COLUMNS), rows, f"approval-tracker-{q.get('state') or 'all'}"))


# ---------------------------------------------------------------- overrides

def _instance(user: AuthUser, id_) -> dict:
    inst = instance_in(_hr(user), id_)
    if not inst:
        raise NotFoundError('approval not found')
    return inst


def force_approve(user: AuthUser, id_, body: dict) -> dict:
    """POST /workflow/<id>/force-approve {note}: HR approves the pending level for an approver who cannot."""
    note = validate(NoteIn, body or {})['note'].strip()
    inst = _instance(user, id_)
    with transaction.atomic():
        state = act(instance_id=inst['id'], user=user, decision='approve', reason=note, force=True)
    _recompute_after(inst.get('employee_id'))
    return {'state': state}


def reassign(user: AuthUser, id_, body: dict) -> dict:
    """POST /workflow/<id>/reassign {userId, note}: the pending level goes to the chosen person (RigoHR's Change
    Approver), who is told; the level keeps its place and name, and the step it replaced is kept with it."""
    b = plain(validate(ReassignIn, body or {}))
    cid = _hr(user)
    with transaction.atomic():
        inst = _inst(WorkflowInstance.objects.for_company(cid).select_for_update().filter(pk=_instance(user, id_)['id'])
                     .values(*INSTANCE_FIELDS).first())
        if inst['state'] != State.PENDING:
            raise ConflictError(f"request already {inst['state']}")
        target = (AppUser.objects.for_company(cid).filter(pk=b['userId'], status=AppUser.Status.ACTIVE)
                  .values('id', 'name').first())
        if not target:
            raise BadRequestError('choose someone who can sign in to this company')
        uid = str(target['id'])
        if inst.get('employee_id') and uid in {str(u) for u in employee_users([inst['employee_id']], active_only=False)
                                               .values_list('id', flat=True)}:
            raise BadRequestError('the person the request is about cannot approve it')
        if uid in party_users(inst) or uid in maker_users(inst) or decided_earlier_step(uid, inst):
            raise BadRequestError(f"{target['name']} made this request, is a party to it or decided an earlier level, so they cannot "
                                  'approve it')
        cur = inst['current_step']
        old = inst['steps'][cur]
        new_step = {'kind': 'user', 'userId': uid, 'label': step_label(old), 'reassignedFrom': old,
                    **({'minAmount': old['minAmount']} if old.get('minAmount') is not None else {})}
        steps = [*inst['steps'][:cur], new_step, *inst['steps'][cur + 1:]]
        WorkflowInstance.objects.for_company(cid).filter(pk=inst['id']).update(steps=steps)
        _append_routing(inst['id'], [{'step': cur, 'at': _iso_ms(datetime.now(NPT)),
                                      'notes': [f"Approver changed to {target['name']} by {user.name}: {b['note']}"]}])
        audit('reassign', inst['object_type'], actor_id=user.id, row_id=inst['object_id'],
              after={'instanceId': inst['id'], 'step': cur, 'from': old, 'to': uid, 'note': b['note']})
        label = TYPE_LABEL.get(inst['object_type'], 'A request')
        _notify_step_approvers({**inst, 'steps': steps}, 'Approval needed', f"{label} was passed to you for approval: {b['note']}")
    return {'ok': True, 'approver': {'id': uid, 'name': target['name']}}


def _cancel_change_request(user: AuthUser, object_id: str, _note: str) -> None:
    from empora.people.change_requests import cancel_request
    with transaction.atomic():
        row = (ProfileChangeRequest.objects.for_company(company_id_of(user)).select_for_update()
               .filter(pk=object_id, status=ProfileChangeRequest.Status.PENDING).first())
        if not row:
            raise ConflictError('only a change waiting for approval can be cancelled')
        cancel_request(row, user.id)


def _canceller(object_type: str):
    """Each module's own cancel, as HR uses it."""
    from empora.people.change_requests import CHANGE_TYPES
    if object_type == 'leave_request':
        from empora.leave.services import cancel_request
        return lambda u, oid, note: cancel_request(u, oid, {'reason': note})
    if object_type == 'regularisation_request':
        from empora.regularisation.services import cancel_request
        return lambda u, oid, _note: cancel_request(u, oid)
    if object_type == 'ot_request':
        from empora.ot.services import cancel_request
        return lambda u, oid, _note: cancel_request(u, oid)
    if object_type == 'travel_request':
        from empora.expenses.services import cancel_trip
        return lambda u, oid, _note: cancel_trip(u, oid)
    if object_type == 'letter_request':
        from empora.documents.services import cancel_request
        return lambda u, oid, _note: cancel_request(u, oid)
    if object_type == 'resignation':
        from empora.lifecycle.api import cancel_exit
        return lambda u, oid, note: cancel_exit(u, oid, {'reason': note})
    if object_type in CHANGE_TYPES:
        return _cancel_change_request
    if object_type == 'career_batch':
        from empora.people.mass_events import cancel as cancel_batch
        return lambda u, oid, note: cancel_batch(u, oid, {'note': note} if note else {})
    if object_type in ('acting', 'deputation'):
        from empora.relations.assignment_flow import withdraw
        return lambda u, oid, _note: withdraw(u, oid)
    return None


def cancel(user: AuthUser, id_, body: dict) -> dict:
    """POST /workflow/<id>/cancel {note}: the request is cancelled by its own module (an approved leave gives its days
    back) and its approval ends as cancelled."""
    note = validate(NoteIn, body or {})['note'].strip()
    inst = _instance(user, id_)
    if inst['state'] in (State.REJECTED, State.CANCELLED):
        raise ConflictError(f"request already {inst['state']}")
    fn = _canceller(inst['object_type'])
    if fn is None:
        raise ConflictError('this kind of request is cancelled from its own page')
    with transaction.atomic():
        fn(user, inst['object_id'], note)
        WorkflowInstance.objects.for_company(inst['company_id']).filter(pk=inst['id']).update(state=State.CANCELLED,
                                                                                               completed_at=Now())
        _append_routing(inst['id'], [{'step': inst['current_step'], 'at': _iso_ms(datetime.now(NPT)),
                                      'notes': [f'Cancelled by {user.name}: {note}']}])
        audit('tracker_cancel', inst['object_type'], actor_id=user.id, row_id=inst['object_id'],
              after={'instanceId': inst['id'], 'from': inst['state'], 'note': note})
    _recompute_after(inst.get('employee_id'))
    return {'state': State.CANCELLED}
