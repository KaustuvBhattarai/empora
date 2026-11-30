"""
System access register (docs/rigo-parity/02-core-hr-events.md EV-28), as Rigo's Systems and Access: systems, their
roles and access groups; the access check per employee; access change requests to system owners; the approvals
tracker; and the change log.

- HR keeps the systems (each with an owner, the user who approves access), their roles and the access groups (roles
  given together).
- Giving or removing access is a request (HR, the person's manager or the person), one per system and role, decided by
  the system's owner in the Approvals inbox (HR when the system has no owner, or the owner is away with no delegate).
  A group asks for each of its roles. One change waits per person, system and role at a time.
- What someone holds is their approved changes: the latest per system and role, when it gave access.
- The change log is every request, with who asked, who decided and when; each step is audited too.
- An exit's "remove system access" task lists what the person holds, and HR can ask every owner to remove it at once.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Count, F
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import AccessGroup, AccessSystem, AccessSystemRole, AppUser, Employee, EmployeeAccess

from .serializers import (AccessQuery, AccessRequestIn, AccessRevokeAllIn, AccessRoleIn, AccessSystemIn,
                          SystemAccessGroupIn)

OBJECT_TYPE = 'access_change'
Action = EmployeeAccess.Action
Status = EmployeeAccess.Status
ACTION_LABEL = {Action.GRANT: 'Give access to', Action.REVOKE: 'Remove access to'}


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _unique(e: IntegrityError, name: str) -> bool:
    return name in str(e)


# ---------------------------------------------------------------- systems, roles and access groups (HR)

def systems(user: AuthUser) -> dict:
    """The systems with their owner, roles, how many people hold each and how many changes wait; the access groups."""
    cid = _hr(user)
    held = holdings(cid)
    holders: dict[str, set] = {}
    by_role: dict[str, int] = {}
    for h in held:
        holders.setdefault(h['system_id'], set()).add(h['employee_id'])
        if h['role_id']:
            by_role[h['role_id']] = by_role.get(h['role_id'], 0) + 1
    waiting = {str(k): n for k, n in EmployeeAccess.objects.for_company(cid).filter(status=Status.PENDING).values('system_id')
               .annotate(n=Count('id')).values_list('system_id', 'n')}
    roles: dict[str, list] = {}
    for r in (AccessSystemRole.objects.for_company(cid).order_by('name')
              .values('id', 'system_id', 'name', 'description')):
        r = plain(r)
        roles.setdefault(r['system_id'], []).append({**r, 'holders': by_role.get(r['id'], 0)})
    out = []
    for s in (AccessSystem.objects.for_company(cid).order_by(F('active').desc(), 'name')
              .values('id', 'name', 'description', 'owner_user_id', 'active', owner_name=F('owner_user__name'))):
        s = plain(s)
        out.append({**s, 'roles': roles.get(s['id'], []), 'holders': len(holders.get(s['id'], ())),
                    'waiting': waiting.get(s['id'], 0)})
    role_names = {r['id']: (r['name'], s['name']) for s in out for r in s['roles']}
    groups = [{**plain(g), 'roles': [{'id': str(x), 'name': role_names.get(str(x), ('', ''))[0],
                                      'system_name': role_names.get(str(x), ('', ''))[1]} for x in g['role_ids']]}
              for g in AccessGroup.objects.for_company(cid).order_by('name').values('id', 'name', 'description', 'role_ids')]
    for g in groups:
        g.pop('role_ids', None)
    return {'systems': out, 'groups': groups}


def _owner(cid: str, owner_id) -> str | None:
    if not owner_id:
        return None
    if not AppUser.objects.for_company(cid).filter(pk=owner_id, status=AppUser.Status.ACTIVE).exists():
        raise BadRequestError('the owner must be an active user of this company')
    return str(owner_id)


def save_system(user: AuthUser, system_id: str | None, body: dict) -> str:
    cid = _hr(user)
    b = plain(validate(AccessSystemIn, body, partial=system_id is not None))
    fields = {}
    if 'name' in b:
        fields['name'] = b['name'].strip()
    if 'description' in b:
        fields['description'] = (b['description'] or '').strip() or None
    if 'ownerUserId' in b:
        fields['owner_user_id'] = _owner(cid, b['ownerUserId'])
    if b.get('active') is not None:
        fields['active'] = b['active']
    try:
        with transaction.atomic():
            if system_id is None:
                sid = str(AccessSystem.objects.create(company_id=cid, **fields).pk)
                audit('create', 'access_system', actor_id=user.id, row_id=sid, after=b)
                return sid
            sid = str(parse_uuid(system_id))
            if not AccessSystem.objects.for_company(cid).filter(pk=sid).update(**fields, updated_at=Now()):
                raise NotFoundError('system not found')
            audit('update', 'access_system', actor_id=user.id, row_id=sid, after=b)
            return sid
    except IntegrityError as e:
        if _unique(e, 'access_system_name_idx'):
            raise ConflictError('a system with this name already exists') from e
        raise


def delete_system(user: AuthUser, system_id: str) -> None:
    """Only a system nobody was ever given; one in use is switched off instead, so the log keeps its name."""
    cid = _hr(user)
    sid = parse_uuid(system_id)
    with transaction.atomic():
        if not AccessSystem.objects.for_company(cid).filter(pk=sid).exists():
            raise NotFoundError('system not found')
        if EmployeeAccess.objects.for_company(cid).filter(system_id=sid).exists():
            raise ConflictError('people have had access to this system; switch it off instead')
        role_ids = [str(r) for r in AccessSystemRole.objects.for_company(cid).filter(system_id=sid).values_list('id', flat=True)]
        if role_ids and AccessGroup.objects.for_company(cid).filter(role_ids__overlap=role_ids).exists():
            raise ConflictError('an access group uses a role of this system; change the group first')
        AccessSystemRole.objects.for_company(cid).filter(system_id=sid).delete()
        AccessSystem.objects.for_company(cid).filter(pk=sid).delete()
        audit('delete', 'access_system', actor_id=user.id, row_id=str(sid))


def save_role(user: AuthUser, system_id: str | None, role_id: str | None, body: dict) -> str:
    cid = _hr(user)
    b = plain(validate(AccessRoleIn, body, partial=role_id is not None))
    fields = {}
    if 'name' in b:
        fields['name'] = b['name'].strip()
    if 'description' in b:
        fields['description'] = (b['description'] or '').strip() or None
    try:
        with transaction.atomic():
            if role_id is None:
                sid = parse_uuid(system_id)
                if not AccessSystem.objects.for_company(cid).filter(pk=sid).exists():
                    raise NotFoundError('system not found')
                rid = str(AccessSystemRole.objects.create(company_id=cid, system_id=sid, **fields).pk)
                audit('create', 'access_system_role', actor_id=user.id, row_id=rid, after={**b, 'systemId': str(sid)})
                return rid
            rid = str(parse_uuid(role_id))
            if not AccessSystemRole.objects.for_company(cid).filter(pk=rid).update(**fields):
                raise NotFoundError('role not found')
            audit('update', 'access_system_role', actor_id=user.id, row_id=rid, after=b)
            return rid
    except IntegrityError as e:
        if _unique(e, 'access_system_role_name_idx'):
            raise ConflictError('this system already has a role with this name') from e
        raise


def delete_role(user: AuthUser, role_id: str) -> None:
    cid = _hr(user)
    rid = parse_uuid(role_id)
    with transaction.atomic():
        if not AccessSystemRole.objects.for_company(cid).filter(pk=rid).exists():
            raise NotFoundError('role not found')
        if EmployeeAccess.objects.for_company(cid).filter(role_id=rid).exists():
            raise ConflictError('people have had this role; it stays in their history')
        if AccessGroup.objects.for_company(cid).filter(role_ids__contains=[rid]).exists():
            raise ConflictError('an access group uses this role; change the group first')
        AccessSystemRole.objects.for_company(cid).filter(pk=rid).delete()
        audit('delete', 'access_system_role', actor_id=user.id, row_id=str(rid))


def save_group(user: AuthUser, group_id: str | None, body: dict) -> str:
    cid = _hr(user)
    b = plain(validate(SystemAccessGroupIn, body, partial=group_id is not None))
    fields = {}
    if 'name' in b:
        fields['name'] = b['name'].strip()
    if 'description' in b:
        fields['description'] = (b['description'] or '').strip() or None
    if 'roleIds' in b:
        ids = list(dict.fromkeys(b['roleIds']))
        if AccessSystemRole.objects.for_company(cid).filter(pk__in=ids).count() != len(ids):
            raise BadRequestError('unknown role')
        fields['role_ids'] = ids
    try:
        with transaction.atomic():
            if group_id is None:
                gid = str(AccessGroup.objects.create(company_id=cid, **fields).pk)
                audit('create', 'access_group', actor_id=user.id, row_id=gid, after=b)
                return gid
            gid = str(parse_uuid(group_id))
            if not AccessGroup.objects.for_company(cid).filter(pk=gid).update(**fields):
                raise NotFoundError('access group not found')
            audit('update', 'access_group', actor_id=user.id, row_id=gid, after=b)
            return gid
    except IntegrityError as e:
        if _unique(e, 'access_group_name_idx'):
            raise ConflictError('an access group with this name already exists') from e
        raise


def delete_group(user: AuthUser, group_id: str) -> None:
    """The requests made through it keep their system and role."""
    cid = _hr(user)
    gid = parse_uuid(group_id)
    with transaction.atomic():
        if not AccessGroup.objects.for_company(cid).filter(pk=gid).delete()[0]:
            raise NotFoundError('access group not found')
        audit('delete', 'access_group', actor_id=user.id, row_id=str(gid))


# ---------------------------------------------------------------- what people hold

HOLD_FIELDS = ('id', 'employee_id', 'system_id', 'role_id', 'action', 'decided_at', 'decided_by_id')


def holdings(company_id: str, employee_ids: list[str] | None = None, system_id=None) -> list[dict]:
    """Access people hold now: the latest approved change per person, system and role, when it gave access."""
    qs = EmployeeAccess.objects.for_company(company_id).filter(status=Status.APPROVED)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=employee_ids)
    if system_id:
        qs = qs.filter(system_id=system_id)
    latest = (qs.order_by('employee_id', 'system_id', 'role_id', '-decided_at', '-id')
              .distinct('employee_id', 'system_id', 'role_id')
              .values(*HOLD_FIELDS, system_name=F('system__name'), role_name=F('role__name'),
                      employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                      employee_status=F('employee__status'), decided_by_name=F('decided_by__name')))
    out = [plain(r) for r in latest if r['action'] == Action.GRANT]
    out.sort(key=lambda r: (r['employee_name'] or '', r['system_name'] or '', r['role_name'] or ''))
    return out


def held_systems(company_id: str, employee_id: str) -> list[dict]:
    """What an exit's "remove system access" task lists: each system and role the person holds, and whether its
    removal is already asked for."""
    pending = {(str(s), str(r) if r else None) for s, r in EmployeeAccess.objects.for_company(company_id)
               .filter(employee_id=employee_id, status=Status.PENDING, action=Action.REVOKE).values_list('system_id', 'role_id')}
    return [{'system_id': h['system_id'], 'system_name': h['system_name'], 'role_id': h['role_id'], 'role_name': h['role_name'],
             'removal_asked': (h['system_id'], h['role_id']) in pending}
            for h in holdings(company_id, [employee_id])]


ROW_FIELDS = ('id', 'employee_id', 'system_id', 'role_id', 'group_id', 'action', 'status', 'reason', 'requested_by_id',
              'decided_by_id', 'decided_at', 'decision_note', 'created_at', 'workflow_instance_id')


def _rows(qs) -> list[dict]:
    return [plain(r) for r in qs.values(*ROW_FIELDS, system_name=F('system__name'), role_name=F('role__name'),
                                        group_name=F('group__name'), employee_name=F('employee__name_en'),
                                        emp_code=F('employee__emp_code'), requested_by_name=F('requested_by__name'),
                                        decided_by_name=F('decided_by__name'), owner_name=F('system__owner_user__name'))]


def _may_see(user: AuthUser, employee_id: str) -> None:
    from empora.workflow.services import assert_manages
    assert_manages(user, employee_id)


def employee_access(user: AuthUser, employee_id: str) -> dict:
    """The access check of one person: what they hold, what waits, and every change (HR, their manager or themselves)."""
    eid = str(parse_uuid(employee_id))
    _may_see(user, eid)
    cid = company_id_of(user)
    changes = _rows(EmployeeAccess.objects.for_company(cid).filter(employee_id=eid).order_by('-created_at', '-id'))
    return {'holds': holdings(cid, [eid]), 'waiting': [r for r in changes if r['status'] == Status.PENDING],
            'changes': changes}


# ---------------------------------------------------------------- requests

def _steps(owner_id) -> list[dict]:
    """The system's owner decides; with no owner, HR (resolve_step also falls back to HR when the owner is away or is
    the person concerned)."""
    if owner_id:
        return [{'kind': 'user', 'userId': str(owner_id), 'label': 'System owner'}]
    return [{'role': 'hr'}]


def _open(user: AuthUser, cid: str, employee: dict, system: dict, role: dict | None, action: str, reason, group_id=None) -> str:
    row = EmployeeAccess.objects.create(company_id=cid, employee_id=employee['id'], system_id=system['id'],
                                        role_id=role['id'] if role else None, group_id=group_id, action=action,
                                        reason=reason, requested_by_id=user.id)
    what = f"{system['name']}{' as ' + role['name'] if role else ''}"
    # Nobody decides their own request: when the owner asks, HR decides.
    owner = system['owner_user_id'] if str(system['owner_user_id']) != str(user.id) else None
    inst = start_access_workflow(cid, str(row.pk), str(employee['id']), owner,
                                 title='Access change to approve', body=f"{ACTION_LABEL[action]} {what} for {employee['name_en']}")
    EmployeeAccess.objects.for_company(cid).filter(pk=row.pk).update(workflow_instance_id=inst['id'])
    audit('request', 'employee_access', actor_id=user.id, row_id=str(row.pk),
          after={'employeeId': str(employee['id']), 'systemId': str(system['id']), 'roleId': role and str(role['id']),
                 'action': action, 'reason': reason, 'groupId': group_id and str(group_id)})
    return str(row.pk)


def start_access_workflow(cid: str, row_id: str, employee_id: str, owner_id, *, title: str, body: str) -> dict:
    from empora.workflow.services import start_workflow
    return start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=row_id, employee_id=employee_id, title=title,
                          body=body, steps=_steps(owner_id))


def request_change(user: AuthUser, body: dict) -> dict:
    """Ask a system's owner to give or remove access: a system (and role), or each role of an access group."""
    b = plain(validate(AccessRequestIn, body))
    cid = company_id_of(user)
    _may_see(user, b['employeeId'])
    employee = Employee.objects.for_company(cid).filter(pk=b['employeeId']).values('id', 'name_en', 'status').first()
    if not employee:
        raise NotFoundError('employee not found')
    if b['action'] == Action.GRANT and employee['status'] != Employee.Status.ACTIVE:
        raise ConflictError('only an active employee is given access')
    reason = (b.get('reason') or '').strip() or None
    pairs: list[tuple[str, str | None]] = []
    if b.get('groupId'):
        g = AccessGroup.objects.for_company(cid).filter(pk=b['groupId']).values('id', 'role_ids').first()
        if not g:
            raise NotFoundError('access group not found')
        roles = {str(r['id']): str(r['system_id'])
                 for r in AccessSystemRole.objects.for_company(cid).filter(pk__in=g['role_ids']).values('id', 'system_id')}
        pairs = [(roles[str(r)], str(r)) for r in g['role_ids'] if str(r) in roles]
    elif b.get('systemId'):
        pairs = [(b['systemId'], b.get('roleId'))]
    else:
        raise BadRequestError('choose a system or an access group')
    sys_ids = {s for s, _ in pairs}
    systems_ = {str(s['id']): plain(s) for s in AccessSystem.objects.for_company(cid).filter(pk__in=sys_ids)
                .values('id', 'name', 'owner_user_id', 'active')}
    role_ids = {r for _, r in pairs if r}
    roles_ = {str(r['id']): plain(r) for r in AccessSystemRole.objects.for_company(cid).filter(pk__in=role_ids)
              .values('id', 'name', 'system_id')}
    held = {(h['system_id'], h['role_id']) for h in holdings(cid, [str(employee['id'])])}
    made, skipped = [], []
    with transaction.atomic():
        for sid, rid in pairs:
            system = systems_.get(sid)
            if not system:
                raise NotFoundError('system not found')
            role = roles_.get(rid) if rid else None
            if rid and (not role or role['system_id'] != sid):
                raise BadRequestError('this role is not one of the system\'s')
            label = f"{system['name']}{' as ' + role['name'] if role else ''}"
            if b['action'] == Action.GRANT:
                if not system['active']:
                    raise ConflictError(f"{system['name']} is switched off")
                if (sid, rid) in held:
                    skipped.append(f'{label}: already has it')
                    continue
            elif (sid, rid) not in held:
                skipped.append(f'{label}: does not have it')
                continue
            try:
                with transaction.atomic():
                    made.append(_open(user, cid, employee, system, role, b['action'], reason, b.get('groupId')))
            except IntegrityError as e:
                if not _unique(e, 'employee_access_pending_idx'):
                    raise
                skipped.append(f'{label}: a change is already waiting')
    if not made:
        raise ConflictError('; '.join(skipped) or 'nothing to ask for')
    return {'ids': made, 'skipped': skipped}


