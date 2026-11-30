"""
Branch manager and department head appointments (docs/rigo-parity CH-8; Rigo's Employee Events and Approval ›
Assignment).

An appointment (HeadAssignment) names an employee as the head of a branch or a unit, Regular or Acting, from a start
date to an optional end date. HR requests it and the configured approval chain decides it (request type
`head_assignment`); ending it is a second request (`head_completion`). Approved appointments of one kind never overlap
for one place (the database refuses it: "already assigned").

branch.head_employee and org_unit.head_employee stay what everything reads (hj_manages, hj_is_head, the head approver
kinds). sync_place writes them from the appointment in force: an acting head before the regular one, so the regular
head resumes when the acting appointment ends. It runs when a decision changes a place and every day
(people.jobs.heads_synced), when a start or end date arrives.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from django.db.backends.postgresql.psycopg_any import DateRange

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, Employee, HeadAssignment, OrgUnit
from empora.notifications.service import notify, user_id_for_employee

from .serializers import HeadCompleteIn, HeadIn, HeadsQuery

Status = HeadAssignment.Status
Kind = HeadAssignment.Kind
IN_FORCE = (Status.APPROVED, Status.COMPLETED)
REQUEST, COMPLETION = 'head_assignment', 'head_completion'
KIND_LABEL = {'regular': 'Regular', 'acting': 'Acting'}
ROLE_LABEL = {'branch': 'Branch manager', 'unit': 'Department head'}


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _end(valid) -> date | None:
    """The last day of an appointment (the range's upper bound is the day after), or None when open."""
    return valid.upper - timedelta(days=1) if valid and valid.upper else None


def _range(start: str, end: str | None) -> DateRange:
    s, e = date.fromisoformat(start), date.fromisoformat(end) if end else None
    if e and e < s:
        raise BadRequestError('the end date is before the start date')
    return DateRange(s, e + timedelta(days=1) if e else None, '[)')


def heads(company_id: str):
    return HeadAssignment.objects.for_company(company_id)


def _place_q(scope: str, place_id: str) -> Q:
    return Q(branch_id=place_id) if scope == 'branch' else Q(org_unit_id=place_id)


# ---------------------------------------------------------------- the head in force

def sync_place(company_id: str, scope: str, place_id: str, today: date | None = None, actor_id: str | None = None) -> None:
    """Write the head in force on `today` to the branch or unit: an acting appointment before a regular one (the latest
    start first). A place with no appointment at all keeps the head it has."""
    today = today or npt_today()
    rows = heads(company_id).filter(_place_q(scope, place_id), status__in=IN_FORCE)
    if not rows.exists():
        return
    now = (rows.filter(valid__contains=today)
           .order_by(F('kind').asc(), F('valid__startswith').desc())  # 'acting' sorts before 'regular'
           .values_list('employee_id', flat=True).first())
    model = Branch if scope == 'branch' else OrgUnit
    place = model.objects.for_company(company_id).filter(pk=place_id)
    before = place.values_list('head_employee_id', flat=True).first()
    if str(before or '') == str(now or ''):
        return
    place.update(head_employee_id=now)
    audit('update', 'branch' if scope == 'branch' else 'org_unit', actor_id=actor_id, row_id=str(place_id),
          before={'headEmployeeId': before and str(before)},
          after={'headEmployeeId': now and str(now), 'source': 'head_assignment'})


def sync_all(today: date | None = None) -> int:
    """Daily: every place with appointments takes the head in force today. Returns how many places were looked at.
    Reads across companies on purpose (each place is then synced within its own company)."""
    today = today or npt_today()
    places = (HeadAssignment.objects.filter(status__in=IN_FORCE)
              .values_list('company_id', 'branch_id', 'org_unit_id').distinct())
    n = 0
    for company_id, branch_id, unit_id in places:
        with transaction.atomic():
            sync_place(str(company_id), 'branch' if branch_id else 'unit', str(branch_id or unit_id), today)
        n += 1
    return n


def set_directly(company_id: str, scope: str, place_id: str, employee_id: str | None, actor_id: str) -> None:
    """Org structure's head field (an HR edit, kept for the API): recorded as a regular appointment from today, the
    previous regular one ending yesterday, so the appointments stay the one account of who heads what."""
    today = npt_today()
    model = Branch if scope == 'branch' else OrgUnit
    head_now = model.objects.for_company(company_id).filter(pk=place_id).values_list('head_employee_id', flat=True).first()
    if str(head_now or '') == str(employee_id or ''):
        return   # unchanged (also when the head in force is an acting one)
    current = heads(company_id).filter(_place_q(scope, place_id), kind=Kind.REGULAR, status__in=IN_FORCE,
                                       valid__contains=today).first()
    if current and employee_id and str(current.employee_id) == str(employee_id):
        return
    if current:
        if current.valid.lower >= today:
            heads(company_id).filter(pk=current.pk).update(status=Status.CANCELLED, updated_at=Now())
        else:
            heads(company_id).filter(pk=current.pk).update(valid=DateRange(current.valid.lower, today, '[)'),
                                                           status=Status.COMPLETED, updated_at=Now())
    if employee_id:
        HeadAssignment.objects.create(
            company_id=company_id, branch_id=place_id if scope == 'branch' else None,
            org_unit_id=place_id if scope == 'unit' else None, employee_id=employee_id, kind=Kind.REGULAR,
            valid=DateRange(today, None, '[)'), status=Status.APPROVED, note='Set on Org structure', requested_by_id=actor_id)
    sync_place(company_id, scope, place_id, today, actor_id)


# ---------------------------------------------------------------- reading

_COLS = ('id', 'branch_id', 'org_unit_id', 'employee_id', 'kind', 'reason', 'valid', 'letter_no', 'file_id', 'note',
         'status', 'completion_end', 'completion_note', 'created_at')


def _state(r: dict, today: date) -> str:
    """The row's state as the list shows it (dot and word)."""
    if r['status'] in (Status.REQUESTED, Status.REJECTED, Status.CANCELLED):
        return r['status']
    if r['completion_end']:
        return 'completion_requested'
    v = r['valid']
    if v.lower > today:
        return 'upcoming'
    if v.upper and v.upper <= today:
        return 'ended'
    return 'in_force'


def _view(r: dict, today: date) -> dict:
    scope = 'branch' if r['branch_id'] else 'unit'
    return {
        'id': str(r['id']), 'scope': scope, 'role': ROLE_LABEL[scope],
        'placeId': str(r['branch_id'] or r['org_unit_id']), 'placeName': r['branch_name'] or r['unit_name'],
        'employeeId': str(r['employee_id']), 'employeeName': r['employee_name'], 'empCode': r['emp_code'],
        'kind': r['kind'], 'kindLabel': KIND_LABEL[r['kind']], 'reason': r['reason'],
        'startDate': r['valid'].lower, 'endDate': _end(r['valid']), 'letterNo': r['letter_no'],
        'fileId': r['file_id'] and str(r['file_id']), 'note': r['note'], 'status': r['status'],
        'state': _state(r, today), 'completionEnd': r['completion_end'], 'completionNote': r['completion_note'],
        'requestedBy': r['requested_by_name'], 'createdAt': r['created_at'],
    }


def _rows(company_id: str):
    return heads(company_id).values(
        *_COLS, branch_name=F('branch__name_en'), unit_name=F('org_unit__name_en'), employee_name=F('employee__name_en'),
        emp_code=F('employee__emp_code'), requested_by_name=F('requested_by__name'))


def list_heads(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/heads?scope=branch|unit&view=current|history&q=&branchId=&orgUnitId=&kind=: Rigo's Branch managers
    and Department heads (current, upcoming and waiting) and History (ended, rejected, cancelled)."""
    _hr(user)
    company_id = company_id_of(user)
    q = validate(HeadsQuery, query or {})
    today = npt_today()
    rs = _rows(company_id)
    if q.get('scope') == 'branch':
        rs = rs.filter(branch_id__isnull=False)
    elif q.get('scope') == 'unit':
        rs = rs.filter(org_unit_id__isnull=False)
    # An open appointment has no upper bound: say so, or NOT (NULL <= today) would drop it from the current list.
    ended = Q(valid__endswith__isnull=False) & Q(valid__endswith__lte=today) & Q(status__in=IN_FORCE)
    gone = Q(status__in=(Status.REJECTED, Status.CANCELLED)) | ended
    rs = rs.filter(gone) if q['view'] == 'history' else rs.exclude(gone)
    if q.get('kind'):
        rs = rs.filter(kind=q['kind'])
    if q.get('branchId'):
        rs = rs.filter(Q(branch_id=q['branchId']) | Q(org_unit__branch_id=q['branchId']))
    if q.get('orgUnitId'):
        rs = rs.filter(org_unit_id=q['orgUnitId'])
    if q.get('q'):
        words = q['q'].strip()
        rs = rs.filter(Q(employee__name_en__icontains=words) | Q(employee__emp_code__icontains=words)
                       | Q(branch__name_en__icontains=words) | Q(org_unit__name_en__icontains=words)
                       | Q(letter_no__icontains=words))
    rs = rs.order_by(F('valid__startswith').desc(), '-created_at')[:500]
    return {'heads': [_view(r, today) for r in rs]}


def appointments_of(company_id: str, employee_id: str) -> list[dict]:
    """The person's approved appointments, for their career timeline (Rigo's "Assignment" category)."""
    today = npt_today()
    rs = _rows(company_id).filter(employee_id=employee_id, status__in=IN_FORCE).order_by(F('valid__startswith').desc())
    return [_view(r, today) for r in rs]


def _load(company_id: str, id_: str, lock: bool = False) -> HeadAssignment:
    qs = heads(company_id).filter(pk=parse_uuid(str(id_)))
    if lock:
        qs = qs.select_for_update()
    h = qs.first()
    if not h:
        raise NotFoundError('appointment not found')
    return h


def head_file(user: AuthUser, id_: str) -> dict:
    """The attached letter (store.read_file shape), HR only, audited."""
    from empora.files.store import read_file
    _hr(user)
    company_id = company_id_of(user)
    h = _load(company_id, id_)
    if not h.file_id:
        raise NotFoundError('no letter is attached')
    audit('view_file', 'head_assignment', actor_id=user.id, row_id=str(h.pk))
    return read_file(company_id, str(h.file_id))


# ---------------------------------------------------------------- requesting

def _check(company_id: str, b: dict, exclude_id: str | None = None) -> tuple[str, str, DateRange]:
    scope = b['scope']
    place_id = str(b.get('branchId' if scope == 'branch' else 'orgUnitId') or '') or None
    if not place_id:
        raise BadRequestError('choose the branch' if scope == 'branch' else 'choose the department')
    model = Branch if scope == 'branch' else OrgUnit
    if not model.objects.for_company(company_id).filter(pk=place_id).exists():
        raise BadRequestError(f"{'branch' if scope == 'branch' else 'department'} does not exist in your company")
    if not Employee.objects.for_company(company_id).filter(pk=b['employeeId'], status=Employee.Status.ACTIVE).exists():
        raise BadRequestError('choose an active employee of your company')
    valid = _range(b['startDate'], b.get('endDate'))
    clash = heads(company_id).filter(_place_q(scope, place_id), kind=b['kind'], valid__overlap=valid,
                                     status__in=(Status.REQUESTED, *IN_FORCE))
    if exclude_id:
        clash = clash.exclude(pk=exclude_id)
    if clash.exists():
        raise ConflictError(f"already assigned: this {'branch' if scope == 'branch' else 'department'} has a "
                            f"{KIND_LABEL[b['kind']].lower()} head for those dates")
    return scope, place_id, valid


def _summary(h: HeadAssignment) -> str:
    place = h.branch.name_en if h.branch_id else h.org_unit.name_en
    until = f' until {bs_label(_end(h.valid))}' if h.valid.upper else ''
    return (f"{h.employee.name_en} as {KIND_LABEL[h.kind].lower()} "
            f"{ROLE_LABEL['branch' if h.branch_id else 'unit'].lower()} of {place} from {bs_label(h.valid.lower)}{until}")


def create_head(user: AuthUser, body: dict) -> dict:
    """POST /people/heads: request an appointment; the approval chain for `head_assignment` decides it."""
    from empora.files.store import attach_file
    from empora.workflow.services import start_workflow
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(HeadIn, body))
    scope, place_id, valid = _check(company_id, b)
    with transaction.atomic():
        h = HeadAssignment.objects.create(
            company_id=company_id, branch_id=place_id if scope == 'branch' else None,
            org_unit_id=place_id if scope == 'unit' else None, employee_id=b['employeeId'], kind=b['kind'],
            reason=b.get('reason') or None, valid=valid, letter_no=b.get('letterNo') or None, note=b.get('note') or None,
            requested_by_id=user.id)
        if b.get('fileId'):
            attach_file(company_id=company_id, file_id=b['fileId'], user_id=user.id, purpose='head_letter',
                        attached_to=f'head_assignment:{h.pk}')
            heads(company_id).filter(pk=h.pk).update(file_id=b['fileId'])
        h = heads(company_id).select_related('branch', 'org_unit', 'employee').get(pk=h.pk)
        start_workflow(company_id=company_id, object_type=REQUEST, object_id=str(h.pk), employee_id=str(h.employee_id),
                       title='Head appointment', body=_summary(h))
        audit('create', 'head_assignment', actor_id=user.id, row_id=str(h.pk),
              after={'scope': scope, 'placeId': place_id, 'employeeId': str(h.employee_id), 'kind': h.kind,
                     'start': b['startDate'], 'end': b.get('endDate')})
    return {'id': str(h.pk), 'status': Status.REQUESTED}


def update_head(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /people/heads/:id while it waits for approval: the same fields as a new request."""
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(HeadIn, body))
    with transaction.atomic():
        h = _load(company_id, id_, lock=True)
        if h.status != Status.REQUESTED:
            raise ConflictError('only a request that waits for approval can be changed')
        scope, place_id, valid = _check(company_id, b, exclude_id=h.pk)
        heads(company_id).filter(pk=h.pk).update(
            branch_id=place_id if scope == 'branch' else None, org_unit_id=place_id if scope == 'unit' else None,
            employee_id=b['employeeId'], kind=b['kind'], reason=b.get('reason') or None, valid=valid,
            letter_no=b.get('letterNo') or None, note=b.get('note') or None, updated_at=Now())
        if b.get('fileId'):   # a new letter replaces the one attached (an unchanged letter is not sent again)
            from empora.files.store import attach_file
            attach_file(company_id=company_id, file_id=b['fileId'], user_id=user.id, purpose='head_letter',
                        attached_to=f'head_assignment:{h.pk}')
            heads(company_id).filter(pk=h.pk).update(file_id=b['fileId'])
        audit('update', 'head_assignment', actor_id=user.id, row_id=str(h.pk), after={'employeeId': b['employeeId'],
                                                                                     'kind': b['kind']})
    return {'ok': True}


