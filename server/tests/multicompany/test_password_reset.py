"""
Password resets by HR or an administrator across the companies of a group (docs/security/remediation/account-recovery.md):

- An account of another company (inside the group or not) that does not work in the actor's active company is "user
  not found".
- Someone holding a group role (group admin, group HR, group executive) is reset by a group administrator only; a
  company admin's or HR's attempt is refused, audited and the group administrators are told (as for SEC-A-06).
- An account with administrator, HR or specialist rights in ANY company needs an administrator of each of those
  companies: HR of one company cannot take over an account that is HR in another.
- HR resets a plain member of its company even when their home is another company of the group.
"""
from __future__ import annotations

import json

from django.test import Client

from empora.core import auth
from empora.db.models import CompanyMembership, GroupMember
from tests.support.sql import one, rows
from tests.web.factories import PW, make_employee, make_user


def reset(token, user, method='temporary'):
    r = Client().post(f'/api/v1/auth/users/{user.id}/password/reset',
                      json.dumps({'method': method, 'reason': 'came to the HR desk'}), content_type='application/json',
                      HTTP_AUTHORIZATION=f'Bearer {token}')
    r.body = r.json()
    return r


def still_signs_in(user) -> bool:
    try:
        return bool(auth.login(user.email, PW).token)
    except Exception:  # noqa: BLE001
        return False


def test_accounts_that_do_not_work_in_the_active_company_are_not_found(world):
    w = world
    tok_solo, _ = w.session(w.solo)                         # HR of Alpha
    outsider = make_user(w.gamma, roles=['employee'], employee=make_employee(w.gamma), email='worker@gamma.test')
    beta_only = make_user(w.beta, roles=['employee'], employee=make_employee(w.beta), email='worker@beta.test')
    for target in (outsider, beta_only, w.admin_c):
        r = reset(tok_solo, target)
        assert r.status_code == 404 and r.body == {'error': 'user not found'}, target.email
    tok_c, _ = w.session(w.admin_c)                         # Gamma's admin, outside the group
    assert reset(tok_c, w.solo).status_code == 404
    assert all(still_signs_in(p) for p in (outsider, beta_only, w.admin_c, w.solo))


def test_group_role_holders_are_reset_by_a_group_administrator_only(world):
    w = world
    tok_b, _ = w.session(w.admin_b)                         # Beta's admin, not a group admin
    r = reset(tok_b, w.ghr)                                 # home in Beta, group HR
    assert r.status_code == 403 and 'only a group administrator can reset their password' in r.body['error']
    deputy = make_user(w.beta, roles=['employee'], employee=make_employee(w.beta), email='deputy@beta.test')
    GroupMember.objects.create(user_id=deputy.id, group_id=w.alpha.group_id, roles=['group_admin'])
    assert reset(tok_b, deputy).status_code == 403          # a company admin never resets a group admin
    tok_solo, _ = w.session(w.solo)
    assert reset(tok_solo, w.gexec).status_code == 403      # HR never resets a group executive
    refused = rows("SELECT row_id, after FROM audit_log WHERE action = 'refused' ORDER BY id")
    assert [(r['row_id'], r['after']['attempt']) for r in refused] == [
        (str(w.ghr.id), 'reset their password'), (str(deputy.id), 'reset their password'), (str(w.gexec.id), 'reset their password')]
    told = {str(t['user_id']) for t in rows("SELECT user_id FROM notification_outbox WHERE template = 'security.group_account_protected'")}
    assert str(w.admin_a.id) in told
    assert all(still_signs_in(p) for p in (w.ghr, deputy, w.gexec))
    # The group admin, working in Beta, can.
    tok_a, _ = w.session(w.admin_a, w.beta)
    assert reset(tok_a, w.ghr).status_code == 200 and not still_signs_in(w.ghr)


