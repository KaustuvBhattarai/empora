"""
Custom roles (docs/rigo-parity/10-admin.md AD-10, Rigo's RigoHR Roles): a company names its own roles, each a set of
rights from the catalogue in empora.core.rights, and gives them to its people. Rights stand for Empora's built-in
company roles, so a custom role gives exactly the access of the built-in roles it lists and never more; the server
checks stay as they are (auth.company_access merges the grants into the person's roles at every request).

Rules, all checked here:
- HR and administrators read the roles; only an administrator creates, changes, disables or gives them (Rigo's "Roles
  and users" right is part of Administration).
- Rights must be in the catalogue. A role belongs to one company and is held only there: holders must be accounts of
  the company (home accounts or members), never someone of another company, never the owner (support) account.
- Someone with a group role is given or relieved of a role by a group administrator only (SEC-A-06).
- Disabled, never deleted. A disabled role gives nothing and cannot be given; enabling it gives its rights back.
- A change takes effect at the person's next request, signed in or not.
- Nobody removes their own administrator rights this way, and the company always keeps an administrator who can sign
  in.
- Every change is audited with the role's rights and the built-in roles they give (the access review, AD-14, reads it).
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models.functions import Lower, Now
from rest_framework import serializers

from .audit import audit
from .auth import ROLES, AuthUser, assert_not_owner_target, company_id_of, has_role, is_owner
from .errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from .rights import KEYS, catalogue, roles_for
from .scoping import as_uuid
from .validation import plain, validate

MAX_HOLDERS_PER_CALL = 500


class RoleIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
    rights = serializers.ListField(child=serializers.ChoiceField(KEYS), min_length=1, max_length=len(KEYS))


class RoleChangeIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80, required=False)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
    status = serializers.ChoiceField(('active', 'disabled'), required=False)


class RightsIn(serializers.Serializer):
    rights = serializers.ListField(child=serializers.ChoiceField(KEYS), min_length=1, max_length=len(KEYS))


class HoldersIn(serializers.Serializer):
    userIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=MAX_HOLDERS_PER_CALL)


def _m():
    from empora.db import models as m
    return m


def _reader(actor: AuthUser) -> str:
    if actor.must_change_password:
        raise ForbiddenError('password change required')
    if not has_role(actor, 'hr'):
        raise ForbiddenError('requires role hr or admin')
    return company_id_of(actor)


def _admin(actor: AuthUser) -> str:
    if actor.must_change_password:
        raise ForbiddenError('password change required')
    if not has_role(actor):
        raise ForbiddenError('requires role admin')
    return company_id_of(actor)


def _rights(keys) -> list[str]:
    """Catalogue order, each once."""
    given = set(keys or ())
    return [k for k in KEYS if k in given]


def _snapshot(role) -> dict:
    return {'name': role.name, 'description': role.description, 'status': role.status, 'rights': list(role.rights),
            'grants': list(roles_for(role.rights))}


def _role(cid: str, role_id, *, lock: bool = False):
    qs = _m().CompanyRole.objects.for_company(cid).filter(pk=as_uuid(role_id))
    role = (qs.select_for_update() if lock else qs).first()
    if role is None:
        raise NotFoundError('role not found')
    return role


def _holders(cid: str, role_ids) -> dict[str, list[dict]]:
    m = _m()
    out: dict[str, list[dict]] = {}
    for rid, uid, name, email, status in (m.CompanyRoleMember.objects.for_company(cid).filter(role_id__in=list(role_ids))
                                          .order_by(Lower('user__name'))
                                          .values_list('role_id', 'user_id', 'user__name', 'user__email', 'user__status')):
        out.setdefault(str(rid), []).append({'id': str(uid), 'name': name, 'email': email, 'status': status})
    return out


def _out(role, holders: list[dict]) -> dict:
    return {'id': str(role.id), 'name': role.name, 'description': role.description, 'rights': _rights(role.rights),
            'grants': list(roles_for(role.rights)), 'status': role.status, 'holders': holders,
            'createdAt': role.created_at, 'updatedAt': role.updated_at}


def role_json(cid: str, role) -> dict:
    return _out(role, _holders(cid, [role.id]).get(str(role.id), []))


def list_roles(actor: AuthUser) -> dict:
    """GET /roles: the rights catalogue, the built-in roles, and the company's custom roles with their holders (active
    first, then by name)."""
    cid = _reader(actor)
    roles = list(_m().CompanyRole.objects.for_company(cid).order_by('status', Lower('name')))
    holders = _holders(cid, [r.id for r in roles])
    return {**catalogue(), 'builtIn': [r for r in ROLES], 'roles': [_out(r, holders.get(str(r.id), [])) for r in roles]}


def held_in_company(company_id: str) -> dict[str, list[dict]]:
    """{user id: [{id, name, status}]}: the custom roles each person holds in the company (the Users page)."""
    out: dict[str, list[dict]] = {}
    for uid, rid, name, status in (_m().CompanyRoleMember.objects.for_company(company_id).order_by(Lower('role__name'))
                                   .values_list('user_id', 'role_id', 'role__name', 'role__status')):
        out.setdefault(str(uid), []).append({'id': str(rid), 'name': name, 'status': status})
    return out


def _dup_name(e: IntegrityError) -> ConflictError:
    return ConflictError('another role already has this name')


@transaction.atomic
def create_role(actor: AuthUser, body: dict) -> dict:
    cid = _admin(actor)
    b = validate(RoleIn, body)
    name = b['name'].strip()
    if not name:
        raise BadRequestError('name is required')
    m = _m()
    try:
        with transaction.atomic():
            role = m.CompanyRole.objects.create(company_id=cid, name=name, description=(b.get('description') or '').strip() or None,
                                                rights=_rights(b['rights']), created_by_id=actor.id)
    except IntegrityError as e:
        raise _dup_name(e) from e
    role.refresh_from_db()
    audit('create', 'company_role', actor_id=actor.id, row_id=str(role.id), after=_snapshot(role))
    return role_json(cid, role)


def _gave_admin(role) -> bool:
    return role.status == 'active' and 'admin' in roles_for(role.rights)


def _check_admins_kept(actor: AuthUser, cid: str) -> None:
    """After a change that may take administrator rights away (still inside its transaction, so a refusal undoes it):
    the actor keeps theirs, and someone who can sign in is still an administrator."""
    from .users import admins_who_could_sign_in, company_roles
    if not is_owner(actor.roles) and 'admin' in actor.roles and 'admin' not in (company_roles(cid, actor.id) or []):
        raise BadRequestError('you cannot remove your own administrator rights; another administrator must do it')
    if admins_who_could_sign_in(cid) == 0:
        raise BadRequestError('this would leave the company without an administrator who can sign in; '
                              'add another administrator first')


@transaction.atomic
def update_role(actor: AuthUser, role_id, body: dict) -> dict:
    """PATCH /roles/<id>: name, description, or status (disable / enable)."""
    cid = _admin(actor)
    b = validate(RoleChangeIn, body, partial=True)
    role = _role(cid, role_id, lock=True)
    before = _snapshot(role)
    gave_admin = _gave_admin(role)
    changes = {}
    if 'name' in b:
        name = b['name'].strip()
        if not name:
            raise BadRequestError('name is required')
        changes['name'] = name
    if 'description' in b:
        changes['description'] = (b['description'] or '').strip() or None
    if 'status' in b:
        changes['status'] = b['status']
    if not changes:
        return role_json(cid, role)
    m = _m()
    try:
        with transaction.atomic():
            m.CompanyRole.objects.for_company(cid).filter(pk=role.pk).update(**changes, updated_at=Now())
    except IntegrityError as e:
        raise _dup_name(e) from e
    role.refresh_from_db()
    if gave_admin and not _gave_admin(role):
        _check_admins_kept(actor, cid)
    after = _snapshot(role)
    after['holders'] = m.CompanyRoleMember.objects.for_company(cid).filter(role_id=role.pk).count()
    audit('update', 'company_role', actor_id=actor.id, row_id=str(role.id), before=before, after=after)
    return role_json(cid, role)


@transaction.atomic
def set_rights(actor: AuthUser, role_id, body: dict) -> dict:
    """PUT /roles/<id>/rights: the role's rights, replaced. Its holders have the new rights at their next request."""
    cid = _admin(actor)
    b = validate(RightsIn, body)
    role = _role(cid, role_id, lock=True)
    before = _snapshot(role)
    gave_admin = _gave_admin(role)
    m = _m()
    m.CompanyRole.objects.for_company(cid).filter(pk=role.pk).update(rights=_rights(b['rights']), updated_at=Now())
    role.refresh_from_db()
    if gave_admin and not _gave_admin(role):
        _check_admins_kept(actor, cid)
    after = _snapshot(role)
    after['holders'] = m.CompanyRoleMember.objects.for_company(cid).filter(role_id=role.pk).count()
    audit('update', 'company_role', actor_id=actor.id, row_id=str(role.id), before=before, after=after)
    return role_json(cid, role)


