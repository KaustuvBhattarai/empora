"""
The rights a company's own roles are made of (docs/rigo-parity/10-admin.md AD-10, Rigo's RigoHR Roles).

A custom role (company_role, empora.core.custom_roles) is a named set of these rights, held per company. Each right
stands for one of Empora's built-in company roles, the privileges every server check already knows (has_role,
has_module, HasRole): holding a custom role adds those built-in roles to the person's roles in that company, at the next
request. So a custom role can never give more than the built-in roles it lists, every check stays where it is on the
server, and the built-in roles keep their meaning.

Rigo's Module Rights and Administrative Rights are grouped the way Empora enforces them; `rigo` names the Rigo rights
each one covers, so HR finds them. Rigo's "Group user" right is a group role in Empora (group pages, group admins
only) and "Switch to employee" needs no right (everyone with an employee record has self-service).
"""
from __future__ import annotations

from dataclasses import dataclass

from .auth import ROLES

# What a right may stand for: the company roles an administrator can already give on the Users page. Never the owner
# (support) role, never a group role, never 'employee' (everyone with an account has it).
GRANTABLE: frozenset[str] = frozenset(ROLES) - {'employee'}

MODULE, ADMIN = 'module', 'admin'
GROUPS = ((MODULE, 'Module rights'), (ADMIN, 'Administrative rights'))


@dataclass(frozen=True)
class Right:
    key: str
    group: str
    label: str
    help: str
    grants: tuple[str, ...]
    rigo: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {'key': self.key, 'group': self.group, 'label': self.label, 'help': self.help, 'grants': list(self.grants),
                'rigo': list(self.rigo)}


RIGHTS: tuple[Right, ...] = (
    Right('core_hr', MODULE, 'Core HR, complete',
          'Every HR area: employees and their records, events, letters, leave and attendance, payroll, hiring, '
          'performance, training, tasks and travel, and the HR settings. The same access as the built-in HR role.',
          ('hr',), ('Core HR', 'Task', 'Performance', 'Training', 'Travel')),
    Right('payroll', MODULE, 'Payroll',
          'Pay runs, salaries, tax, loans, payslips and contractor payments. The same access as the built-in Payroll '
          'admin role.', ('payroll_admin',), ('Payroll',)),
    Right('leave_time', MODULE, 'Leave and time',
          'Leave, attendance, shifts, rosters, overtime, field work and corrections. The same access as the built-in '
          'Attendance admin role.', ('attendance_admin',), ('Leave', 'Shift')),
    Right('recruitment', MODULE, 'Recruitment',
          'Jobs, candidates, interviews and offers (not adding employees). The same access as the built-in Recruiter '
          'role.', ('recruiter',), ('Recruitment',)),
    Right('team', MODULE, 'Team',
          'Approvals, attendance and leave of the people the person manages. Department and branch heads have it '
          'already. The same access as the built-in Manager role.', ('manager',)),
    Right('insights', MODULE, 'Executive view',
          'Read-only overview, insights and dashboards. The same access as the built-in Executive role.',
          ('executive',)),
    Right('administration', ADMIN, 'Administration',
          'Company settings, users and roles, approval flows and approval override, above every module right. The '
          'same access as the built-in Admin role.', ('admin',),
          ('Settings', 'Roles and users', 'Approval flows', 'Approval override')),
)
BY_KEY: dict[str, Right] = {r.key: r for r in RIGHTS}
KEYS: tuple[str, ...] = tuple(BY_KEY)

assert all(set(r.grants) <= GRANTABLE for r in RIGHTS), 'a right may only stand for grantable built-in roles'


def roles_for(rights) -> tuple[str, ...]:
    """The built-in company roles a set of rights gives, in ROLES order. Unknown keys give nothing, and nothing outside
    GRANTABLE is ever returned, whatever is stored."""
    given = {g for k in (rights or ()) if k in BY_KEY for g in BY_KEY[k].grants}
    return tuple(r for r in ROLES if r in given and r in GRANTABLE)


def catalogue() -> dict:
    return {'groups': [{'key': k, 'label': label} for k, label in GROUPS], 'rights': [r.as_dict() for r in RIGHTS]}


# ---------------------------------------------------------------- who holds what (read by auth, users and recovery)

def _m():
    from empora.db import models as m
    return m


def grants_by_company(user_id, company_ids=None) -> dict[str, tuple[str, ...]]:
    """{company id: built-in roles given by the ACTIVE custom roles the person holds there}. One query."""
    m = _m()
    qs = m.CompanyRoleMember.objects.filter(user_id=user_id, role__status=m.CompanyRole.Status.ACTIVE)
    if company_ids is not None:
        qs = qs.filter(company_id__in=list(company_ids))
    rights: dict[str, set[str]] = {}
    for cid, keys in qs.values_list('company_id', 'role__rights'):
        rights.setdefault(str(cid), set()).update(keys or ())
    return {cid: roles_for(keys) for cid, keys in rights.items()}


def grants_in_company(company_id, user_ids=None) -> dict[str, tuple[str, ...]]:
    """{user id: built-in roles given by the active custom roles they hold in this company}. One query."""
    m = _m()
    qs = m.CompanyRoleMember.objects.for_company(company_id).filter(role__status=m.CompanyRole.Status.ACTIVE)
    if user_ids is not None:
        qs = qs.filter(user_id__in=list(user_ids))
    rights: dict[str, set[str]] = {}
    for uid, keys in qs.values_list('user_id', 'role__rights'):
        rights.setdefault(str(uid), set()).update(keys or ())
    return {uid: roles_for(keys) for uid, keys in rights.items()}


def grants_of_users(user_ids) -> dict[str, dict[str, tuple[str, ...]]]:
    """{user id: {company id: roles}} for several people in every company. One query."""
    m = _m()
    rights: dict[str, dict[str, set[str]]] = {}
    for uid, cid, keys in (m.CompanyRoleMember.objects.filter(user_id__in=list(user_ids), role__status=m.CompanyRole.Status.ACTIVE)
                           .values_list('user_id', 'company_id', 'role__rights')):
        rights.setdefault(str(uid), {}).setdefault(str(cid), set()).update(keys or ())
    return {uid: {cid: roles_for(k) for cid, k in by.items()} for uid, by in rights.items()}