def test_rights_in_another_company_need_an_administrator_there(world):
    w = world
    # Dipak is HR in Alpha (home) and only a manager in Beta: Beta's HR and Beta's admin cannot reset him.
    beta_hr = make_user(w.beta, roles=['hr'], employee=make_employee(w.beta), email='hr@beta.test')
    tok_hr, _ = w.session(beta_hr)
    tok_b, _ = w.session(w.admin_b)
    for tok in (tok_hr, tok_b):
        r = reset(tok, w.dual)
        assert r.status_code == 403 and 'only an administrator of each company' in r.body['error']
    assert still_signs_in(w.dual)
    listed = {u['email']: u['can_reset_password'] for u in Client().get(
        '/api/v1/auth/users', HTTP_AUTHORIZATION=f'Bearer {tok_hr}').json()['users']}
    assert listed[w.dual.email] is False
    # An administrator of both companies (the group admin, here working in Beta) can.
    tok_a, _ = w.session(w.admin_a, w.beta)
    assert reset(tok_a, w.dual, method='link').status_code == 200 and not still_signs_in(w.dual)


def test_hr_resets_a_member_of_its_company_who_is_staff_everywhere(world):
    w = world
    picker = make_user(w.beta, roles=['employee'], employee=make_employee(w.beta), email='picker@beta.test')
    CompanyMembership.objects.create(user_id=picker.id, company=w.alpha, roles=['employee'],
                                     employee=make_employee(w.alpha, name='Picker at Alpha'))
    tok_solo, solo = w.session(w.solo)
    listed = {u['email']: u['can_reset_password'] for u in Client().get(
        '/api/v1/auth/users', HTTP_AUTHORIZATION=f'Bearer {tok_solo}').json()['users']}
    assert listed[picker.email] is True and listed[w.admin_a.email] is False and listed[w.solo.email] is False
    r = reset(tok_solo, picker)
    assert r.status_code == 200
    assert auth.login(picker.email, r.body['temporaryPassword']).token
    entry = one("SELECT actor_id, after FROM audit_log WHERE action = 'password_reset' AND row_id = %s", [picker.id])
    assert str(entry['actor_id']) == solo.id and entry['after']['companyId'] == str(w.alpha.id)
    # A membership that was switched off in Alpha: Alpha's HR no longer resets that account.
    CompanyMembership.objects.filter(user_id=picker.id, company=w.alpha).update(status='disabled')
    assert reset(tok_solo, picker).status_code == 400


def test_sign_in_pins_follow_the_same_who_may_act_rules(world):
    """
    A sign-in PIN signs in to the same account (POST /api/v1/auth/login/code), so HR must not get one onto an account
    it could not reset: empora.workforce.shopfloor gives one only to accounts with the employee role alone in every
    company and no group role (employee_only), never to oneself. Group-role holders and staff of a sister company are
    refused, as they are for a password reset.
    """
    w = world
    beta_hr = make_user(w.beta, roles=['hr'], employee=make_employee(w.beta), email='hr@beta.test')
    tok, _ = w.session(beta_hr)

    def pin(employee_id):
        return Client().post(f'/api/v1/workforce/employees/{employee_id}/sign-in-pin', HTTP_AUTHORIZATION=f'Bearer {tok}')

    # An administrator of Alpha who is only an employee in Beta.
    staff = make_user(w.alpha, roles=['admin'], employee=make_employee(w.alpha), email='staff@alpha.test')
    at_beta = make_employee(w.beta, name='Staff at Beta')
    CompanyMembership.objects.create(user_id=staff.id, company=w.beta, roles=['employee'], employee=at_beta)
    # A group administrator whose home is Beta, with the employee role there.
    deputy_record = make_employee(w.beta)
    deputy = make_user(w.beta, roles=['employee'], employee=deputy_record, email='deputy@beta.test')
    GroupMember.objects.create(user_id=deputy.id, group_id=w.alpha.group_id, roles=['group_admin'])
    for employee_id in (at_beta.id, deputy_record.id):
        r = pin(employee_id)
        assert r.status_code == 400 and 'employee role alone' in r.json()['error'], r.content
    assert pin(beta_hr.employee_id).status_code == 403                      # not for oneself
    worker_record = make_employee(w.beta)
    make_user(w.beta, roles=['employee'], employee=worker_record, email='worker@beta.test')
    assert pin(worker_record.id).status_code == 200
    assert one("SELECT count(*)::int AS n FROM sign_in_pin")['n'] == 1
