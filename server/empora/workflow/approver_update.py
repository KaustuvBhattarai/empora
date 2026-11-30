"""
Approver update (EV-14), as RigoHR's Approver Update: Approvers to Review, Replace Approver and Update History.

Approvers to review: people named as approvers (a step of a default chain or a flow that names them, a group they are
in, an active delegation to them, or a waiting request whose step names them) who
- left (their employee record is exited, or their account is switched off),
- have an exit in progress (pending or accepted), or
- changed designation (a promotion, transfer or designation change took effect) since their last review, or in the
  last 90 days when they were never reviewed.
Reviewing is replacing them, or keeping them with a note; either is the latest review.

Replace approver swaps one person for another, in one transaction, everywhere they are named:
- every step of the default chains and the flows (switched-off flows too) that names them;
- the user groups they are in (the replacement joins each group, they leave it);
- active delegations to them (a delegation from the replacement to them is left alone);
- waiting requests: each later step that names them, and the step waiting now when they are its only named approver
  (line manager, a head, or a person), which becomes the replacement's step under the same name. The new approver is
  told.
Each replacement writes a history row with what changed, and the audit log.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import F, Max
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.bsdate import bs_label
from empora.core.clock import NPT, npt_today
from empora.core.errors import BadRequestError, ForbiddenError
from empora.core.validation import plain, validate
from empora.db.models import (AppUser, ApprovalFlow, ApproverChange, ApproverDelegate, CareerEvent, Employee, EmployeeExit,
                              UserGroupMember, WorkflowDefinition, WorkflowInstance)

from .flows import REQUEST_TYPES, is_several, kind_of, named_approvers, step_label, step_user_ids
from .service import INSTANCE_FIELDS, _append_routing, _inst, _iso_ms, _notify_step_approvers

TYPE_LABEL = {t.type: t.label for t in REQUEST_TYPES}
ROLE_CHANGES = (CareerEvent.Kind.PROMOTION, CareerEvent.Kind.TRANSFER, CareerEvent.Kind.DESIGNATION_CHANGE)
FIRST_REVIEW_DAYS = 90
POSITION_KINDS = ('manager', 'manager2', 'department_head', 'branch_head', 'user')


class ReplaceIn(serializers.Serializer):
    fromUserId = serializers.UUIDField()
    toUserId = serializers.UUIDField()
    note = serializers.CharField(min_length=3, max_length=500)


class KeepIn(serializers.Serializer):
    userId = serializers.UUIDField()
    note = serializers.CharField(min_length=3, max_length=500)


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _names(user_step: dict, uid: str) -> bool:
    return kind_of(user_step) == 'user' and str(user_step.get('userId')) == uid


def _swap_step(s: dict, old: str, new: str) -> dict | None:
    """The step naming `new` where it named `old` (itself, or as a member of a step of several), or None."""
    if _names(s, old):
        return {**s, 'userId': new}
    if is_several(s) and any(_names(m, old) for m in s.get('members') or []):
        members = [{**m, 'userId': new} if _names(m, old) else m for m in s['members']]
        # Someone already in the step is not named twice.
        return {**s, 'members': list({(m.get('kind'), m.get('role'), m.get('userId'), m.get('groupId')): m
                                      for m in members}.values())}
    return None


def _swap(steps: list[dict], old: str, new: str) -> tuple[list[dict], int]:
    """The steps with every step naming `old` naming `new` instead, and how many changed."""
    out, n = [], 0
    for s in steps or []:
        swapped = _swap_step(s, old, new)
        if swapped is not None:
            out.append(swapped)
            n += 1
        else:
            out.append(s)
    return out, n


def _uses(cid: str) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """Where each person is named: {userId: {flows, groups, delegations, requests}} and the names of the chains and
    groups."""
    uses: dict[str, dict] = {}
    where: dict[str, list[str]] = {}

    def add(uid, key, label=None):
        u = uses.setdefault(str(uid), {'flows': 0, 'groups': 0, 'delegations': 0, 'requests': 0})
        u[key] += 1
        if label and label not in where.setdefault(str(uid), []):
            where[str(uid)].append(label)

    for d in WorkflowDefinition.objects.for_company(cid).values('object_type', 'steps'):
        for s in d['steps'] or []:
            for uid in step_user_ids(s):
                add(uid, 'flows', f"{TYPE_LABEL.get(d['object_type'], d['object_type'])} (default chain)")
    for f in ApprovalFlow.objects.for_company(cid).values('name', 'steps'):
        for s in f['steps'] or []:
            for uid in step_user_ids(s):
                add(uid, 'flows', f['name'])
    for m in UserGroupMember.objects.for_company(cid).values('user_id', 'group__name'):
        add(m['user_id'], 'groups', f"group {m['group__name']}")
    for uid in (ApproverDelegate.objects.for_company(cid).filter(cancelled_at__isnull=True, to_date__gte=npt_today())
                .values_list('delegate_id', flat=True)):
        add(uid, 'delegations')
    for i in WorkflowInstance.objects.for_company(cid).filter(state=WorkflowInstance.State.PENDING).values('steps', 'current_step'):
        for uid in {u for s in (i['steps'] or [])[i['current_step']:] for u in step_user_ids(s)}:
            add(uid, 'requests')
    return uses, where


def review(user: AuthUser) -> dict:
    """GET /workflow/approver-review -> {'approvers': [{userId, name, email, employeeId, empCode, designation, reasons:
    [{kind, detail}], uses, where}]}."""
    cid = _hr(user)
    today = npt_today()
    uses, where = _uses(cid)
    if not uses:
        return {'approvers': []}
    people = list(AppUser.objects.for_company(cid).filter(pk__in=list(uses))
                  .values('id', 'name', 'email', 'status', 'employee_id', emp_code=F('employee__emp_code'),
                          designation=F('employee__designation'), emp_status=F('employee__status'),
                          exit_date=F('employee__exit_date')))
    emp_ids = [p['employee_id'] for p in people if p['employee_id']]
    exits = {str(x['employee_id']): x for x in EmployeeExit.objects.for_company(cid)
             .filter(employee_id__in=emp_ids, status__in=(EmployeeExit.Status.PENDING, EmployeeExit.Status.ACCEPTED))
             .order_by('employee_id', '-created_at').values('employee_id', 'status', 'proposed_lwd', 'accepted_lwd')}
    reviewed = dict(ApproverChange.objects.for_company(cid).filter(old_user_id__in=list(uses))
                    .values('old_user_id').annotate(at=Max('created_at')).values_list('old_user_id', 'at'))
    reviewed = {str(k): v for k, v in reviewed.items()}
    events = list(CareerEvent.objects.for_company(cid)
                  .filter(employee_id__in=emp_ids, kind__in=ROLE_CHANGES, status=CareerEvent.Status.APPLIED,
                          effective_date__lte=today, effective_date__gt=today - timedelta(days=366 * 5))
                  .order_by('effective_date').values('employee_id', 'kind', 'effective_date', 'applied_at'))
    out = []
    for p in people:
        uid, eid = str(p['id']), str(p['employee_id']) if p['employee_id'] else None
        reasons = []
        if p['status'] != AppUser.Status.ACTIVE:
            reasons.append({'kind': 'inactive'})
        if eid and (p['emp_status'] == Employee.Status.EXITED or (p['exit_date'] and p['exit_date'] <= today)):
            reasons.append({'kind': 'left', 'detail': bs_label(p['exit_date']) if p['exit_date'] else None})
        elif eid and eid in exits:
            x = exits[eid]
            lwd = x['accepted_lwd'] or x['proposed_lwd']
            reasons.append({'kind': 'exit', 'detail': f"{x['status']}, last working day {bs_label(lwd)}"})
        if eid:
            since = reviewed.get(uid)
            floor = since.astimezone(NPT).date() if since else today - timedelta(days=FIRST_REVIEW_DAYS)
            changed = [e for e in events if str(e['employee_id']) == eid and e['effective_date'] > floor]
            if changed:
                last = changed[-1]
                reasons.append({'kind': 'designation',
                                'detail': f"{CareerEvent.Kind(last['kind']).label.lower()} on {bs_label(last['effective_date'])}"})
        if reasons:
            out.append({'userId': uid, 'name': p['name'], 'email': p['email'], 'employeeId': eid, 'empCode': p['emp_code'],
                        'designation': p['designation'], 'reasons': reasons, 'uses': uses[uid], 'where': where.get(uid, [])})
    out.sort(key=lambda r: (r['name'] or '').lower())
    return {'approvers': out}


def _company_user(cid: str, uid, *, active: bool) -> dict:
    qs = AppUser.objects.for_company(cid).filter(pk=uid)
    if active:
        qs = qs.filter(status=AppUser.Status.ACTIVE)
    row = qs.values('id', 'name', 'employee_id').first()
    if not row:
        raise BadRequestError('choose someone who can sign in to this company' if active else 'that person is not in this company')
    return {'id': str(row['id']), 'name': row['name'], 'employee_id': str(row['employee_id']) if row['employee_id'] else None}


def _swap_requests(user: AuthUser, cid: str, old: dict, new: dict, note: str) -> int:
    """Waiting requests: later steps naming `old`, and the step waiting now when `old` is its only named approver."""
    today = npt_today()
    n = 0
    rows = (WorkflowInstance.objects.for_company(cid).select_for_update().filter(state=WorkflowInstance.State.PENDING)
            .order_by('created_at', 'id').values(*INSTANCE_FIELDS))
    for raw in rows:
        inst = _inst(raw)
        cur = inst['current_step']
        steps = list(inst['steps'])
        changed_now = False
        changed = False
        for i in range(cur, len(steps)):
            s = steps[i]
            swapped = _swap_step(s, old['id'], new['id'])
            if swapped is not None:
                steps[i] = swapped
                changed = True
                changed_now = changed_now or i == cur
            elif i == cur and kind_of(s) in POSITION_KINDS and inst.get('employee_id') and \
                    named_approvers(cid, inst['employee_id'], s, today) == [old['id']]:
                steps[i] = {'kind': 'user', 'userId': new['id'], 'label': step_label(s), 'reassignedFrom': s,
                            **({'minAmount': s['minAmount']} if s.get('minAmount') is not None else {})}
                changed = changed_now = True
        if not changed:
            continue
        if inst.get('employee_id') and new.get('employee_id') == inst['employee_id']:
            continue        # never the replacement's own request: it keeps going to whoever else can decide it
        WorkflowInstance.objects.for_company(cid).filter(pk=inst['id']).update(steps=steps)
        _append_routing(inst['id'], [{'step': cur, 'at': _iso_ms(datetime.now(NPT)),
                                      'notes': [f"Approver {old['name']} replaced by {new['name']} ({user.name}): {note}"]}])
        if changed_now:
            label = TYPE_LABEL.get(inst['object_type'], 'A request')
            _notify_step_approvers({**inst, 'steps': steps}, 'Approval needed', f'{label} was passed to you for approval: {note}')
        n += 1
    return n


def replace_approver(user: AuthUser, body: dict) -> dict:
    """POST /workflow/replace-approver {fromUserId, toUserId, note} -> {'id', 'changes': {flows, groups, delegations,
    requests}}."""
    cid = _hr(user)
    b = plain(validate(ReplaceIn, body or {}))
    note = b['note'].strip()
    if str(b['fromUserId']) == str(b['toUserId']):
        raise BadRequestError('choose someone else as the replacement')
    old = _company_user(cid, b['fromUserId'], active=False)
    new = _company_user(cid, b['toUserId'], active=True)
    changes = {'flows': 0, 'groups': 0, 'delegations': 0, 'requests': 0}
    with transaction.atomic():
        for d in WorkflowDefinition.objects.for_company(cid).select_for_update().order_by('id'):
            steps, n = _swap(d.steps, old['id'], new['id'])
            if n:
                WorkflowDefinition.objects.for_company(cid).filter(pk=d.pk).update(steps=steps)
                changes['flows'] += n
        for f in ApprovalFlow.objects.for_company(cid).select_for_update().order_by('id'):
            steps, n = _swap(f.steps, old['id'], new['id'])
            if n:
                ApprovalFlow.objects.for_company(cid).filter(pk=f.pk).update(steps=steps)
                changes['flows'] += n
        groups = list(UserGroupMember.objects.for_company(cid).filter(user_id=old['id']).values_list('group_id', flat=True))
        if groups:
            UserGroupMember.objects.for_company(cid).filter(user_id=old['id'], group_id__in=groups).delete()
            UserGroupMember.objects.bulk_create([UserGroupMember(group_id=g, user_id=new['id']) for g in groups],
                                                ignore_conflicts=True)
            changes['groups'] = len(groups)
        changes['delegations'] = (ApproverDelegate.objects.for_company(cid)
                                  .filter(delegate_id=old['id'], cancelled_at__isnull=True, to_date__gte=npt_today())
                                  .exclude(user_id=new['id']).update(delegate_id=new['id']))
        changes['requests'] = _swap_requests(user, cid, old, new, note)
        row = ApproverChange.objects.create(company_id=cid, kind=ApproverChange.Kind.REPLACED, old_user_id=old['id'],
                                            new_user_id=new['id'], note=note, changes=changes, actor_id=user.id)
        audit('replace_approver', 'approver_change', actor_id=user.id, row_id=str(row.pk),
              after={'from': old['id'], 'to': new['id'], 'note': note, 'changes': changes})
    return {'id': str(row.pk), 'changes': changes}


def keep_approver(user: AuthUser, body: dict) -> dict:
    """POST /workflow/approver-review/keep {userId, note}: reviewed, they stay; recorded in the history."""
    cid = _hr(user)
    b = plain(validate(KeepIn, body or {}))
    who = _company_user(cid, b['userId'], active=False)
    note = b['note'].strip()
    with transaction.atomic():
        row = ApproverChange.objects.create(company_id=cid, kind=ApproverChange.Kind.KEPT, old_user_id=who['id'], note=note,
                                            actor_id=user.id)
        audit('keep_approver', 'approver_change', actor_id=user.id, row_id=str(row.pk), after={'user': who['id'], 'note': note})
    return {'id': str(row.pk)}


def history(user: AuthUser) -> dict:
    """GET /workflow/approver-changes -> {'changes': [{id, kind, from, to, note, changes, by, at}]}, newest first."""
    cid = _hr(user)
    rows = (ApproverChange.objects.for_company(cid).order_by('-created_at', '-id')
            .values('id', 'kind', 'note', 'changes', 'created_at', 'old_user_id', 'new_user_id',
                    old_name=F('old_user__name'), new_name=F('new_user__name'), by=F('actor__name'))[:500])
    return {'changes': [{'id': str(r['id']), 'kind': r['kind'], 'from': {'id': str(r['old_user_id']), 'name': r['old_name']},
                         'to': {'id': str(r['new_user_id']), 'name': r['new_name']} if r['new_user_id'] else None,
                         'note': r['note'], 'changes': r['changes'], 'by': r['by'], 'at': r['created_at']} for r in rows]}
