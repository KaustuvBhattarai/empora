"""
Custom roles (docs/rigo-parity/10-admin.md AD-10): a company's own roles built from the rights catalogue. A right stands
for a built-in role, so a custom role never gives more than those roles; every check stays on the server.

Covered: what a role gives and does not give, privilege escalation, isolation between companies, taking a role away
from someone who is signed in (and disabling it), the last administrator, the audit trail, and the built-in roles
behaving as before.
"""
import json

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from empora.core import auth, custom_roles, recovery, rights
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError, ValidationError
from empora.db.models import CompanyMembership, CompanyRole, CompanyRoleMember, CompanyGroup, GroupMember
from tests.web.factories import PW, make_company, make_employee, make_user, sign_in

J = 'application/json'


@pytest.fixture
def world(db):
    class W:
        pass
    w = W()
    w.acme = make_company('ACME', 'Acme Pvt. Ltd.')
    w.beta = make_company('BETA', 'Beta Pvt. Ltd.')
    w.admin = make_user(w.acme, roles=('admin',), employee=make_employee(w.acme))
    w.admin2 = make_user(w.acme, roles=('admin',), employee=make_employee(w.acme))
    w.hr = make_user(w.acme, roles=('hr',), employee=make_employee(w.acme))
    w.clerk = make_user(w.acme, roles=('employee',), employee=make_employee(w.acme))
    w.other = make_user(w.acme, roles=('employee',), employee=make_employee(w.acme))
    w.beta_admin = make_user(w.beta, roles=('admin',), employee=make_employee(w.beta))
    w.beta_clerk = make_user(w.beta, roles=('employee',), employee=make_employee(w.beta))
    return w


def _role(actor, rights, name='Leave desk'):
    return custom_roles.create_role(actor, {'name': name, 'rights': rights})


def _balances(w) -> str:
    """Someone else's leave balances: HR and the attendance area only."""
    return f'/api/v1/leave/balances?employeeId={w.other.employee_id}'


def _client(user) -> tuple[Client, str]:
    c = Client()
    return c, sign_in(c, user)


# ---------------------------------------------------------------- the catalogue

def test_every_right_stands_for_grantable_built_in_roles_only():
    assert rights.GRANTABLE == frozenset(auth.ROLES) - {'employee'}
    assert 'owner' not in rights.GRANTABLE and not set(auth.GROUP_ROLES) & rights.GRANTABLE
    for r in rights.RIGHTS:
        assert r.grants and set(r.grants) <= rights.GRANTABLE
    # Whatever is stored, only built-in company roles come out.
    assert rights.roles_for(['owner', 'group_admin', 'admin', 'superuser', None]) == ()
    assert rights.roles_for(['leave_time', 'payroll']) == ('payroll_admin', 'attendance_admin')
    assert rights.roles_for(['administration']) == ('admin',)


# ---------------------------------------------------------------- what a role gives

def test_a_leave_and_time_role_opens_leave_and_is_refused_payroll(world):
    role = _role(world.admin, ['leave_time'])
    c, token = _client(world.clerk)
    assert c.get(_balances(world)).status_code == 403
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    me = auth.resolve_session(token)
    assert 'attendance_admin' in me.roles and 'hr' not in me.roles and 'payroll_admin' not in me.roles
    assert c.get(_balances(world)).status_code == 200
    assert c.get('/api/v1/payroll/overview').status_code == 403
    assert c.get('/api/v1/settings').status_code == 403           # HR only
    assert c.get('/api/v1/auth/me').json()['user']['roles'] == ['employee', 'attendance_admin']


def test_a_core_hr_role_works_as_hr_but_cannot_touch_roles_or_users(world):
    role = _role(world.admin, ['core_hr'], name='HR standard')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    c, token = _client(world.clerk)
    assert c.get('/api/v1/settings').status_code == 200
    assert c.get('/api/v1/roles').status_code == 200              # HR reads the roles
    r = c.post('/api/v1/roles', json.dumps({'name': 'Mine', 'rights': ['administration']}), content_type=J)
    assert r.status_code == 403
    r = c.post(f"/api/v1/roles/{role['id']}/assign", json.dumps({'userIds': [world.other.id]}), content_type=J)
    assert r.status_code == 403
    r = c.patch(f'/api/v1/auth/users/{world.clerk.id}', json.dumps({'roles': ['admin']}), content_type=J)
    assert r.status_code == 403
    # Admin-only settings (the sign-in policy) stay closed.
    assert 'admin' not in auth.resolve_session(token).roles


# ---------------------------------------------------------------- privilege escalation