def revoke_all(user: AuthUser, employee_id: str, body: dict | None = None) -> dict:
    """HR asks every owner to remove what the person holds (an exit's "remove system access" task)."""
    cid = _hr(user)
    eid = str(parse_uuid(employee_id))
    reason = (plain(validate(AccessRevokeAllIn, body or {})).get('reason') or '').strip() or 'Leaving the company'
    employee = Employee.objects.for_company(cid).filter(pk=eid).values('id', 'name_en', 'status').first()
    if not employee:
        raise NotFoundError('employee not found')
    made = []
    with transaction.atomic():
        for h in held_systems(cid, eid):
            if h['removal_asked']:
                continue
            system = AccessSystem.objects.for_company(cid).filter(pk=h['system_id']).values('id', 'name', 'owner_user_id').get()
            role = {'id': h['role_id'], 'name': h['role_name']} if h['role_id'] else None
            made.append(_open(user, cid, employee, system, role, Action.REVOKE, reason))
    return {'ids': made}


def cancel_request(user: AuthUser, request_id: str) -> None:
    """Who asked, or HR, withdraws a change that still waits."""
    from empora.workflow.services import cancel_workflow
    cid = company_id_of(user)
    rid = parse_uuid(request_id)
    with transaction.atomic():
        r = EmployeeAccess.objects.for_company(cid).select_for_update().filter(pk=rid).values('id', 'status', 'requested_by_id').first()
        if not r:
            raise NotFoundError('request not found')
        if str(r['requested_by_id']) != str(user.id) and not has_role(user, 'hr'):
            raise ForbiddenError('only who asked, or HR, can withdraw it')
        if r['status'] != Status.PENDING:
            raise ConflictError('this change was already decided')
        EmployeeAccess.objects.for_company(cid).filter(pk=rid).update(status=Status.CANCELLED, decided_by_id=user.id, decided_at=Now())
        cancel_workflow(OBJECT_TYPE, str(rid))
        audit('cancel', 'employee_access', actor_id=user.id, row_id=str(rid))


