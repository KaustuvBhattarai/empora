"""
Request lists with history, HR assign and posting (PP-17), as Rigo's shared request list for Advance, Allowance and
Expense requests: every request of the company, with its state, "Step x of y waiting" while it is in progress, who
decided last and when, filters (type, state, dates, employee, branch, department) and the CSV of exactly those rows.

* HR assign: POST /requests/<type> with employeeId raises the request for the employee through the type's own form;
  it follows the employee's approval chain, and the HR user who raised it never decides it (register_makers).
* Posting (Rigo's Post Selected Records to Pay, Unpost): an approved allowance request can be posted to a payroll month,
  and only that month's run pays it; unposting before that run locks makes it Approved again. Whether approved requests
  wait for posting is the payroll policy 'postRequests' (off: the next run pays them, as before).

Who: HR, and payroll staff (the money requests are theirs to post). Nothing here sends mail.

Public interface: request_list(user, query) -> dict | Table rows, assign(user, type, body), post(user, body),
unpost(user, instance_id)
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from importlib import import_module
from zoneinfo import ZoneInfo

from django.db.models import F
from rest_framework import serializers

from empora.core.auth import AuthUser, has_module, has_role
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, validate
from empora.db.models import ApprovalAction

from .flows import REQUEST_TYPES, step_label
from .service import State, instances, npt_today, summaries

NPT = ZoneInfo('Asia/Kathmandu')
LABELS = {t.type: t.label for t in REQUEST_TYPES}
STATES = ('pending', 'approved', 'rejected', 'cancelled', 'posted', 'all')
LIMIT = 1000

# The types HR may raise for an employee here, and the types that are posted to a payroll month: (module, function).
ASSIGN = {'allowance_request': ('empora.workforce.allowance_requests', 'create_request'),
          'expense_claim': ('empora.expenses.services', 'create_claim')}
POSTING = {'allowance_request': 'empora.workforce.allowance_requests'}

ListIn = type('RequestListIn', (serializers.Serializer,), {
    'type': serializers.ChoiceField(tuple(LABELS), required=False),
    'state': serializers.ChoiceField(STATES, default='all'),
    'from': IsoDateField(required=False),
    'to': IsoDateField(required=False),
    'employeeId': serializers.UUIDField(required=False),
    'branchId': serializers.UUIDField(required=False),
    'orgUnitId': serializers.UUIDField(required=False),
    'format': serializers.ChoiceField(('json', 'csv'), required=False),
})


class PostIn(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)
    bsYear = serializers.IntegerField(min_value=2070, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)


COLUMNS = [{'key': 'type', 'header': 'Type'}, {'key': 'empCode', 'header': 'Employee code'},
           {'key': 'employee', 'header': 'Employee'}, {'key': 'requestedOn', 'header': 'Requested on'},
           {'key': 'stateText', 'header': 'State'}, {'key': 'stepText', 'header': 'Step'},
           {'key': 'decidedBy', 'header': 'Last decision by'}, {'key': 'decidedAt', 'header': 'Decided at'},
           {'key': 'postedText', 'header': 'Posted to'}]


def _staff(user: AuthUser) -> None:
    if not (has_role(user, 'hr') or has_module(user, 'payroll')):
        raise ForbiddenError('requires role hr or payroll_admin')


def _start(d: str) -> datetime:
    return datetime.combine(datetime.fromisoformat(d).date(), time.min, NPT)


def _module(path: str):
    return import_module(path)


def request_list(user: AuthUser, query: dict) -> dict:
    """GET /requests: {rows, types, truncated}. The newest first; at most 1000 rows."""
    _staff(user)
    q = validate(ListIn, query)
    cid = user.company_id
    qs = instances().for_company(cid).filter(object_type__in=list(LABELS))
    if q.get('type'):
        qs = qs.filter(object_type=q['type'])
    state = q['state']
    if state == 'posted':
        qs = qs.filter(state=State.APPROVED, object_type__in=list(POSTING))
    elif state != 'all':
        qs = qs.filter(state=state)
    if q.get('from'):
        qs = qs.filter(created_at__gte=_start(q['from']))
    if q.get('to'):
        qs = qs.filter(created_at__lt=_start(q['to']) + timedelta(days=1))
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    if q.get('branchId') or q.get('orgUnitId'):
        from empora.reports.service import placed_in
        qs = qs.filter(placed_in(cid, {k: str(v) for k, v in q.items() if k in ('branchId', 'orgUnitId')}, on=npt_today()))
    rows = list(qs.order_by('-created_at', '-id')
                .values('id', 'company_id', 'object_type', 'object_id', 'employee_id', 'steps', 'current_step', 'state',
                        'created_at', 'completed_at', 'routing', 'amount', 'flow_id', emp_code=F('employee__emp_code'),
                        name_en=F('employee__name_en'))[:LIMIT + 1])
    truncated = len(rows) > LIMIT
    rows = rows[:LIMIT]
    for r in rows:
        for k in ('id', 'company_id', 'object_id', 'employee_id', 'flow_id'):
            r[k] = None if r[k] is None else str(r[k])
    ids = [r['id'] for r in rows]
    last = {str(a['instance_id']): a for a in ApprovalAction.objects.for_company(cid).filter(instance_id__in=ids)
            .order_by('instance_id', '-acted_at', '-id').distinct('instance_id')
            .values('instance_id', 'decision', 'acted_at', 'step', actor_name=F('actor__name'))}
    recs: dict[str, dict] = {}
    for t, path in POSTING.items():
        recs.update(_module(path).records(cid, [r['object_id'] for r in rows if r['object_type'] == t]))
    cards = summaries(rows) if rows else {}
    out = []
    for r in rows:
        rec = recs.get(r['object_id'])
        st = r['state']
        if rec and rec['status'] in ('posted', 'paid'):
            st = rec['status']
        if state == 'posted' and st not in ('posted', 'paid'):
            continue
        if state == 'approved' and st != 'approved':
            continue
        n = len(r['steps'] or [])
        step = (r['steps'] or [None] * (r['current_step'] + 1))[r['current_step']] if r['current_step'] < n else None
        a = last.get(r['id'])
        posted_to = rec.get('postedTo') if rec else None
        out.append({
            'instanceId': r['id'], 'objectType': r['object_type'], 'objectId': r['object_id'],
            'type': LABELS.get(r['object_type'], r['object_type']),
            'employeeId': r['employee_id'], 'empCode': r['emp_code'] or '', 'employee': r['name_en'] or '',
            'requestedOn': r['created_at'], 'state': st,
            'stateText': {'paid': 'Paid', 'posted': 'Posted'}.get(st, st.capitalize()),
            'step': r['current_step'] + 1 if r['state'] == State.PENDING else None, 'totalSteps': n,
            'stepText': f"Step {r['current_step'] + 1} of {n} waiting" if r['state'] == State.PENDING else '',
            'stepLabel': step_label(step) if step and r['state'] == State.PENDING else None,
            'decidedBy': a['actor_name'] if a else None, 'decidedAt': a['acted_at'] if a else None,
            'lastDecision': a['decision'] if a else None,
            'postedTo': posted_to, 'postedText': bs_month_name(*posted_to) if posted_to else '',
            'paidAmount': rec.get('paidAmount') if rec else None, 'amount': None if r['amount'] is None else str(r['amount']),
            'postable': r['object_type'] in POSTING and st in ('approved', 'posted'),
            'summary': cards.get(r['id'], {}),
        })
    return {'rows': out, 'columns': COLUMNS, 'truncated': truncated,
            'types': [{'value': t, 'label': lb} for t, lb in LABELS.items()], 'assign': list(ASSIGN),
            'posting': list(POSTING)}


def assign(user: AuthUser, object_type: str, body: dict) -> dict:
    """POST /requests/<type>: HR (or the employee's manager) raises the type's request for an employee."""
    if object_type not in ASSIGN:
        raise NotFoundError(f'{object_type} cannot be raised here')
    if not (body or {}).get('employeeId'):
        raise BadRequestError('employeeId required', {'fields': {'employeeId': 'Required'}})
    path, fn = ASSIGN[object_type]
    return getattr(_module(path), fn)(user, body)


def _object(user: AuthUser, instance_id) -> dict:
    r = (instances().for_company(user.company_id).filter(pk=parse_uuid(str(instance_id)))
         .values('object_type', 'object_id').first())
    if not r:
        raise NotFoundError('request not found')
    if r['object_type'] not in POSTING:
        raise ConflictError(f"{LABELS.get(r['object_type'], r['object_type'])} requests are not posted to a month")
    return r


def post(user: AuthUser, body: dict) -> dict:
    """POST /requests/post {ids (request list instance ids), bsYear, bsMonth}."""
    _staff(user)
    b = validate(PostIn, body)
    by_type: dict[str, list[str]] = {}
    for i in b['ids']:
        r = _object(user, i)
        by_type.setdefault(r['object_type'], []).append(str(r['object_id']))
    n = sum(_module(POSTING[t]).post(user, ids, b['bsYear'], b['bsMonth']) for t, ids in by_type.items())
    return {'posted': n}


def unpost(user: AuthUser, instance_id: str) -> dict:
    _staff(user)
    r = _object(user, instance_id)
    _module(POSTING[r['object_type']]).unpost(user, str(r['object_id']))
    return {'ok': True}