@pytest.mark.parametrize('bad', [['owner'], ['admin'], ['group_admin'], ['hr'], ['core_hr', 'everything'], []])
def test_rights_outside_the_catalogue_are_refused(world, bad):
    with pytest.raises(ValidationError):
        _role(world.admin, bad)
    role = _role(world.admin, ['team'], name='Team leads')
    with pytest.raises(ValidationError):
        custom_roles.set_rights(world.admin, role['id'], {'rights': bad})
    assert CompanyRole.objects.get(pk=role['id']).rights == ['team']


def test_stored_rights_never_give_more_than_the_catalogue(world):
    """Even a row written behind the application's back gives only built-in company roles."""
    role = CompanyRole.objects.create(company_id=world.acme.id, name='Forged', rights=['owner', 'group_admin', 'payroll'])
    CompanyRoleMember.objects.create(company_id=world.acme.id, role=role, user_id=world.clerk.id)
    _c, token = _client(world.clerk)
    me = auth.resolve_session(token)
    assert set(me.roles) == {'employee', 'payroll_admin'}
    assert not auth.is_owner(me.roles) and me.group_roles == ()


@pytest.mark.parametrize('call', ['create', 'rename', 'rights', 'assign', 'unassign'])
def test_only_an_administrator_changes_roles(world, call):
    role = _role(world.admin, ['leave_time'])
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.other.id]})
    hr_holder = _role(world.admin, ['core_hr', 'payroll', 'leave_time', 'recruitment', 'team', 'insights'], name='All modules')
    custom_roles.assign(world.admin, hr_holder['id'], {'userIds': [world.clerk.id]})
    for actor in (world.hr, auth.resolve_session(_client(world.clerk)[1])):
        with pytest.raises(ForbiddenError):
            {
                'create': lambda: _role(actor, ['administration'], name='Escalate'),
                'rename': lambda: custom_roles.update_role(actor, role['id'], {'name': 'Renamed'}),
                'rights': lambda: custom_roles.set_rights(actor, hr_holder['id'], {'rights': ['administration']}),
                'assign': lambda: custom_roles.assign(actor, role['id'], {'userIds': [actor.id]}),
                'unassign': lambda: custom_roles.unassign(actor, role['id'], {'userIds': [world.other.id]}),
            }[call]()
    assert CompanyRole.objects.get(pk=hr_holder['id']).rights != ['administration']


def test_a_password_change_pending_admin_cannot_change_roles(world):
    pending = make_user(world.acme, roles=('admin',), must_change_password=True)
    with pytest.raises(ForbiddenError):
        _role(pending, ['team'])


def test_hr_cannot_reset_the_password_of_someone_whose_custom_role_gives_more(world):
    """A custom role protects its holder like the built-in roles it gives: HR resetting a payroll or admin holder's
    password would let HR take that access."""
    for rights_, name in ((['payroll'], 'Payroll desk'), (['administration'], 'Administrators')):
        role = _role(world.admin, rights_, name=name)
        holder = make_user(world.acme, roles=('employee',), employee=make_employee(world.acme))
        custom_roles.assign(world.admin, role['id'], {'userIds': [holder.id]})
        assert holder.id not in recovery.resettable_ids(world.hr, [holder.id])
        with pytest.raises(ForbiddenError):
            recovery.admin_reset_password(world.hr, holder.id, method='temporary', reason='lost it', base='http://x/')
    assert world.clerk.id in recovery.resettable_ids(world.hr, [world.clerk.id])     # a plain employee: as before


def test_hr_cannot_close_the_account_of_an_administrator_by_custom_role(world):
    from empora.core.users import assert_may_close_account
    role = _role(world.admin, ['administration'], name='Administrators')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    with pytest.raises(ForbiddenError):
        assert_may_close_account(world.hr, str(world.acme.id), world.clerk.employee_id, '2083-01-01')


def test_a_group_role_holder_is_given_a_role_by_a_group_administrator_only(world):
    group = CompanyGroup.objects.create(code='G1', name_en='Group')
    world.acme.group = group
    world.acme.save(update_fields=['group'])
    GroupMember.objects.create(user_id=world.clerk.id, group=group, roles=['group_executive'])
    role = _role(world.admin, ['payroll'])
    with pytest.raises(ForbiddenError):
        custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    assert not CompanyRoleMember.objects.filter(user_id=world.clerk.id).exists()


def test_the_owner_account_cannot_be_given_a_role(world):
    owner = make_user(None, roles=('owner',))
    role = _role(world.admin, ['team'])
    with pytest.raises(NotFoundError):
        custom_roles.assign(world.admin, role['id'], {'userIds': [owner.id]})


# ---------------------------------------------------------------- isolation between companies