def requests(user: AuthUser, query: dict) -> dict:
    """The approvals tracker: HR sees every change, a system's owner the changes to their systems. Waiting first."""
    q = plain(validate(AccessQuery, {k: v for k, v in query.items() if v not in ('', None)}))
    cid = company_id_of(user)
    qs = EmployeeAccess.objects.for_company(cid)
    if not has_role(user, 'hr'):
        owned = list(AccessSystem.objects.for_company(cid).filter(owner_user_id=user.id).values_list('id', flat=True))
        if not owned:
            raise ForbiddenError('requires role hr or owning a system')
        qs = qs.filter(system_id__in=owned)
    for key, col in (('status', 'status'), ('systemId', 'system_id'), ('employeeId', 'employee_id')):
        if q.get(key):
            qs = qs.filter(**{col: q[key]})
    rows = _rows(qs.order_by(F('decided_at').desc(nulls_first=True), '-created_at', '-id')[:500])
    return {'requests': rows}


def change_log(user: AuthUser, query: dict) -> dict:
    """Every access change, newest first: who asked, who decided and when (HR)."""
    cid = _hr(user)
    q = plain(validate(AccessQuery, {k: v for k, v in query.items() if v not in ('', None)}))
    qs = EmployeeAccess.objects.for_company(cid)
    for key, col in (('status', 'status'), ('systemId', 'system_id'), ('employeeId', 'employee_id')):
        if q.get(key):
            qs = qs.filter(**{col: q[key]})
    return {'log': _rows(qs.order_by('-created_at', '-id')[:1000])}


