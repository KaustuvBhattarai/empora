"""AD-7: accounts made from employee records. Pending accounts nobody can sign in to, invitations only when HR presses
Invite (a set-password link by e-mail, or a sign-in PIN shown once), sign-in by mobile number, the leaver job that
disables the account and frees its login, and login changes. Each company sees and acts on its own accounts only,
nobody gains a role, and no password, PIN or link reaches the logs or the audit trail."""
from __future__ import annotations

import json
import logging
import re
from datetime import timedelta

import pytest
from django.core import mail as outbox
from django.test import Client

from empora.core import auth, custom_roles, recovery, users
from empora.core.clock import npt_today
from empora.core.crypto import hash_password
from empora.core.errors import BadRequestError, UnauthorizedError
from empora.core.provisioning import close_leavers
from empora.db.models import AppUser, AuditLog, PasswordResetToken, SignInPin
from tests.web.factories import PW, make_company, make_employee, make_user, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
USERS = '/api/v1/auth/users'
CODE = '/api/v1/auth/login/code'
NEW_PW = 'tea-garden-monsoon-1979'


def post(c, url, body):
    return c.post(url, json.dumps(body), content_type=J)


def patch(c, url, body):
    return c.patch(url, json.dumps(body), content_type=J)


def code_sign_in(code, secret, company=None):
    body = {'employeeCode': code, 'secret': secret, **({'companyCode': company} if company else {})}
    return Client().post(CODE, json.dumps(body), content_type=J)


def can_sign_in(email, password) -> bool:
    try:
        return bool(auth.login(email, password).token)
    except UnauthorizedError:
        return False


def audit_text(row_id=None) -> str:
    qs = AuditLog.objects.all() if row_id is None else AuditLog.objects.filter(row_id=str(row_id))
    return json.dumps([[r.action, r.before, r.after] for r in qs.order_by('id')], default=str)


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))


@pytest.fixture
def admin(co):
    return signed_in_client(co, roles=('admin',))


@pytest.fixture
def staff(co):
    return [make_employee(co, code='W001', name='Asha Gurung', email='asha@plantco.com.np', work_mobile='+977 984-1234567'),
            make_employee(co, code='W002', name='Bikash Rai'),
            make_employee(co, code='W003', name='Chandra KC', email='chandra@example.com')]


@pytest.fixture
def mail_on(settings):
    settings.SMTP_URL = 'smtp://mail.invalid:587'
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.PUBLIC_URL = 'https://hr.plant.test'


@pytest.fixture
def mail_off(settings):
    settings.SMTP_URL = ''


def create(c, employees, **extra):
    r = post(c, f'{USERS}/bulk', {'employeeIds': [str(e.id) for e in employees], **extra})
    assert r.status_code == 201, r.content
    return r.json()


def test_create_accounts_gives_pending_employees_who_cannot_sign_in_and_invites_nobody(hr, staff, mail_on):
    c, _ = hr
    cands = c.get(f'{USERS}/candidates').json()
    by_code = {e['empCode']: e for e in cands['employees']}
    assert {'W001', 'W002', 'W003'} <= set(by_code)
    assert by_code['W001']['login'] == 'asha@plantco.com.np' and by_code['W001']['canReceiveMail']
    # No work e-mail, or one that never receives mail: a placeholder login for code or phone sign-in.
    assert by_code['W002']['login'] == 'w002.plant@staff.invalid' and not by_code['W002']['canReceiveMail']
    assert by_code['W003']['login'].endswith('@staff.invalid')

    out = create(c, staff, roles=['admin'], status='active')
    assert len(out['created']) == 3 and out['skipped'] == []
    rows = AppUser.objects.filter(employee__in=staff)
    assert {(u.status, tuple(u.roles)) for u in rows} == {('pending', ('employee',))}
    assert outbox.outbox == []
    assert not PasswordResetToken.objects.filter(user__in=rows).exists()
    assert not SignInPin.objects.filter(user__in=rows).exists()
    for u in rows:
        assert not can_sign_in(u.email, PW)
        assert not can_sign_in(u.email, '')
    assert code_sign_in('W001', PW).status_code == 401
    # Done once: a second run skips them, and they are no longer candidates.
    again = create(c, staff)
    assert again['created'] == [] and {s['reason'] for s in again['skipped']} == {'already has an account, or has left'}
    assert not {'W001', 'W002', 'W003'} & {e['empCode'] for e in c.get(f'{USERS}/candidates').json()['employees']}