def _company_accounts(cid: str, user_ids) -> set[str]:
    """Which of these accounts belong to the company: home accounts and members (any status). Group-only access and
    accounts of other companies are not among them."""
    m = _m()
    ids = [as_uuid(u) for u in user_ids]
    home = {str(x) for x in m.AppUser.objects.home_of(cid).filter(pk__in=ids).values_list('id', flat=True)}
    members = {str(x) for x in m.CompanyMembership.objects.for_company(cid).filter(user_id__in=ids)
               .values_list('user_id', flat=True)}
    return home | members


def _targets(actor: AuthUser, cid: str, body: dict, what: str) -> list[str]:
    """The validated holders, checked before the change's transaction so a refusal for a group-role holder stays in
    the audit log."""
    from .users import refuse_unless_group_admin
    ids = list(dict.fromkeys(str(u) for u in plain(validate(HoldersIn, body))['userIds']))
    for uid in ids:
        assert_not_owner_target(uid)
    missing = set(ids) - _company_accounts(cid, ids)
    if missing:
        raise NotFoundError('user not found')
    for uid in ids:
        refuse_unless_group_admin(actor, uid, what)
    return ids


def assign(actor: AuthUser, role_id, body: dict) -> dict:
    """POST /roles/<id>/assign {userIds}: give the role to accounts of this company."""
    cid = _admin(actor)
    ids = _targets(actor, cid, body, 'give them a role')
    return _assign(actor, cid, role_id, ids)


