"""
Four-eyes safeguards (SEC-A-03, SEC-A-04, SEC-C-03, SEC-A-27 note 4).

- Both switches start on, and only an administrator changes them; switching one off needs a reason that is audited and
  sent to the other administrators. HR used to be able to switch them (and the two-step sign-in policy) itself.
- With maker-checker on, bank details (code and branch too), job and status changes on the employee form, new salaries
  and pay- or status-affecting career events wait for a second HR user; the employee is told when their bank details
  change; a change nobody else could approve is refused with what to do.
- With the separate approver on, nobody who prepared a pay run approves it (it used to check only the reviewer).
"""
from __future__ import annotations

import json
from datetime import date

from django.test import Client

from hajiri.core.clock import npt_today
from hajiri.core.audit import audit
from hajiri.db.models import CareerEvent, Employee, PayrollPeriod, PayrollRun, SalaryAssignment
from tests.support.sql import one, rows
from tests.web.factories import set_safeguards

API = '/api/v1'


def call(method, login, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {login.token}'}
    if method == 'get':
        r = c.get(API + path, body or {}, **kw)
    else:
        r = getattr(c, method)(API + path, json.dumps(body or {}), content_type='application/json', **kw)
    try:
        r.body = r.json()
    except ValueError:
        r.body = {}
    return r


def outbox(template, user_id=None):
    sql = 'SELECT user_id, channel, body FROM notification_outbox WHERE template = %s'
    params = [template]
    if user_id:
        sql += ' AND user_id = %s'
        params.append(user_id)
    return rows(sql, params)


# ---------------------------------------------------------------- defaults and who may switch them

def test_new_companies_and_unsaved_settings_have_both_safeguards_on(db):
    from hajiri.company_settings.seed import create_company
    from hajiri.payroll.runs import payroll_policy
    from hajiri.people.service import people_policy
    seeded = create_company('FOUREYES', 'Four Eyes Pvt. Ltd.')
    assert people_policy(seeded['id'])['makerChecker'] is True
    assert payroll_policy(seeded['id'])['separateApprover'] is True
    bare = one("INSERT INTO company (code, name_en) VALUES ('BARE', 'Bare') RETURNING id")['id']
    assert people_policy(str(bare))['makerChecker'] is True
    assert payroll_policy(str(bare))['separateApprover'] is True


def test_only_an_admin_switches_a_safeguard_and_switching_off_needs_a_reason(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True, separate_approver=True)
    hr, admin, admin2 = login_as(['hr']), login_as(['admin']), login_as(['admin'])
    stored = call('get', hr, '/settings').body['settings']
    payroll = next(s['value'] for s in stored if s['key'] == 'payroll.policy')

    r = call('put', hr, '/settings/payroll.policy', {**payroll, 'separateApprover': False})
    assert r.status_code == 403 and "only an administrator can change 'A different HR user approves pay runs'" in r.body['error']
    assert call('put', hr, '/settings/payroll.policy', {**payroll, 'payDay': 20}).status_code == 200   # other fields stay HR's
    assert call('put', hr, '/people/policy', {'makerChecker': False}).status_code == 403
    assert call('put', hr, '/settings/security.policy', {'require2faRoles': ['hr']}).status_code == 403
    assert one("SELECT value FROM company_setting WHERE company_id = %s AND key = 'people.policy'", [demo['company_id']])['value'] == \
        {'makerChecker': True}

    no_reason = call('put', admin, '/settings/payroll.policy', {**payroll, 'separateApprover': False})
    assert no_reason.status_code == 400 and 'give a reason of at least 10 characters' in no_reason.body['error']
    ok = call('put', admin, '/settings/payroll.policy', {**payroll, 'separateApprover': False, 'reason': 'Only one HR user until March'})
    assert ok.status_code == 200 and 'reason' not in ok.body['value'] and ok.body['value']['separateApprover'] is False
    entry = one("""SELECT after FROM audit_log WHERE table_name = 'company_setting' AND row_id = 'payroll.policy'
                   ORDER BY id DESC LIMIT 1""")['after']
    assert entry['_safeguards']['reason'] == 'Only one HR user until March'
    assert [str(n['user_id']) for n in outbox('settings.safeguard_changed')] == [admin2.user_id]   # not the actor, not HR
    assert 'Only one HR user until March' in outbox('settings.safeguard_changed')[0]['body']

    assert call('put', admin, '/people/policy', {'makerChecker': False}).status_code == 400
    assert call('put', admin, '/people/policy', {'makerChecker': False, 'reason': 'Second HR user is on leave'}).status_code == 200
    assert call('put', admin, '/people/policy', {'makerChecker': True}).status_code == 200   # switching on needs no reason
    assert call('put', admin, '/settings/security.policy', {'require2faRoles': ['manager', 'employee']}).status_code == 200
    dropped = call('put', admin, '/settings/security.policy', {'require2faRoles': ['manager']})
    assert dropped.status_code == 400 and 'Two-step sign-in requirement for employee' in dropped.body['error']
    assert call('put', admin, '/settings/security.policy', {'require2faRoles': ['manager'], 'reason': 'Shop floor has no phones'}).status_code == 200


# ---------------------------------------------------------------- separate payroll approver

def _reviewed_run(demo, *, created_by, reviewed_by):
    period = PayrollPeriod.objects.create(company_id=demo['company_id'], bs_year=2083, bs_month=7, start_ad=date(2026, 10, 18),
                                          end_ad=date(2026, 11, 16), days=30)
    run = PayrollRun.objects.create(company_id=demo['company_id'], period=period, status='reviewed', maker_id=reviewed_by)
    audit('create', 'payroll_run', actor_id=created_by, row_id=str(run.pk))
    audit('compute', 'payroll_run', actor_id=created_by, row_id=str(run.pk))
    audit('review', 'payroll_run', actor_id=reviewed_by, row_id=str(run.pk))
    return str(run.pk)


def test_nobody_who_prepared_a_pay_run_approves_it(demo, login_as):
    set_safeguards(demo['company_id'], separate_approver=True)
    a, b, c = login_as(['hr']), login_as(['hr']), login_as(['hr'])
    run = _reviewed_run(demo, created_by=a.user_id, reviewed_by=b.user_id)
    # A created and calculated it; only the reviewer B used to be kept out.
    r = call('post', a, f'/payroll/runs/{run}/approve')
    assert r.status_code == 403 and 'you created, calculated, reviewed or added inputs to it' in r.body['error']
    assert call('post', b, f'/payroll/runs/{run}/approve').status_code == 403
    assert call('post', c, f'/payroll/runs/{run}/approve').status_code == 200
    done = one('SELECT status, checker_id FROM payroll_run WHERE id = %s', [run])
    assert done['status'] == 'approved' and str(done['checker_id']) == c.user_id


def test_a_lone_hr_user_is_told_how_to_get_a_pay_run_approved(demo, login_as):
    set_safeguards(demo['company_id'], separate_approver=True)
    a = login_as(['hr'])
    run = _reviewed_run(demo, created_by=a.user_id, reviewed_by=a.user_id)
    r = call('post', a, f'/payroll/runs/{run}/approve')
    assert r.status_code == 409
    assert 'nobody else can approve this pay run' in r.body['error'] and "'A different HR user approves'" in r.body['error']


# ---------------------------------------------------------------- maker-checker: bank, employee form, salary, career

def test_bank_details_and_job_fields_on_the_employee_form_need_a_second_hr_user(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True)
    hr, _other = login_as(['hr']), login_as(['hr'])
    sita = demo['sita']
    Employee.objects.filter(pk=sita).update(grade='G3', designation='Officer', bank_code='NMB', bank_branch='7')
    current = call('get', hr, f'/employees/{sita}').body['employee']
    for change in ({'bankCode': 'NABIL'}, {'bankBranch': 'Pokhara'}, {'grade': 'G7'}, {'designation': 'Manager'},
                   {'exitDate': npt_today().isoformat()}):
        r = call('patch', hr, f'/employees/{sita}', change)
        assert r.status_code == 409, change
    assert 'second HR approval' in r.body['error']
    # Unchanged values sent back by the form are fine, and so are fields outside the safeguard.
    same = call('patch', hr, f'/employees/{sita}', {'grade': current['grade'], 'designation': current['designation'], 'bankCode': 'NMB',
                                                     'phone': '9800000001'})
    assert same.status_code == 200, same.body
    assert Employee.objects.filter(pk=sita, exit_date__isnull=True, bank_code=current['bank_code']).exists()


def test_the_employee_is_told_when_their_bank_details_change(demo, login_as):
    sita_login = login_as(['employee'], demo['sita'])
    hr = login_as(['hr'])
    r = call('put', hr, f"/people/{demo['sita']}/profile/bank", {'bankCode': 'NABIL', 'bankBranch': 'Kathmandu', 'bankAccount': '0101010101'})
    assert r.status_code == 200 and r.body['pending'] is False
    sent = outbox('people.bank_changed', sita_login.user_id)
    assert sorted(n['channel'] for n in sent) == ['email', 'in_app']


def test_a_change_nobody_else_could_approve_is_refused_with_what_to_do(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True)
    hr = login_as(['hr'])
    r = call('put', hr, f"/people/{demo['sita']}/profile/bank", {'bankCode': 'NABIL', 'bankBranch': 'Kathmandu', 'bankAccount': '0101010101'})
    assert r.status_code == 409 and 'nobody else can approve this change' in r.body['error']
    assert "'Second HR approval for bank, ID, salary and job changes'" in r.body['error']


def test_a_new_salary_waits_for_a_second_hr_user_and_stays_hidden_from_the_employee(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True)
    maker, checker = login_as(['hr']), login_as(['hr'])
    sita_login = login_as(['employee'], demo['sita'])
    std = call('get', maker, '/payroll/structures').body['structures'][0]['versions'][0]['id']
    r = call('post', maker, '/payroll/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-07-17',
                                                     'baseAmounts': {'BASIC': '90000.00'}})
    assert r.status_code == 202 and r.body['pending'] is True
    assert not SalaryAssignment.objects.filter(employee_id=demo['sita']).exists()
    req = one("SELECT id, section, summary FROM profile_change_request WHERE id = %s", [r.body['requestId']])
    assert req['section'] == 'salary' and {'label': 'BASIC', 'field': 'BASIC', 'from': None, 'to': '90000.00'} in req['summary']['changes']
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [req['id']])['id']
    # The employee neither lists nor opens it; the maker cannot approve it.
    assert call('get', sita_login, '/people/me/change-requests').body['requests'] == []
    assert call('get', sita_login, f'/workflow/{inst}').status_code == 404
    assert call('post', sita_login, f"/people/me/change-requests/{req['id']}/cancel").status_code == 404
    assert call('post', maker, f'/workflow/{inst}/approve').status_code == 403
    assert call('post', checker, f'/workflow/{inst}/approve').status_code == 200
    a = SalaryAssignment.objects.get(employee_id=demo['sita'])
    assert str(a.created_by_id) == checker.user_id and a.base_amounts == {'BASIC': '90000.00'}
    trail = one("SELECT after FROM audit_log WHERE table_name = 'salary_assignment' ORDER BY id DESC LIMIT 1")['after']
    # The amounts are kept encrypted (SEC-C-04), never in clear.
    assert trail['requestedBy'] == maker.user_id and set(trail['baseAmounts']) == {'protected'} and '90000' not in json.dumps(trail)