def system_holders(user: AuthUser, system_id: str) -> dict:
    """Who holds a system now (HR)."""
    cid = _hr(user)
    sid = parse_uuid(system_id)
    if not AccessSystem.objects.for_company(cid).filter(pk=sid).exists():
        raise NotFoundError('system not found')
    return {'holders': holdings(cid, system_id=sid)}


# ---------------------------------------------------------------- the owner's decision (workflow)

def decided(object_id: str, state: str, ctx) -> None:
    """Approval gives or removes the access; rejection keeps it as it was. Inside the decision's transaction (its
    context carries no company: the row is found by its id, which the workflow instance of this company holds)."""
    r = EmployeeAccess.objects.select_for_update().filter(pk=object_id).first()
    if r is None or r.status != Status.PENDING:
        raise ConflictError('this access change was already decided')
    new = Status.APPROVED if state == 'approved' else Status.REJECTED
    EmployeeAccess.objects.for_company(str(r.company_id)).filter(pk=r.pk).update(
        status=new, decided_by_id=ctx.actor_id, decided_at=Now(), decision_note=(ctx.reason or None) and str(ctx.reason)[:1000])
    audit('approve' if new == Status.APPROVED else 'reject', 'employee_access', actor_id=ctx.actor_id, row_id=str(r.pk),
          after={'action': r.action, 'reason': ctx.reason})


