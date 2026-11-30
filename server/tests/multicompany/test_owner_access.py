"""
The owner (support) role: a cross-company account above admin, not an employee of any company, never assignable or
reachable through the app. Uses the `world` fixture (alpha grouped with beta; gamma standalone) — an owner sees all
three. See docs/security/OWNER_ACCESS.md.
"""
import pytest

from empora.core import auth, recovery, users
from empora.core.errors import BadRequestError, NotFoundError, UnauthorizedError

PW = 'a long enough passphrase'


@pytest.fixture
def owner(world):
    """An owner account: no home company, no employee record, only the owner role."""
    return auth.create_user(company_id=None, email='support@corevalley.test', name='Support', password=PW,
                            roles=[auth.OWNER_ROLE])


def test_owner_sees_and_can_act_in_every_company(world, owner):
    user = auth.resolve_session(auth.login(owner.email, PW).token)
    assert set(user.company_ids) == {str(world.alpha.id), str(world.beta.id), str(world.gamma.id)}
    assert user.employee_id is None and user.home_company_id is None
    # Above admin: passes every company and group role check, in whichever company is active.
    assert auth.has_role(user, 'hr') and auth.has_role(user, 'payroll_admin') and user.has_group_role('group_admin')


def test_owner_has_the_group_hub_in_a_grouped_company(world, owner):
    from empora.group.services import can_view
    from empora.group_admin.common import can_administer, can_transfer

    token = auth.login(owner.email, PW).token
    user = auth.switch_company(auth.resolve_session(token), token, str(world.alpha.id))  # alpha is grouped with beta
    assert can_administer(user) and can_transfer(user) and can_view(user)


def test_owner_can_switch_into_a_standalone_company(world, owner):
    token = auth.login(owner.email, PW).token
    user = auth.resolve_session(token)
    there = auth.switch_company(user, token, str(world.gamma.id))
    assert there.company_id == str(world.gamma.id) and auth.has_role(there, 'admin')


def test_owner_must_set_up_two_step(owner):
    user = auth.resolve_session(auth.login(owner.email, PW).token)
    assert user.must_set_up_two_factor is True


def test_owner_is_absent_from_a_company_users_page(world, owner):
    emails = [r['email'] for r in users.list_users(world.admin_a)]
    assert owner.email not in emails


def test_owner_role_cannot_be_granted_through_the_app(world):
    # The owner role is not in auth.ROLES, so the create-user serializer rejects it.
    with pytest.raises(Exception):
        users.admin_create_user(world.admin_a, {'email': 'x@alpha.test', 'name': 'X', 'password': PW, 'roles': ['owner']})


def test_admin_cannot_reset_an_owner_account(world, owner):
    # Company-scoped admin tools cannot see the owner, and the explicit guard answers "not found" so it is not revealed.
    with pytest.raises(NotFoundError):
        recovery.admin_reset_password(world.admin_a, str(owner.id), method='temporary', reason='x', base='https://h.test')
    with pytest.raises(NotFoundError):
        auth.admin_reset_two_factor(world.admin_a, str(owner.id), 'x')


def test_seed_owner_creates_and_refuses_to_elevate_an_existing_account(world):
    from django.core.management import call_command
    from io import StringIO

    out = StringIO()
    call_command('seed_owner', '--email', 'kaustuv@corevalley.test', '--password', PW, stdout=out)
    user = auth.resolve_session(auth.login('kaustuv@corevalley.test', PW).token)
    assert auth.is_owner(user.roles) and set(user.company_ids) == {str(world.alpha.id), str(world.beta.id), str(world.gamma.id)}
    # An existing non-owner account (a real employee's sign-in) is never turned into an owner.
    with pytest.raises(Exception):
        call_command('seed_owner', '--email', world.admin_a.email, '--password', PW, stdout=StringIO())