def test_the_chips_count_the_rows_they_show_and_the_filters_narrow_them(hr, staff, co):
    c, _ = hr
    create(c, staff[:2])
    d = make_user(co, employee=staff[2], email='chandra.work@plant.test')
    AppUser.objects.filter(pk=d.id).update(status='disabled')
    every = c.get(USERS).json()
    counts = every['counts']
    for status in ('active', 'pending', 'disabled'):
        shown = c.get(USERS, {'status': status}).json()['users']
        assert len(shown) == counts[status] and {u['status'] for u in shown} <= {status}
    assert counts['pending'] == 2 and counts['disabled'] == 1
    found = c.get(USERS, {'q': 'w001'}).json()
    assert [u['emp_code'] for u in found['users']] == ['W001'] and found['counts']['pending'] == 1
    row = found['users'][0]
    assert row['phone'] == '+977 984-1234567' and row['can_invite'] is True and row['password_changed_at'] is None
    hr_rows = c.get(USERS, {'role': 'hr'}).json()['users']
    assert hr_rows and all('hr' in u['roles'] for u in hr_rows)


def test_invite_by_e_mail_sends_one_link_each_and_the_link_sets_the_first_password(hr, staff, mail_on,
                                                                                    django_capture_on_commit_callbacks):
    from empora.core.mail import wait_for_background_mail
    c, _ = hr
    made = create(c, staff[:1])['created']
    uid = made[0]['userId']
    with django_capture_on_commit_callbacks(execute=True):
        r = post(c, f'{USERS}/invite', {'userIds': [uid], 'method': 'email'})
    wait_for_background_mail()
    assert r.status_code == 200 and r['Cache-Control'] == 'private, no-store'
    assert [i['userId'] for i in r.json()['invited']] == [uid] and 'pins' not in r.json()
    assert [m.to for m in outbox.outbox] == [['asha@plantco.com.np']]
    token = re.search(r'#token=([\w-]+)', outbox.outbox[0].body).group(1)
    assert token not in r.content.decode()
    assert recovery.check_link(token)['invitation'] is True
    recovery.reset_with_link(token, NEW_PW)
    u = AppUser.objects.get(pk=uid)
    assert u.status == 'active' and u.invited_at and u.password_changed_at
    assert can_sign_in('asha@plantco.com.np', NEW_PW)
    # Used: inviting again is refused (a password reset is the way now).
    again = post(c, f'{USERS}/invite', {'userIds': [uid], 'method': 'email'}).json()
    assert again['invited'] == [] and again['refused'][0]['reason'].startswith('already active')
    for secret in (token, NEW_PW):
        assert secret not in audit_text()


def test_without_mail_the_pins_are_shown_once_and_sign_in_by_code_or_mobile(hr, staff, mail_off, caplog):
    c, _ = hr
    made = create(c, staff[:2])['created']
    ids = [m['userId'] for m in made]
    r = post(c, f'{USERS}/invite', {'userIds': ids, 'method': 'email'})
    assert r.status_code == 400 and AppUser.objects.filter(pk__in=ids, status='pending').count() == 2
    with caplog.at_level(logging.DEBUG):
        r = post(c, f'{USERS}/invite', {'userIds': ids, 'method': 'phone'})
    assert r.status_code == 200 and r['Cache-Control'] == 'private, no-store'
    pins = {p['empCode']: p['pin'] for p in r.json()['pins']}
    assert set(pins) == {'W001', 'W002'} and all(re.fullmatch(r'\d{6}', p) for p in pins.values())
    for pin in pins.values():
        assert pin not in caplog.text and pin not in audit_text()
        assert not SignInPin.objects.filter(pin_hash__contains=pin).exists()
    # Nowhere to read them again.
    assert not any(p in c.get(USERS).content.decode() for p in pins.values())
    assert code_sign_in('W002', pins['W002']).status_code == 200
    # Asha signs in with her mobile number, typed any way.
    assert code_sign_in('9841234567', pins['W001']).status_code == 200
    # Signed in: a new invitation is refused.
    again = post(c, f'{USERS}/invite', {'userIds': ids, 'method': 'phone'}).json()
    assert again.get('pins') == [] and len(again['refused']) == 2


def test_a_mobile_number_held_by_two_people_signs_in_nobody(hr, co, mail_off):
    c, _ = hr
    a = make_employee(co, code='M1', work_mobile='9800000001')
    b = make_employee(co, code='M2', phone='+977-9800000001')
    made = create(c, [a, b])['created']
    pins = post(c, f'{USERS}/invite', {'userIds': [m['userId'] for m in made], 'method': 'phone'}).json()['pins']
    for p in pins:
        assert code_sign_in('9800000001', p['pin']).status_code == 401
        assert code_sign_in(p['empCode'], p['pin']).status_code == 200