def summarise(inst: dict) -> dict:
    r = (EmployeeAccess.objects.for_company(str(inst['company_id'])).filter(pk=inst['object_id'])
         .values('action', 'reason', system_name=F('system__name'), role_name=F('role__name'),
                 employee_name=F('employee__name_en'), requested_by_name=F('requested_by__name'), group_name=F('group__name'))
         .first())
    if not r:
        return {}
    what = f"{r['system_name']}{' as ' + r['role_name'] if r['role_name'] else ''}"
    detail = f"For {r['employee_name']}, asked by {r['requested_by_name'] or 'HR'}"
    if r['group_name']:
        detail += f" (access group {r['group_name']})"
    return {'headline': f"{ACTION_LABEL[r['action']]} {what}", 'detail': detail, 'note': r['reason']}


def makers(inst: dict) -> set[str]:
    by = (EmployeeAccess.objects.for_company(str(inst['company_id'])).filter(pk=inst['object_id'])
          .values_list('requested_by_id', flat=True).first())
    return {str(by)} if by else set()


def register() -> None:
    from empora.workflow.services import register_handler, register_makers, register_summary
    register_handler(OBJECT_TYPE, decided)
    register_summary(OBJECT_TYPE, summarise)
    register_makers(OBJECT_TYPE, makers)