def test_another_companys_admin_cannot_see_change_or_give_a_role(world):
    role = _role(world.admin, ['payroll'])
    assert custom_roles.list_roles(world.beta_admin)['roles'] == []
    for call in (lambda: custom_roles.update_role(world.beta_admin, role['id'], {'status': 'disabled'}),
                 lambda: custom_roles.set_rights(world.beta_admin, role['id'], {'rights': ['administration']}),
                 lambda: custom_roles.assign(world.beta_admin, role['id'], {'userIds': [world.beta_clerk.id]}),
                 lambda: custom_roles.unassign(world.beta_admin, role['id'], {'userIds': [world.clerk.id]})):
        with pytest.raises(NotFoundError):
            call()
    c, _t = _client(world.beta_admin)
    assert c.patch(f"/api/v1/roles/{role['id']}", json.dumps({'name': 'Mine now'}), content_type=J).status_code == 404
    assert CompanyRole.objects.get(pk=role['id']).name == 'Leave desk'


def test_a_role_cannot_be_given_to_someone_of_another_company(world):
    role = _role(world.admin, ['payroll'])
    with pytest.raises(NotFoundError):
        custom_roles.assign(world.admin, role['id'], {'userIds': [world.beta_clerk.id]})
    # Nor through the database: the holder row's company must be the role's.
    with pytest.raises(IntegrityError), transaction.atomic():
        CompanyRoleMember.objects.create(company_id=world.beta.id, role_id=role['id'], user_id=world.beta_clerk.id)


def test_a_role_counts_only_in_its_own_company(world):
    """Someone who works in Acme and, through a membership, in Beta holds an Acme role: it gives nothing in Beta."""
    CompanyMembership.objects.create(user_id=world.clerk.id, company=world.beta, roles=['employee'])
    role = _role(world.admin, ['payroll', 'administration'], name='Acme payroll')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    c, token = _client(world.clerk)
    me = auth.resolve_session(token)
    assert {'admin', 'payroll_admin'} <= set(me.roles) and me.company_id == str(world.acme.id)
    beta_ref = me.company(world.beta.id)
    assert beta_ref.roles == ('employee',)
    in_beta = auth.switch_company(me, token, str(world.beta.id))
    assert in_beta.roles == ('employee',)
    assert c.get('/api/v1/payroll/overview').status_code == 403
    assert c.get('/api/v1/roles').status_code == 403


# ---------------------------------------------------------------- taking a role away from someone signed in

def test_taking_a_role_away_applies_to_a_signed_in_person_at_the_next_request(world):
    role = _role(world.admin, ['payroll'], name='Payroll desk')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    c, token = _client(world.clerk)
    assert c.get('/api/v1/payroll/overview').status_code == 200
    admin_c, _t = _client(world.admin)
    r = admin_c.post(f"/api/v1/roles/{role['id']}/unassign", json.dumps({'userIds': [world.clerk.id]}), content_type=J)
    assert r.status_code == 200 and r.json()['role']['holders'] == []
    # Same session, no sign-in again: the rights are gone.
    assert c.get('/api/v1/payroll/overview').status_code == 403
    assert 'payroll_admin' not in auth.resolve_session(token).roles
    assert c.get('/api/v1/auth/me').status_code == 200            # still signed in, as an employee


def test_disabling_a_role_removes_its_rights_at_the_next_request_and_enabling_restores_them(world):
    role = _role(world.admin, ['leave_time'])
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    c, _token = _client(world.clerk)
    assert c.get(_balances(world)).status_code == 200
    custom_roles.update_role(world.admin, role['id'], {'status': 'disabled'})
    assert c.get(_balances(world)).status_code == 403
    with pytest.raises(BadRequestError):
        custom_roles.assign(world.admin, role['id'], {'userIds': [world.other.id]})
    custom_roles.update_role(world.admin, role['id'], {'status': 'active'})
    assert c.get(_balances(world)).status_code == 200


def test_changing_a_roles_rights_applies_to_its_holders_at_once(world):
    role = _role(world.admin, ['leave_time'])
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    c, _token = _client(world.clerk)
    assert c.get('/api/v1/payroll/overview').status_code == 403
    custom_roles.set_rights(world.admin, role['id'], {'rights': ['payroll']})
    assert c.get('/api/v1/payroll/overview').status_code == 200
    assert c.get(_balances(world)).status_code == 403


# ---------------------------------------------------------------- administrators

