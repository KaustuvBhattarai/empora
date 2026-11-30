"""
Group accounts and account closure across companies (SEC-A-06, SEC-A-07).

- A company admin (Beta's) can no longer reset the two-step sign-in of, disable or re-role someone holding a group
  role whose home is their company; the attempt is audited and the group admins are told. The group admin still can.
- HR cannot close an administrator's or a group-role holder's account by giving their employee record an exit date,
  and the last administrator who can sign in is never closed.
"""
from __future__ import annotations

import json

from django.test import Client

from empora.core.clock import npt_today
from empora.db.models import AppUser, Employee
from tests.support.sql import one, rows
from tests.web.factories import make_employee, make_user, set_safeguards


def call(token, method, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if method == 'get':
        r = c.get('/api/v1' + path, body or {}, **kw)
    else:
        r = getattr(c, method)('/api/v1' + path, json.dumps(body or {}), content_type='application/json', **kw)
    try:
        r.body = r.json()
    except ValueError:
        r.body = {}
    return r


def test_a_company_admin_cannot_reset_disable_or_rerole_a_group_role_holder(world):
    w = world
    tok_b, _ = w.session(w.admin_b)            # Beta's own admin, not a group admin
    ghr = str(w.ghr.id)                        # home account in Beta, group HR across the group
    r = call(tok_b, 'post', f'/auth/users/{ghr}/2fa/reset', {'reason': 'lost phone'})
    assert r.status_code == 403 and 'only a group administrator can reset their two-step sign-in' in r.body['error']
    r = call(tok_b, 'patch', f'/auth/users/{ghr}', {'status': 'disabled'})
    assert r.status_code == 403 and 'only a group administrator can change their account' in r.body['error']
    assert call(tok_b, 'patch', f'/auth/users/{ghr}', {'roles': ['employee', 'manager']}).status_code == 403
    assert AppUser.objects.get(pk=ghr).status == 'active'
    refused = rows("SELECT actor_id, after FROM audit_log WHERE action = 'refused' AND row_id = %s ORDER BY id", [ghr])
    assert [r['after']['attempt'] for r in refused] == ['reset their two-step sign-in', 'change their account', 'change their account']
    told = rows("SELECT user_id FROM notification_outbox WHERE template = 'security.group_account_protected'")
    assert {str(t['user_id']) for t in told} == {str(w.admin_a.id)}     # the group admin
    # The group admin, working in Beta, still can.
    tok_a, _ = w.session(w.admin_a, w.beta)
    assert call(tok_a, 'post', f'/auth/users/{ghr}/2fa/reset', {'reason': 'lost phone'}).status_code == 200
    # Beta's admin still resets a plain account of Beta.
    plain = make_user(w.beta, roles=['employee'], employee=make_employee(w.beta), email='plain@beta.test')
    assert call(tok_b, 'post', f'/auth/users/{plain.id}/2fa/reset', {'reason': 'lost phone'}).status_code == 200


def test_hr_cannot_close_an_admin_or_group_account_with_an_exit_date(world):
    w = world
    set_safeguards(w.beta, maker_checker=False)   # the exit applies at once, without the second-approval rule
    hr = make_user(w.beta, roles=['hr'], employee=make_employee(w.beta), email='hr@beta.test')
    tok_hr, _ = w.session(hr)
    today = npt_today().isoformat()
    admin_emp = str(w.admin_b.employee_id)
    # (The employee form no longer sets exit dates: exits and career separations are the ways in.)
    sep = {'kind': 'separation', 'effectiveDate': today, 'details': {'separationType': 'termination'}}
    r = call(tok_hr, 'post', f'/people/{admin_emp}/career', sep)
    assert r.status_code == 403 and "only an administrator can set an exit date that closes it" in r.body['error']
    r = call(tok_hr, 'post', '/lifecycle/exits', {'employeeId': admin_emp, 'kind': 'termination', 'lastWorkingDay': today})
    assert r.status_code == 403
    ghr_emp = str(w.ghr.employee_id)
    r = call(tok_hr, 'post', '/lifecycle/exits', {'employeeId': ghr_emp, 'kind': 'termination', 'lastWorkingDay': today})
    assert r.status_code == 403 and 'only a group administrator' in r.body['error']
    assert Employee.objects.filter(pk__in=[admin_emp, ghr_emp], exit_date__isnull=True).count() == 2
    # Another admin may close Beta's admin while an administrator remains (the group admin works in Beta too).
    second = make_user(w.beta, roles=['admin'], employee=make_employee(w.beta), email='admin2@beta.test')
    tok_2, _ = w.session(second)
    r = call(tok_2, 'post', '/lifecycle/exits', {'employeeId': admin_emp, 'kind': 'termination', 'lastWorkingDay': today})
    assert r.status_code == 201


def test_the_last_administrator_who_can_sign_in_is_never_closed(world):
    w = world                                  # Gamma: no group, so its own administrators are all there is
    tok_c, _ = w.session(w.admin_c)
    hr1, hr2 = (make_user(w.gamma, roles=['hr'], employee=make_employee(w.gamma), email=f'hr{i}@gamma.test') for i in (1, 2))
    r = call(tok_c, 'post', '/lifecycle/exits/resign', {'proposedLastWorkingDay': '2026-12-31', 'reason': 'Moving abroad'})
    assert r.status_code == 201
    inst = str(one("SELECT id FROM workflow_instance WHERE object_type = 'resignation' AND object_id = %s", [r.body['id']])['id'])

    def approve(user):
        return call(w.session(user)[0], 'post', f'/workflow/{inst}/approve', {})

    assert approve(hr1).body['state'] == 'pending'          # manager step (no manager: HR), then HR's own step
    r = approve(hr2)
    assert r.status_code == 400 and 'is the last administrator who can sign in; add another administrator first' in r.body['error']
    assert Employee.objects.get(pk=w.admin_c.employee_id).exit_date is None
    # With another administrator the resignation goes through.
    make_user(w.gamma, roles=['admin'], employee=make_employee(w.gamma), email='admin2@gamma.test')
    assert approve(hr2).body['state'] == 'approved'
    assert Employee.objects.get(pk=w.admin_c.employee_id).exit_date.isoformat() == '2026-12-31'