def test_one_company_never_sees_or_acts_on_anothers_accounts(hr, staff, mail_off):
    c, _ = hr
    mine = create(c, staff[:1])['created'][0]
    other = make_company('OTHER', 'Other Pvt. Ltd.')
    oc, _ = signed_in_client(other, roles=('hr',))
    oa, _ = signed_in_client(other, roles=('admin',))
    theirs = make_employee(other, code='X001', name='Other Person')
    assert 'W001' not in {e['empCode'] for e in oc.get(f'{USERS}/candidates').json()['employees']}
    assert 'X001' not in {e['empCode'] for e in c.get(f'{USERS}/candidates').json()['employees']}
    # Creating accounts for another company's employees: not found.
    out = create(oc, staff)
    assert out['created'] == [] and {s['reason'] for s in out['skipped']} == {'employee not found'}
    # Inviting another company's account: not found, and it stays pending.
    r = post(oc, f'{USERS}/invite', {'userIds': [mine['userId']], 'method': 'phone'}).json()
    assert r['pins'] == [] and r['refused'] == [{'userId': mine['userId'], 'reason': 'user not found'}]
    assert AppUser.objects.get(pk=mine['userId']).status == 'pending'
    assert patch(oa, f"{USERS}/{mine['userId']}", {'email': 'stolen@other.test'}).status_code == 404
    assert mine['userId'] not in oc.get(USERS).content.decode()
    assert str(theirs.id) not in c.get(USERS).content.decode()


def test_nobody_gains_a_role_they_were_not_given(hr, admin, staff, co, mail_off):
    c, hr_user = hr
    ac, _ = admin
    made = create(c, staff[:1], roles=['admin', 'hr'])['created'][0]
    assert AppUser.objects.get(pk=made['userId']).roles == ['employee']
    # A pending account is made active only by an invitation, and HR does not change roles.
    assert patch(ac, f"{USERS}/{made['userId']}", {'status': 'active'}).status_code == 400
    assert patch(c, f"{USERS}/{made['userId']}", {'roles': ['admin']}).status_code == 403
    # HR cannot take over an account with more rights by inviting it: refused and audited.
    boss = make_user(co, roles=('admin',), employee=make_employee(co, code='B001'), email='boss@plant.test')
    AppUser.objects.filter(pk=boss.id).update(status='pending')
    r = post(c, f'{USERS}/invite', {'userIds': [boss.id], 'method': 'phone'}).json()
    assert r['pins'] == [] and 'administrator' in r['refused'][0]['reason']
    assert AppUser.objects.get(pk=boss.id).status == 'pending'
    assert AuditLog.objects.filter(action='refused', row_id=str(boss.id)).exists()
    # Nobody invites themselves.
    assert post(c, f'{USERS}/invite', {'userIds': [hr_user.id], 'method': 'phone'}).json()['pins'] == []
    # An employee cannot use any of it.
    ec, _ = signed_in_client(co, roles=('employee',))
    assert ec.get(f'{USERS}/candidates').status_code == 403
    assert post(ec, f'{USERS}/bulk', {'employeeIds': [str(staff[1].id)]}).status_code == 403
    assert post(ec, f'{USERS}/invite', {'userIds': [made['userId']], 'method': 'phone'}).status_code == 403
    # The invitation leaves the roles as they were.
    post(c, f'{USERS}/invite', {'userIds': [made['userId']], 'method': 'phone'})
    assert AppUser.objects.get(pk=made['userId']).roles == ['employee']


def test_the_day_after_the_exit_date_the_account_is_disabled_and_its_login_freed(co):
    e = make_employee(co, code='L001', name='Leaving Soon')
    u = make_user(co, employee=e, email='leaving@plant.test')
    token = auth.login(u.email, PW).token
    today = npt_today()
    e.exit_date = today
    e.save(update_fields=['exit_date'])
    assert close_leavers(today)['accountsClosed'] == 0
    assert close_leavers(today + timedelta(days=1))['accountsClosed'] == 1
    row = AppUser.objects.get(pk=u.id)
    assert row.status == 'disabled' and row.email != 'leaving@plant.test' and row.email.endswith('.invalid')
    assert auth.resolve_session(token) is None
    entry = AuditLog.objects.get(action='close_leaver', row_id=str(u.id))
    assert entry.before['email'] == 'leaving@plant.test' and entry.after['status'] == 'disabled'
    # The login can be used again; the job does nothing twice.
    make_user(co, employee=make_employee(co), email='leaving@plant.test')
    assert close_leavers(today + timedelta(days=2))['accountsClosed'] == 0