def test_nobody_removes_their_own_administrator_rights_and_the_last_administrator_stays(world):
    solo = make_company('SOLO', 'Solo Ltd')
    founder = make_user(solo, roles=('admin',))
    keeper = make_user(solo, roles=('employee',))
    role = _role(founder, ['administration'], name='Administrators')
    custom_roles.assign(founder, role['id'], {'userIds': [keeper.id]})
    # The built-in admin steps down: the custom-role administrator keeps the company administered.
    from empora.core.users import admin_update_user
    admin_update_user(auth.resolve_session(auth.login(keeper.email, PW).token), founder.id, {'roles': ['employee']})
    keeper_now = auth.resolve_session(auth.login(keeper.email, PW).token)
    assert 'admin' in keeper_now.roles
    # The last administrator, by custom role, cannot take it from themselves, disable it or empty its rights.
    for call in (lambda: custom_roles.unassign(keeper_now, role['id'], {'userIds': [keeper.id]}),
                 lambda: custom_roles.update_role(keeper_now, role['id'], {'status': 'disabled'}),
                 lambda: custom_roles.set_rights(keeper_now, role['id'], {'rights': ['team']})):
        with pytest.raises(BadRequestError):
            call()
    assert CompanyRoleMember.objects.filter(role_id=role['id'], user_id=keeper.id).exists()
    assert CompanyRole.objects.get(pk=role['id']).status == 'active'


def test_an_administrator_cannot_disable_the_built_in_admin_of_the_last_custom_admin_check(world):
    """With another built-in administrator present, taking an administration role away works."""
    role = _role(world.admin, ['administration'], name='Administrators')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    custom_roles.unassign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    assert not CompanyRoleMember.objects.filter(role_id=role['id']).exists()


# ---------------------------------------------------------------- audit and listing

def test_every_change_is_audited_with_the_rights(world):
    from tests.support.sql import rows
    role = _role(world.admin, ['leave_time'])
    custom_roles.set_rights(world.admin, role['id'], {'rights': ['leave_time', 'team']})
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    custom_roles.unassign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    custom_roles.update_role(world.admin, role['id'], {'status': 'disabled'})
    got = rows("SELECT action, table_name, row_id, actor_id::text AS actor, before, after FROM audit_log "
               "WHERE table_name IN ('company_role', 'company_role_member') ORDER BY id")
    assert [(r['action'], r['table_name']) for r in got] == [
        ('create', 'company_role'), ('update', 'company_role'), ('assign', 'company_role_member'),
        ('unassign', 'company_role_member'), ('update', 'company_role')]
    assert all(r['actor'] == world.admin.id for r in got)
    assert got[1]['before']['rights'] == ['leave_time'] and got[1]['after']['grants'] == ['manager', 'attendance_admin']
    assert got[2]['row_id'] == world.clerk.id and got[2]['after']['grants'] == ['manager', 'attendance_admin']
    assert got[4]['after']['status'] == 'disabled'


def test_the_list_shows_roles_holders_and_the_users_page_shows_who_holds_what(world):
    from empora.core.users import list_users
    role = _role(world.admin, ['payroll'], name='Payroll desk')
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    out = custom_roles.list_roles(world.hr)
    assert [r['key'] for r in out['rights']][0] == 'core_hr' and out['builtIn'][0] == 'admin'
    (listed,) = out['roles']
    assert listed['name'] == 'Payroll desk' and listed['grants'] == ['payroll_admin']
    assert [h['id'] for h in listed['holders']] == [world.clerk.id]
    users = {str(u['id']): u for u in list_users(world.hr)}
    assert users[world.clerk.id]['custom_roles'] == [{'id': role['id'], 'name': 'Payroll desk', 'status': 'active'}]
    assert users[world.other.id]['custom_roles'] == []
    with pytest.raises(Exception):
        _role(world.admin, ['team'], name=' payroll DESK ')        # names are unique, ignoring case and spaces


def test_holders_are_counted_where_roles_are_looked_up(world):
    """Notifications and approver lookups (company_users) see the built-in roles a custom role gives."""
    from empora.core.users import company_roles, user_ids_with_role
    role = _role(world.admin, ['payroll'])
    custom_roles.assign(world.admin, role['id'], {'userIds': [world.clerk.id]})
    assert 'payroll_admin' in company_roles(str(world.acme.id), world.clerk.id)
    assert world.clerk.id in user_ids_with_role(str(world.acme.id), 'payroll_admin')
    assert world.clerk.id not in user_ids_with_role(str(world.beta.id), 'payroll_admin')


# ---------------------------------------------------------------- built-in roles as before

def test_built_in_roles_behave_as_before(world, django_assert_max_num_queries):
    _c, token = _client(world.hr)
    with django_assert_max_num_queries(2):         # the session (with every hint) and last_seen_at, as before
        me = auth.resolve_session(token)
    assert me.roles == ('hr',)
    c, _t = _client(world.hr)
    assert c.get('/api/v1/settings').status_code == 200
    assert c.get('/api/v1/payroll/overview').status_code == 200
    assert c.post('/api/v1/roles', json.dumps({'name': 'X', 'rights': ['team']}), content_type=J).status_code == 403
    e, _t = _client(world.clerk)
    assert e.get(_balances(world)).status_code == 403
    assert e.get('/api/v1/roles').status_code == 403