@transaction.atomic
def _assign(actor: AuthUser, cid: str, role_id, ids: list[str]) -> dict:
    m = _m()
    role = _role(cid, role_id, lock=True)
    if role.status != 'active':
        raise BadRequestError('this role is disabled; enable it before giving it to anyone')
    have = {str(x) for x in m.CompanyRoleMember.objects.for_company(cid).filter(role_id=role.pk, user_id__in=ids).values_list('user_id', flat=True)}
    new = [u for u in ids if u not in have]
    m.CompanyRoleMember.objects.bulk_create(
        [m.CompanyRoleMember(company_id=cid, role_id=role.pk, user_id=u, assigned_by_id=actor.id) for u in new])
    snap = _snapshot(role)
    for uid in new:
        audit('assign', 'company_role_member', actor_id=actor.id, row_id=uid,
              after={'roleId': str(role.id), 'role': role.name, 'rights': snap['rights'], 'grants': snap['grants']})
    return role_json(cid, role)


def unassign(actor: AuthUser, role_id, body: dict) -> dict:
    """POST /roles/<id>/unassign {userIds}: take the role away. People signed in lose its rights at their next
    request."""
    cid = _admin(actor)
    ids = _targets(actor, cid, body, 'take a role away from them')
    return _unassign(actor, cid, role_id, ids)


@transaction.atomic
def _unassign(actor: AuthUser, cid: str, role_id, ids: list[str]) -> dict:
    m = _m()
    role = _role(cid, role_id, lock=True)
    gone = [str(u) for u in m.CompanyRoleMember.objects.for_company(cid).filter(role_id=role.pk, user_id__in=ids).values_list('user_id', flat=True)]
    m.CompanyRoleMember.objects.for_company(cid).filter(role_id=role.pk, user_id__in=gone).delete()
    if gone and _gave_admin(role):
        _check_admins_kept(actor, cid)
    snap = _snapshot(role)
    for uid in gone:
        audit('unassign', 'company_role_member', actor_id=actor.id, row_id=uid,
              before={'roleId': str(role.id), 'role': role.name, 'rights': snap['rights'], 'grants': snap['grants']})
    return role_json(cid, role)
