"""PP-20: a donation the employee sends from My tax savings goes through the approvals engine (object type
'donation_entry'). With no flow set and none seeded it is HR's step; HR decides it in the inbox or on the register; the
employee hears the outcome and may withdraw it while it waits. HR's own entries are approved at once, with no approval."""
from __future__ import annotations

import json

from django.test import Client

from .helpers import Res, execute, get, one, patch, post, rows
from .test_payroll_exceptions import w  # noqa: F401  (the fixture)


def _me(tok, method, path='', body=None):
    c = Client()
    h = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    url = f'/api/v1/me/donations{path}'
    if method == 'post':
        return Res(c.post(url, json.dumps(body), content_type='application/json', **h))
    if method == 'delete':
        return Res(c.delete(url, **h))
    return Res(c.get(url, body or {}, **h))


def _wf(tok, method, path, body=None):
    c = Client()
    h = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    if method == 'post':
        return Res(c.post(f'/api/v1/workflow{path}', json.dumps(body or {}), content_type='application/json', **h))
    return Res(c.get(f'/api/v1/workflow{path}', **h))


def test_an_employee_donation_waits_for_hr_in_the_approvals_inbox(w, login_as):
    demo = w['demo']
    sita = login_as(['employee'], demo['sita']).token
    ram = login_as(['manager'], demo['ram']).token
    assert not rows("SELECT 1 FROM workflow_definition WHERE object_type = 'donation_entry'")  # nothing seeded

    r = _me(sita, 'post', body={'date': '2026-09-01', 'kind': 'exempt_entity', 'institution': 'Library trust', 'amount': '1200'})
    assert r.status == 201, r
    assert r.body['status'] == 'pending' and r.body['approvalId']
    inst = one('SELECT object_type, object_id::text, state, steps FROM workflow_instance WHERE id = %s', [r.body['approvalId']])
    assert inst['object_type'] == 'donation_entry' and inst['object_id'] == r.body['id'] and inst['state'] == 'pending'
    assert [s.get('role') for s in inst['steps']] == ['hr']  # the default HR step
    mine = _me(sita, 'get', body={'fy': 2083})
    assert [(d['institution'], d['status'], d['approvalId']) for d in mine.body['donations']] == [
        ('Library trust', 'pending', r.body['approvalId'])]

    # Not the manager's to decide; HR sees it with what was given.
    assert next((i for i in _wf(ram, 'get', '/inbox').body['items'] if i['objectId'] == r.body['id']), None) is None
    item = next(i for i in _wf(w['hr'], 'get', '/inbox').body['items'] if i['objectId'] == r.body['id'])
    assert item['objectType'] == 'donation_entry'
    assert item['summary']['institution'] == 'Library trust' and item['summary']['amount'] == '1200.00'
    assert item['summary']['receipt'] is False
    # The employee cannot approve their own donation.
    assert _wf(sita, 'post', f"/{item['instanceId']}/approve").status == 403
    assert _wf(w['hr'], 'post', f"/{item['instanceId']}/approve").status == 200
    row = one('SELECT status, reviewed_by::text FROM donation_entry WHERE id = %s', [r.body['id']])
    assert row == {'status': 'approved', 'reviewed_by': w['hr_id']}
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'donation_entry.approved'")
    assert get(w['hr'], '/donations', {'fy': 2083}).body['approvedExempt'] == '1200.00'

    # Rejected on the register: through the approval, which ends rejected; a reason is required.
    r2 = _me(sita, 'post', body={'date': '2026-09-02', 'kind': 'pm_relief_fund', 'institution': "PM's Relief Fund", 'amount': '500'})
    assert patch(w['hr'], f"/donations/{r2.body['id']}", {'status': 'rejected'}).status == 400
    res = patch(w['hr'], f"/donations/{r2.body['id']}", {'status': 'rejected', 'reviewNote': 'No receipt'})
    assert res.status == 200, res
    assert one('SELECT state FROM workflow_instance WHERE id = %s', [r2.body['approvalId']])['state'] == 'rejected'
    assert one('SELECT status, review_note FROM donation_entry WHERE id = %s', [r2.body['id']]) == {
        'status': 'rejected', 'review_note': 'No receipt'}
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'donation_entry.rejected'")

    # Withdrawn while it waits: the row goes and its approval ends cancelled; a decided one stays.
    r3 = _me(sita, 'post', body={'date': '2026-09-03', 'kind': 'exempt_entity', 'institution': 'School', 'amount': '300'})
    assert _me(sita, 'delete', f"/{r.body['id']}").status == 409
    assert _me(ram, 'delete', f"/{r3.body['id']}").status == 404
    assert _me(sita, 'delete', f"/{r3.body['id']}").status == 200
    assert not rows('SELECT 1 FROM donation_entry WHERE id = %s', [r3.body['id']])
    assert one('SELECT state FROM workflow_instance WHERE id = %s', [r3.body['approvalId']])['state'] == 'cancelled'

    # HR's own entry is approved at once and opens no approval.
    hr_add = post(w['hr'], '/donations', {'employeeId': demo['ram'], 'date': '2026-09-04', 'kind': 'exempt_entity',
                                          'institution': 'Hospital', 'amount': '700'})
    assert hr_add.status == 201 and hr_add.body['status'] == 'approved' and hr_add.body['approvalId'] is None
    assert not rows("SELECT 1 FROM workflow_instance WHERE object_id = %s", [hr_add.body['id']])


def test_a_company_flow_for_donations_is_used(w, login_as):
    demo = w['demo']
    ram = login_as(['manager'], demo['ram']).token
    execute("INSERT INTO workflow_definition (company_id, object_type, steps) "
            "SELECT company_id, 'donation_entry', '[{\"role\": \"manager\"}, {\"role\": \"hr\"}]'::jsonb FROM employee WHERE id = %s",
            [demo['sita']])
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    sita = login_as(['employee'], demo['sita']).token
    r = _me(sita, 'post', body={'date': '2026-09-01', 'kind': 'exempt_entity', 'institution': 'Library trust', 'amount': '900'})
    assert r.status == 201, r
    assert [s.get('role') for s in one('SELECT steps FROM workflow_instance WHERE id = %s', [r.body['approvalId']])['steps']] == [
        'manager', 'hr']
    assert next((i for i in _wf(ram, 'get', '/inbox').body['items'] if i['objectId'] == r.body['id']), None) is not None
    assert _wf(ram, 'post', f"/{r.body['approvalId']}/approve").status == 200
    # One step decided: still waiting for HR.
    assert one('SELECT status FROM donation_entry WHERE id = %s', [r.body['id']])['status'] == 'pending'
