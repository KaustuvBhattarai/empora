"""
The company-wide change log (docs/rigo-parity/10-admin.md AD-8): sign-ins and accounts, employee records and settings,
each audit row carrying the company, address and device of the request it was written in.
"""
import csv
import io
import json

import pytest
from django.db import transaction
from django.test import Client

from empora.core import audit_context
from empora.core.audit import audit
from empora.core.audit_chain import verify_chain
from empora.db.models import AuditContext, EmployeeFieldHistory
from tests.support.sql import rows
from tests.web.factories import PW, make_company, make_employee, make_user, sign_in

J = 'application/json'
PHONE = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36'


@pytest.fixture
def world(db):
    class W:
        pass
    w = W()
    w.acme = make_company('ACME', 'Acme Pvt. Ltd.')
    w.beta = make_company('BETA', 'Beta Pvt. Ltd.')
    w.hr = make_user(w.acme, roles=('hr',), employee=make_employee(w.acme))
    w.admin = make_user(w.acme, roles=('admin',), employee=make_employee(w.acme))
    w.sita = make_employee(w.acme, name='Sita Sharma', code='E100')
    w.sita_user = make_user(w.acme, roles=('employee',), employee=w.sita)
    w.leave = make_user(w.acme, roles=('attendance_admin',), employee=make_employee(w.acme))
    w.beta_hr = make_user(w.beta, roles=('hr',), employee=make_employee(w.beta))
    w.beta_emp = make_employee(w.beta, name='Bina Beta')
    return w


def _login(email, ua=PHONE, ip='203.0.113.7') -> Client:
    c = Client(HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
    r = c.post('/api/v1/auth/login', json.dumps({'email': email, 'password': PW}), content_type=J)
    assert r.status_code == 200, r.content
    return c


def _changes(c, **q):
    r = c.get('/api/v1/audit/changes', q)
    assert r.status_code == 200, r.content
    return r.json()


def test_a_sign_in_carries_the_company_address_and_device(world):
    _login(world.sita_user.email)
    (row,) = rows("SELECT a.action, c.company_id::text AS company, c.ip, c.user_agent, c.channel FROM audit_log a "
                  "JOIN audit_context c ON c.audit_id = a.id WHERE a.action = 'login' AND a.row_id = %s", [world.sita_user.id])
    assert row == {'action': 'login', 'company': str(world.acme.id), 'ip': '203.0.113.7', 'user_agent': PHONE,
                   'channel': 'web'}
    hr = _login(world.hr.email, ua='Mozilla/5.0 (Windows NT 10.0) Chrome/131.0', ip='198.51.100.2')
    got = _changes(hr, stream='signins')
    sita = next(r for r in got['rows'] if r['subjectId'] == world.sita_user.id and r['action'] == 'login')
    assert (sita['subject'], sita['ip'], sita['device'], sita['sectionLabel']) == (
        world.sita_user.name, '203.0.113.7', 'Chrome on Android', 'Signed in')


def test_outside_a_request_no_context_is_written_and_the_chain_still_verifies(world):
    with transaction.atomic():
        n = audit('update', 'company_setting', actor_id=world.admin.id, row_id='leave.policy', after={'x': 1})
    assert not AuditContext.objects.filter(audit_id=n).exists()
    _login(world.hr.email)
    assert AuditContext.objects.exists()
    assert verify_chain().ok


def test_a_settings_save_shows_under_settings_with_the_changed_keys(world):
    admin = _login(world.admin.email)
    r = admin.put('/api/v1/settings/company.profile', json.dumps({'nameEn': 'Acme Foods', 'address': 'Kathmandu'}),
                  content_type=J)
    assert r.status_code == 200, r.content
    got = _changes(admin, stream='settings')
    (row,) = [r for r in got['rows'] if r['section'] == 'company_setting']
    assert row['subject'] == 'company.profile' and row['changedBy'] == world.admin.name
    assert {c['field']: c['to'] for c in row['changes']}['nameEn'] == 'Acme Foods'
    assert row['ip'] == '203.0.113.7' and row['device'] == 'Chrome on Android'
    # Another company's HR does not see it.
    beta = _login(world.beta_hr.email)
    assert [r for r in _changes(beta, stream='settings')['rows'] if r['section'] == 'company_setting'] == []


def test_pay_leave_and_profile_changes_of_one_employee_appear_under_employee_records(world):
    eid = str(world.sita.id)
    with transaction.atomic(), audit_context.for_request(_FakeRequest(), str(world.acme.id)):
        audit('create', 'salary_assignment', actor_id=world.admin.id, row_id=eid,
              after={'from': '2026-07-17', 'structureVersionId': 'v1', 'baseAmounts': 'protected'})
        audit('adjust', 'leave_ledger', actor_id=world.hr.id, row_id='ledger-1',
              after={'employeeId': eid, 'leaveTypeId': 'annual', 'days': 2, 'reason': 'opening balance'})
    EmployeeFieldHistory.objects.create(company_id=world.acme.id, employee=world.sita, field='Work phone',
                                        old_value='9800000000', new_value='9811111111', source='hr_edit',
                                        changed_by_id=world.hr.id)
    # Someone of another company, edited at the same time, stays out.
    EmployeeFieldHistory.objects.create(company_id=world.beta.id, employee=world.beta_emp, field='Work phone',
                                        old_value=None, new_value='9822222222', source='hr_edit', changed_by_id=world.beta_hr.id)
    hr = _login(world.hr.email)
    got = _changes(hr, stream='records', employeeId=eid)
    by = {r['section']: r for r in got['rows']}
    assert set(by) == {'salary', 'leave', 'record'}
    assert all(r['subject'] == 'Sita Sharma' and r['subjectCode'] == 'E100' for r in got['rows'])
    assert by['record']['changes'] == [{'field': 'Work phone', 'from': '9800000000', 'to': '9811111111'}]
    assert by['record']['changedBy'] == world.hr.name
    assert {c['field']: c['to'] for c in by['leave']['changes']}['days'] == '2'
    assert {c['field']: c['to'] for c in by['salary']['changes']}['baseAmounts'] == '(protected)'
    assert by['salary']['changedBy'] == world.admin.name and by['salary']['ip'] == '192.0.2.1'
    every = _changes(hr, stream='records')
    assert {r['subject'] for r in every['rows']} == {'Sita Sharma'}
    only_leave = _changes(hr, stream='records', section='leave')
    assert [r['section'] for r in only_leave['rows']] == ['leave']


def test_the_csv_matches_the_filtered_rows_and_is_audited(world):
    with transaction.atomic():
        for i in range(3):
            EmployeeFieldHistory.objects.create(company_id=world.acme.id, employee=world.sita, field=f'Field {i}',
                                                old_value='a', new_value='b', source='hr_edit', changed_by_id=world.hr.id)
    hr = _login(world.hr.email)
    page = _changes(hr, stream='records', pageSize=2)
    assert len(page['rows']) == 2 and page['hasMore'] is True
    assert _changes(hr, stream='records', pageSize=2, page=2)['hasMore'] is False
    r = hr.get('/api/v1/audit/changes', {'stream': 'records', 'format': 'csv'})
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    lines = list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))
    assert sorted(x['Information'] for x in lines) == ['Field 0', 'Field 1', 'Field 2']
    assert rows("SELECT after->>'stream' AS s FROM audit_log WHERE action = 'export' AND table_name = 'audit_log'") == [
        {'s': 'records'}]


