"""
Approver absences (EV-15), as RigoHR's Approver Absence: Absent Approvers, Replacement Approvers, Replacement History
and End Substitution.

Absent approvers: everyone who approves something, by position (line manager, department head, branch head) or by
name (a person in a chain or flow step, a member of a user group, a holder of a role a step names), with full-day leave
that overlaps the next N days (30 unless asked): "confirmed" once the leave is approved, "potential" while it waits.
Each comes with what they approve and the delegation that covers the leave, if any. Half-day and hourly leave are left
out, as the approval routing (flows.presence_of) only skips an approver who is away for the whole day.

Replacements are approver delegations (ApproverDelegate): HR sets one for anyone through POST /workflow/delegates with
a userId, and ends one with DELETE /workflow/delegates/<id> (End substitution). Approvals are worked out when someone
looks, so a delegation reaches requests already waiting as well as new ones, and an ended one stops at once.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, F, Q
from rest_framework import serializers

from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError
from empora.core.validation import plain, validate
from empora.db.models import (AppUser, ApprovalFlow, ApproverDelegate, Branch, Employee, EmployeeAssignment, LeaveRequest, OrgUnit,
                              UserGroupMember, WorkflowDefinition)
from empora.notifications.service import user_ids_with_role

from .flows import ROLE_LABEL, _employee_here, kind_of, members_of


class AbsencesQueryIn(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=180, default=30)


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _positions(cid: str, today) -> dict[str, list[str]]:
    """{employee id: what they approve by position}."""
    out: dict[str, list[str]] = defaultdict(list)
    for r in (EmployeeAssignment.objects.for_company(cid)
              .filter(valid__contains=today, employee__status=Employee.Status.ACTIVE, manager__isnull=False)
              .values('manager_id').annotate(n=Count('employee_id')).order_by()):
        out[str(r['manager_id'])].append(f"Line manager of {r['n']} {'person' if r['n'] == 1 else 'people'}")
    for r in OrgUnit.objects.for_company(cid).filter(head_employee__isnull=False).values('head_employee_id', 'name_en'):
        out[str(r['head_employee_id'])].append(f"Head of {r['name_en']}")
    for r in Branch.objects.for_company(cid).filter(head_employee__isnull=False).values('head_employee_id', 'name_en'):
        out[str(r['head_employee_id'])].append(f"Head of the {r['name_en']} branch")
    return out


def _named(cid: str) -> dict[str, list[str]]:
    """{user id: the chains, flows, groups and roles that name them}."""
    out: dict[str, list[str]] = defaultdict(list)
    roles: set[str] = set()

    def steps(name: str, ss):
        # A step of several approvers (AD-5) names each of its members.
        for s in (m for x in ss or [] for m in members_of(x)):
            k = kind_of(s)
            if k == 'user' and s.get('userId'):
                if name not in out[str(s['userId'])]:
                    out[str(s['userId'])].append(name)
            elif k == 'role' and s.get('role'):
                roles.add(s['role'])

    from .flows import REQUEST_TYPES
    label = {t.type: t.label for t in REQUEST_TYPES}
    for d in WorkflowDefinition.objects.for_company(cid).values('object_type', 'steps'):
        steps(f"{label.get(d['object_type'], d['object_type'])} approvals", d['steps'])
    for f in ApprovalFlow.objects.for_company(cid).filter(active=True).values('name', 'steps'):
        steps(f['name'], f['steps'])
    for m in UserGroupMember.objects.for_company(cid).values('user_id', 'group__name'):
        out[str(m['user_id'])].append(f"Group {m['group__name']}")
    for role in sorted(roles):
        for uid in user_ids_with_role(cid, role):
            out[str(uid)].append(f"{ROLE_LABEL.get(role, role)} role")
    return out


def absences(user: AuthUser, query: dict | None = None) -> dict:
    """GET /workflow/absences?days=30 -> {'from', 'to', 'days', 'absences': [{userId, name, employeeId, empCode, approves,
    leaveId, leaveType, from, to, days, state ('confirmed' | 'potential'), delegate}]}."""
    cid = _hr(user)
    q = plain(validate(AbsencesQueryIn, {k: v for k, v in (query or {}).items() if v not in ('', None)}))
    today = npt_today()
    until = today + timedelta(days=q['days'] - 1)
    positions, named = _positions(cid, today), _named(cid)
    people = list(AppUser.objects.for_company(cid).annotate(emp=_employee_here(cid))
                  .filter(Q(pk__in=list(named)) | Q(emp__in=list(positions)), status=AppUser.Status.ACTIVE, emp__isnull=False)
                  .values('id', 'name', 'emp'))
    codes = dict(Employee.objects.for_company(cid).filter(pk__in=[p['emp'] for p in people]).values_list('id', 'emp_code'))
    by_emp = {str(p['emp']): {**p, 'emp_code': codes.get(p['emp'])} for p in people}
    if not by_emp:
        return {'from': today, 'to': until, 'days': q['days'], 'absences': []}
    leave = list(LeaveRequest.objects.for_company(cid)
                 .filter(employee_id__in=list(by_emp), status__in=(LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED),
                         from_date__lte=until, to_date__gte=today, from_time__isnull=True, half_day__isnull=True)
                 .order_by('from_date', 'employee_id')
                 .values('id', 'employee_id', 'from_date', 'to_date', 'days_requested', 'status', leave_type_name=F('leave_type__name_en')))
    users = [str(by_emp[str(r['employee_id'])]['id']) for r in leave]
    delegations = list(ApproverDelegate.objects.for_company(cid)
                       .filter(user_id__in=users, cancelled_at__isnull=True, to_date__gte=today)
                       .order_by('-created_at').values('id', 'user_id', 'from_date', 'to_date', 'delegate_id',
                                                       delegate_name=F('delegate__name')))
    out = []
    for r in leave:
        p = by_emp[str(r['employee_id'])]
        uid = str(p['id'])
        cover = next((d for d in delegations if str(d['user_id']) == uid and d['from_date'] <= r['to_date']
                      and d['to_date'] >= r['from_date']), None)
        days = float(r['days_requested'])
        out.append({
            'userId': uid, 'name': p['name'], 'employeeId': str(r['employee_id']), 'empCode': p['emp_code'],
            'approves': [*positions.get(str(r['employee_id']), []), *named.get(uid, [])],
            'leaveId': str(r['id']), 'leaveType': r['leave_type_name'], 'from': r['from_date'], 'to': r['to_date'],
            'days': int(days) if days.is_integer() else days,
            'state': 'confirmed' if r['status'] == LeaveRequest.Status.APPROVED else 'potential',
            'delegate': {'delegationId': str(cover['id']), 'id': str(cover['delegate_id']), 'name': cover['delegate_name'],
                         'from': cover['from_date'], 'to': cover['to_date'],
                         'covers': cover['from_date'] <= r['from_date'] and cover['to_date'] >= r['to_date']} if cover else None,
        })
    return {'from': today, 'to': until, 'days': q['days'], 'absences': out}


def history(user: AuthUser) -> dict:
    """GET /workflow/delegates/history: every delegation of the company, ended or not, newest first, with who set it
    and its state ('upcoming', 'active', 'ended', or 'cancelled' for one ended early)."""
    cid = _hr(user)
    today = npt_today()
    rows = (ApproverDelegate.objects.for_company(cid).order_by('-created_at', '-id')
            .values('id', 'user_id', 'delegate_id', 'from_date', 'to_date', 'note', 'created_at', 'cancelled_at',
                    user_name=F('user__name'), delegate_name=F('delegate__name'), set_by=F('created_by__name'))[:500])

    def state(r):
        if r['cancelled_at']:
            return 'cancelled'
        return 'ended' if r['to_date'] < today else 'upcoming' if r['from_date'] > today else 'active'
    return {'delegations': [{'id': str(r['id']), 'userId': str(r['user_id']), 'userName': r['user_name'],
                             'delegateId': str(r['delegate_id']), 'delegateName': r['delegate_name'], 'from': r['from_date'],
                             'to': r['to_date'], 'note': r['note'], 'setBy': r['set_by'], 'setAt': r['created_at'],
                             'endedAt': r['cancelled_at'], 'state': state(r)} for r in rows]}