def test_changing_a_login_is_audited_and_ends_the_persons_sessions(admin, hr, co):
    ac, _ = admin
    c, _ = hr
    u = make_user(co, employee=make_employee(co, code='C001'), email='old.login@plant.test')
    token = auth.login(u.email, PW).token
    assert patch(c, f'{USERS}/{u.id}', {'email': 'new.login@plant.test'}).status_code == 403
    make_user(co, email='taken@plant.test')
    assert patch(ac, f'{USERS}/{u.id}', {'email': 'TAKEN@plant.test'}).status_code == 409
    r = patch(ac, f'{USERS}/{u.id}', {'email': 'New.Login@plant.test'})
    assert r.status_code == 200 and r.json()['user']['email'] == 'new.login@plant.test'
    assert auth.resolve_session(token) is None
    entry = AuditLog.objects.get(action='change_login', row_id=str(u.id))
    assert (entry.before, entry.after) == ({'email': 'old.login@plant.test'}, {'email': 'new.login@plant.test'})
    assert can_sign_in('new.login@plant.test', PW) and not can_sign_in('old.login@plant.test', PW)


# ---------------------------------------------------------------- with custom roles (AD-10)

def _custom_admin_role(admin_user):
    return custom_roles.create_role(admin_user, {'name': 'Office admin', 'rights': ['administration']})


def test_a_pending_account_holding_a_custom_admin_role_still_cannot_sign_in_or_count_as_admin(admin, co):
    ac, admin_user = admin
    e = make_employee(co, code='P001', name='Pending Person')
    made = create(ac, [e])['created'][0]
    role = _custom_admin_role(admin_user)
    custom_roles.assign(admin_user, role['id'], {'userIds': [made['userId']]})
    # Even with a password somehow set, a pending account does not sign in and acts nowhere.
    AppUser.objects.filter(pk=made['userId']).update(password_hash=hash_password(PW))
    assert AppUser.objects.get(pk=made['userId']).status == 'pending'
    assert not can_sign_in(made['login'], PW)
    assert users.company_roles(str(co.id), made['userId']) is None
    assert users.custom_admins(str(co.id)) == 0
    assert users.admins_who_could_sign_in(str(co.id)) == 1


def test_the_admin_checks_count_administrators_by_custom_role(admin, co):
    ac, admin_user = admin
    bc, b = signed_in_client(co, roles=('employee',))
    role = _custom_admin_role(admin_user)
    custom_roles.assign(admin_user, role['id'], {'userIds': [b.id]})
    # The built-in administrator still cannot drop their own admin role.
    assert patch(ac, f'{USERS}/{admin_user.id}', {'roles': ['hr']}).status_code == 400
    # The administrator by custom role changes their built-in roles and stays an administrator.
    r = patch(bc, f'{USERS}/{b.id}', {'roles': ['employee', 'hr']})
    assert r.status_code == 200, r.content
    assert 'admin' in users.company_roles(str(co.id), b.id)
    # They count as the other administrator, so the built-in one can be disabled; then they are the last one.
    assert patch(bc, f'{USERS}/{admin_user.id}', {'status': 'disabled'}).status_code == 200
    assert users.admins_who_could_sign_in(str(co.id)) == 1
    b_now = auth.resolve_session(bc.cookies[auth.SESSION_COOKIE].value)
    with pytest.raises(BadRequestError):
        custom_roles.unassign(b_now, role['id'], {'userIds': [b.id]})


def test_the_leaver_job_closes_an_administrator_by_custom_role_and_the_grant_gives_nothing(admin, co):
    _ac, admin_user = admin
    e = make_employee(co, code='X001', name='Custom Admin')
    holder = make_user(co, employee=e, email='custom.admin@plant.test')
    role = _custom_admin_role(admin_user)
    custom_roles.assign(admin_user, role['id'], {'userIds': [holder.id]})
    assert users.custom_admins(str(co.id)) == 1
    today = npt_today()
    e.exit_date = today - timedelta(days=1)
    e.save(update_fields=['exit_date'])
    assert close_leavers(today)['accountsClosed'] == 1
    assert AppUser.objects.get(pk=holder.id).status == 'disabled'
    # The grant row stays (the role's history), but a disabled account holds nothing anywhere.
    assert users.company_roles(str(co.id), holder.id) is None
    assert users.custom_admins(str(co.id)) == 0
    assert not can_sign_in('custom.admin@plant.test', PW)


def test_retired_employees_without_a_login_are_left_alone_by_the_leaver_job(co):
    """Imported leavers (exited, exit date in the past) with no account: the first run touches no account at all."""
    past = npt_today() - timedelta(days=400)
    for n in range(3):
        make_employee(co, code=f'R00{n}', name=f'Retired {n}', status='exited', exit_date=past)
    desk = make_user(co, roles=('hr',), employee=make_employee(co, code='H001'), email='hr.desk@plant.test')
    before = AuditLog.objects.count()
    assert close_leavers() == {'accountsClosed': 0, 'membershipsClosed': 0}
    assert AppUser.objects.get(pk=desk.id).status == 'active' and AuditLog.objects.count() == before