def test_people_without_hr_rights_are_refused(world):
    for user in (world.sita_user, world.leave):
        c = _login(user.email)
        for stream in ('signins', 'records', 'settings'):
            assert c.get('/api/v1/audit/changes', {'stream': stream}).status_code == 403
        assert c.get('/api/v1/audit/changes', {'stream': 'records', 'format': 'csv'}).status_code == 403
    assert Client().get('/api/v1/audit/changes', {'stream': 'signins'}).status_code == 401


def test_a_custom_role_change_shows_under_sign_ins_and_accounts_and_under_settings(world):
    from empora.core import custom_roles
    admin = _login(world.admin.email)
    r = admin.post('/api/v1/roles', json.dumps({'name': 'Payroll desk', 'rights': ['payroll']}), content_type=J)
    rid = r.json()['role']['id']
    admin.post(f'/api/v1/roles/{rid}/assign', json.dumps({'userIds': [world.sita_user.id]}), content_type=J)
    signins = _changes(admin, stream='signins', section='company_role_member')['rows']
    assert [(x['action'], x['subjectId']) for x in signins] == [('assign', world.sita_user.id)]
    settings_rows = _changes(admin, stream='settings', section='Roles')['rows']
    assert settings_rows[0]['subject'] == 'Payroll desk'
    assert custom_roles.list_roles(world.hr)['roles'][0]['holders'][0]['id'] == world.sita_user.id


class _FakeRequest:
    META = {'REMOTE_ADDR': '192.0.2.1'}
    headers = {'User-Agent': 'Mozilla/5.0 (Macintosh; Mac OS X 14) Safari/605.1'}


def test_pay_amounts_open_for_payroll_rights_and_values_read_as_pairs(world):
    """Protected pay amounts show as words for a viewer with payroll rights (the pay history's rule) and as
    "(protected)" elsewhere; nested values read as "field: value" pairs, never JSON."""
    from empora.changelog.service import _changes as shown
    from empora.payroll.salary_history import protect_amounts
    eid = str(world.sita.id)
    amounts = protect_amounts(eid, {'basic': '50000.00', 'allowance': '5000.00'})
    with transaction.atomic(), audit_context.for_request(_FakeRequest(), str(world.acme.id)):
        audit('create', 'salary_assignment', actor_id=world.admin.id, row_id=eid,
              before={'replaced': [{'from': '2026-03-15', 'to': None, 'baseAmounts': amounts}]},
              after={'from': '2026-07-17', 'baseAmounts': amounts})
    hr = _login(world.hr.email)
    row = next(r for r in _changes(hr, stream='records', employeeId=eid)['rows'] if r['section'] == 'salary')
    by = {c['field']: c for c in row['changes']}
    assert by['baseAmounts']['to'] == 'allowance: 5000.00, basic: 50000.00'
    assert by['replaced']['from'] == 'from: 2026-03-15, baseAmounts: allowance: 5000.00, basic: 50000.00'
    for c in row['changes']:
        text = (c['to'] or '') + (c['from'] or '')
        assert '{' not in text and 'protected' not in text
    hidden = shown(None, {'baseAmounts': amounts, 'note': {'a': 1, 'b': [1, 2]}})
    assert {c['field']: c['to'] for c in hidden} == {'baseAmounts': '(protected)', 'note': 'a: 1, b: 1; 2'}