def delete_head(user: AuthUser, id_: str) -> dict:
    """DELETE /people/heads/:id while it waits: the request is withdrawn (kept as cancelled in the history)."""
    from empora.workflow.services import cancel_workflow
    _hr(user)
    company_id = company_id_of(user)
    with transaction.atomic():
        h = _load(company_id, id_, lock=True)
        if h.status != Status.REQUESTED:
            raise ConflictError('only a request that waits for approval can be withdrawn')
        heads(company_id).filter(pk=h.pk).update(status=Status.CANCELLED, updated_at=Now())
        cancel_workflow(REQUEST, str(h.pk))
        audit('cancel', 'head_assignment', actor_id=user.id, row_id=str(h.pk))
    return {'ok': True}


def complete_head(user: AuthUser, id_: str, body: dict) -> dict:
    """POST /people/heads/:id/complete {endDate, note}: end an appointment; the `head_completion` chain decides it."""
    from empora.workflow.services import start_workflow
    _hr(user)
    company_id = company_id_of(user)
    b = validate(HeadCompleteIn, body)
    end = date.fromisoformat(b['endDate'])
    with transaction.atomic():
        h = _load(company_id, id_, lock=True)
        if h.status != Status.APPROVED:
            raise ConflictError('only an approved appointment can be completed')
        if h.completion_end:
            raise ConflictError('its completion already waits for approval')
        if end < h.valid.lower:
            raise BadRequestError('the end date is before the appointment started')
        if h.valid.upper and end >= h.valid.upper:
            raise BadRequestError('the appointment already ends by then')
        ref = str(uuid.uuid4())   # each completion request is its own approval
        heads(company_id).filter(pk=h.pk).update(completion_end=end, completion_note=b.get('note') or None,
                                                 completion_ref=ref, updated_at=Now())
        h = heads(company_id).select_related('branch', 'org_unit', 'employee').get(pk=h.pk)
        start_workflow(company_id=company_id, object_type=COMPLETION, object_id=ref, employee_id=str(h.employee_id),
                       title='Head appointment ends', body=f'{_summary(h)}: to end on {bs_label(end)}')
        audit('complete_request', 'head_assignment', actor_id=user.id, row_id=str(h.pk), after={'end': b['endDate']})
    return {'ok': True}