def test_career_events_with_a_pay_or_status_effect_wait_for_a_second_hr_user(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True)
    maker, checker = login_as(['hr']), login_as(['hr'])
    today = npt_today().isoformat()
    r = call('post', maker, f"/people/{demo['sita']}/career", {'kind': 'grade_change', 'effectiveDate': today, 'details': {'grade': 'G9'}})
    assert r.status_code == 202 and r.body['pending'] is True
    assert not CareerEvent.objects.filter(employee_id=demo['sita'], kind='grade_change').exists()
    # Each kind of HR action has its own request type, so a company can give it its own chain.
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'grade_change' AND object_id = %s", [r.body['requestId']])['id']
    assert call('post', checker, f'/workflow/{inst}/approve').status_code == 200
    ev = CareerEvent.objects.get(employee_id=demo['sita'], kind='grade_change')
    assert ev.status == 'applied' and str(ev.created_by_id) == checker.user_id
    assert Employee.objects.get(pk=demo['sita']).grade == 'G9'
    # A manager change decides who approves the person's requests: it waits for a second HR user too (audit 04 §1).
    other = call('post', maker, f"/people/{demo['sita']}/career", {'kind': 'manager_change', 'effectiveDate': today,
                                                                   'details': {'managerId': demo['ram']}})
    assert other.status_code == 202 and other.body['pending'] is True
    assert one("SELECT 1 AS x FROM workflow_instance WHERE object_type = 'manager_change' AND object_id = %s", [other.body['requestId']])


def test_the_employee_cannot_cancel_a_bank_change_hr_raised_about_them(demo, login_as):
    set_safeguards(demo['company_id'], maker_checker=True)
    maker, _checker = login_as(['hr']), login_as(['hr'])
    sita_login = login_as(['employee'], demo['sita'])
    r = call('put', maker, f"/people/{demo['sita']}/profile/bank", {'bankCode': 'NABIL', 'bankBranch': 'Kathmandu', 'bankAccount': '0101010101'})
    assert r.status_code == 202 and r.body['pending'] is True
    rid = r.body['request']['id']
    refused = call('post', sita_login, f'/people/me/change-requests/{rid}/cancel')
    assert refused.status_code == 403 and 'ask HR to withdraw it' in refused.body['error']
    assert one('SELECT status FROM profile_change_request WHERE id = %s', [rid])['status'] == 'pending'
    assert call('post', maker, f'/people/me/change-requests/{rid}/cancel').status_code in (200, 204)