# ---------------------------------------------------------------- decisions

def _company_of(object_type: str, object_id: str) -> str | None:
    """A decision handler gets the object id only; the approval knows the company."""
    from empora.workflow.services import instance_for_object
    inst = instance_for_object(object_type, object_id)
    return inst and str(inst['company_id'])


def _decided_assignment(object_id: str, state: str, ctx) -> None:
    company_id = _company_of(REQUEST, object_id)
    h = company_id and heads(company_id).select_for_update().filter(pk=object_id).first()
    if not h or h.status != Status.REQUESTED:
        return
    if state != 'approved':
        heads(company_id).filter(pk=h.pk).update(status=Status.REJECTED, updated_at=Now())
        audit('reject', 'head_assignment', actor_id=ctx.actor_id, row_id=str(h.pk))
        return
    try:
        with transaction.atomic():
            heads(company_id).filter(pk=h.pk).update(status=Status.APPROVED, updated_at=Now())
    except IntegrityError as e:
        raise ConflictError('already assigned: another approved head of this kind covers those dates') from e
    audit('approve', 'head_assignment', actor_id=ctx.actor_id, row_id=str(h.pk))
    scope, place_id = ('branch', str(h.branch_id)) if h.branch_id else ('unit', str(h.org_unit_id))
    sync_place(company_id, scope, place_id, None, ctx.actor_id)
    uid = user_id_for_employee(str(h.employee_id))
    if uid:
        place = (Branch if h.branch_id else OrgUnit).objects.for_company(company_id).filter(pk=place_id).values_list(
            'name_en', flat=True).first()
        notify(company_id=company_id, user_id=uid, employee_id=str(h.employee_id), template='people.head_assignment',
               title=f"{KIND_LABEL[h.kind]} {ROLE_LABEL[scope].lower()} of {place}",
               body=f'You are appointed from {bs_label(h.valid.lower)}.', payload={'headAssignmentId': str(h.pk)})


def _decided_completion(object_id: str, state: str, ctx) -> None:
    company_id = _company_of(COMPLETION, object_id)
    h = company_id and heads(company_id).select_for_update().filter(completion_ref=object_id).first()
    if not h or h.status != Status.APPROVED or not h.completion_end:
        return
    if state != 'approved':
        heads(company_id).filter(pk=h.pk).update(completion_end=None, completion_note=None, updated_at=Now())
        audit('complete_reject', 'head_assignment', actor_id=ctx.actor_id, row_id=str(h.pk))
        return
    note = '\n'.join(x for x in (h.note, h.completion_note) if x) or None
    heads(company_id).filter(pk=h.pk).update(
        valid=DateRange(h.valid.lower, h.completion_end + timedelta(days=1), '[)'), status=Status.COMPLETED,
        completion_end=None, completion_note=None, note=note, updated_at=Now())
    audit('complete', 'head_assignment', actor_id=ctx.actor_id, row_id=str(h.pk), after={'end': str(h.completion_end)})
    scope, place_id = ('branch', str(h.branch_id)) if h.branch_id else ('unit', str(h.org_unit_id))
    sync_place(company_id, scope, place_id, None, ctx.actor_id)


def _card(inst: dict) -> dict:
    key = 'completion_ref' if inst['object_type'] == COMPLETION else 'pk'
    h = (HeadAssignment.objects.for_company(inst['company_id']).filter(**{key: inst['object_id']})
         .select_related('branch', 'org_unit', 'employee').first())
    if not h:
        return {}
    # The inbox shows `headline` and `detail` for request types it has no words of its own for.
    detail = []
    if inst['object_type'] == COMPLETION and h.completion_end:
        detail.append(f'To end on {bs_label(h.completion_end)}')
    if h.reason:
        detail.append(f'Reason: {h.reason}')
    if h.letter_no:
        detail.append(f'Letter {h.letter_no}')
    return {'headAssignmentId': str(h.pk), 'headline': _summary(h), 'detail': '. '.join(detail) or None}


def register() -> None:
    """Wire both decisions and their inbox context (called from PeopleConfig.ready)."""
    from empora.workflow.service import register_handler, register_summariser
    register_handler(REQUEST, _decided_assignment)
    register_handler(COMPLETION, _decided_completion)
    register_summariser(REQUEST, _card)
    register_summariser(COMPLETION, _card)

