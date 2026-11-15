"""
Salary history (SEC-C-04, audit 05 §1.2 item 10 and §4.2; docs/payroll-corrections.md §3.2):

- a backdated salary (starting inside pay already locked) waits for a second HR user even with maker-checker off;
- a new assignment never deletes the ones it replaces: they are kept, as they were, in salary_assignment_history,
  which is append-only;
- the audit entry keeps the amounts encrypted, bound to the employee, instead of '***'; only the payroll history
  endpoint shows them.
"""
from __future__ import annotations

import base64
import json

import pytest
from django.test import Client

from hajiri.core.audit import audit
from hajiri.core.crypto import field_cipher
from hajiri.db.models import SalaryAssignment, SalaryAssignmentHistory

from .helpers import attendance_for, get, master_data, one, post, rejects

BHADRA = (2083, 5, '2026-08-17', '2026-09-16')
OLD = {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}
NEW = {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}


@pytest.fixture
def w(demo, login_as):
    maker, checker = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    std = get(maker.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], OLD), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(maker.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                                  'baseAmounts': base}).status == 201
    return {'demo': demo, 'maker': maker, 'checker': checker, 'std': std, 'sita': demo['sita']}


def lock_bhadra(w):
    tok = w['maker'].token
    for emp in (w['demo']['sita'], w['demo']['ram']):
        attendance_for(emp, BHADRA[2], BHADRA[3])
    pid = post(tok, '/periods', {'bsYear': BHADRA[0], 'bsMonth': BHADRA[1]}).body['period']['id']
    run = post(tok, '/runs', {'periodId': pid}).body['id']
    for step in ('compute', 'review', 'approve', 'lock'):
        assert post(tok, f'/runs/{run}/{step}', {}).status == 200, step
    return run


def assign(w, tok, start, amounts):
    return post(tok, '/assignments', {'employeeId': w['sita'], 'structureVersionId': w['std'], 'from': start, 'baseAmounts': amounts})


def decide(login, inst) -> int:
    return Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                         HTTP_AUTHORIZATION=f'Bearer {login.token}').status_code


def approve(w, request_id):
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [request_id])['id']
    assert decide(w['maker'], inst) == 403   # never the maker
    assert decide(w['checker'], inst) == 200


def timeline(emp):
    return [(str(a.valid.lower), a.valid.upper and str(a.valid.upper), a.base_amounts['BASIC'])
            for a in SalaryAssignment.objects.filter(employee_id=emp).order_by('valid__startswith')]


def reveal(employee_id, value):
    return json.loads(field_cipher().decrypt(base64.b64decode(value['protected']), f'salary_assignment:{employee_id}'))


def test_a_backdated_salary_waits_for_a_second_hr_user_and_keeps_what_it_replaces(w):
    run = lock_bhadra(w)
    sita = w['sita']
    # Maker-checker is off in DEMO, yet a salary from Shrawan 1 changes Bhadra's locked pay: it waits for approval.
    r = assign(w, w['maker'].token, '2026-07-17', NEW)
    assert r.status == 202 and r.body['pending'] is True and r.body['backdated'] is True
    assert timeline(sita) == [('2026-01-01', None, '40000.00')]
    assert get(w['maker'].token, '/assignments', {'employeeId': sita}).body['lockedThrough'] == '2026-09-16'
    req = one('SELECT summary, reason FROM profile_change_request WHERE id = %s', [r.body['requestId']])
    assert req['reason'] == 'Backdated salary set by HR'
    backdated = next(c for c in req['summary']['changes'] if c['field'] == 'backdated')
    assert 'up to 2026-09-16' in backdated['to'] and 'arrears' in backdated['to']
    approve(w, r.body['requestId'])
    assert timeline(sita) == [('2026-01-01', '2026-07-17', '40000.00'), ('2026-07-17', None, '45000.00')]
    closed = SalaryAssignmentHistory.objects.get(employee_id=sita)
    assert (closed.change, str(closed.valid.lower), closed.valid.upper, closed.base_amounts) == ('closed', '2026-01-01', None, OLD)
    assert (str(closed.valid_after.lower), str(closed.valid_after.upper), str(closed.replaced_from)) == ('2026-01-01', '2026-07-17', '2026-07-17')
    assert str(closed.changed_by_id) == w['checker'].user_id and str(closed.request_id) == r.body['requestId']
    # The locked payslip's own record is untouched.
    slip = one('SELECT gross FROM payslip WHERE run_id = %s AND employee_id = %s', [run, sita])
    assert str(slip['gross']) == '60000.00'

    # A second correction back to 1 Jan supersedes both rows: neither is lost.
    r2 = assign(w, w['maker'].token, '2026-01-01', {'BASIC': '42000.00', 'ALLOWANCE': '20000.00'})
    assert r2.status == 202 and r2.body['backdated'] is True
    approve(w, r2.body['requestId'])
    assert timeline(sita) == [('2026-01-01', None, '42000.00')]
    kept = [(h.change, str(h.valid.lower), h.valid.upper and str(h.valid.upper), h.base_amounts['BASIC'])
            for h in SalaryAssignmentHistory.objects.filter(employee_id=sita).order_by('id')]
    assert kept == [('closed', '2026-01-01', None, '40000.00'), ('superseded', '2026-01-01', '2026-07-17', '40000.00'),
                    ('superseded', '2026-07-17', None, '45000.00')]


def test_a_salary_after_locked_pay_applies_at_once_with_maker_checker_off(w):
    lock_bhadra(w)
    r = assign(w, w['maker'].token, '2026-09-17', NEW)
    assert r.status == 201 and r.body == {'ok': True, 'superseded': 0, 'closed': 1}
    assert timeline(w['sita']) == [('2026-01-01', '2026-09-17', '40000.00'), ('2026-09-17', None, '45000.00')]


def test_a_backdated_salary_nobody_else_could_approve_is_refused_with_what_to_do(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    w = {'demo': demo, 'maker': hr, 'std': std, 'sita': demo['sita']}
    assert assign(w, hr.token, '2026-01-01', OLD).status == 201
    post(hr.token, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-01-01',
                                    'baseAmounts': {'BASIC': '30000.00'}})
    lock_bhadra(w)
    r = assign(w, hr.token, '2026-08-01', NEW)
    assert r.status == 409 and 'inside pay already locked' in r.body['error'] and 'arrears or off-cycle run' in r.body['error']
    assert timeline(demo['sita']) == [('2026-01-01', None, '40000.00')]


def test_backdating_into_an_ended_assignment_closes_it_and_supersedes_the_next(w):
    sita, tok = w['sita'], w['maker'].token
    assert assign(w, tok, '2026-04-01', NEW).status == 201
    # Before: [1 Jan, 1 Apr) and [1 Apr, ...). A salary from 1 Mar ends the first and replaces the second (the old code
    # deleted the second and then failed on the overlap with the first).
    r = assign(w, tok, '2026-03-01', {'BASIC': '41000.00', 'ALLOWANCE': '20000.00'})
    assert r.status == 201 and r.body == {'ok': True, 'superseded': 1, 'closed': 1}
    assert timeline(sita) == [('2026-01-01', '2026-03-01', '40000.00'), ('2026-03-01', None, '41000.00')]
    changes = sorted((h.change, str(h.valid.lower)) for h in SalaryAssignmentHistory.objects.filter(employee_id=sita))
    assert changes == [('closed', '2026-01-01'), ('closed', '2026-01-01'), ('superseded', '2026-04-01')]


def test_the_history_is_append_only(w):
    assert assign(w, w['maker'].token, '2026-09-17', NEW).status == 201
    assert 'append-only' in rejects("UPDATE salary_assignment_history SET base_amounts = '{}'::jsonb")
    assert 'append-only' in rejects('DELETE FROM salary_assignment_history')
    assert SalaryAssignmentHistory.objects.count() == 1


def test_the_audit_keeps_the_amounts_encrypted_and_only_payroll_reads_them(w, login_as):
    sita = w['sita']
    assert assign(w, w['maker'].token, '2026-09-17', NEW).status == 201
    entry = one("SELECT before, after FROM audit_log WHERE table_name = 'salary_assignment' AND row_id = %s ORDER BY id DESC LIMIT 1",
                [sita])
    assert '45000' not in json.dumps(entry['after']) and '40000' not in json.dumps(entry['before'])
    assert reveal(sita, entry['after']['baseAmounts']) == NEW
    replaced = entry['before']['replaced'][0]
    assert (replaced['change'], replaced['from'], replaced['to'], replaced['toAfter']) == ('closed', '2026-01-01', None, '2026-09-16')
    assert reveal(sita, replaced['baseAmounts']) == OLD
    # Bound to the employee: the same entry does not decrypt as someone else's.
    with pytest.raises(Exception):
        reveal(w['demo']['ram'], entry['after']['baseAmounts'])
    # An entry from before this version (amounts masked) is shown as not recorded.
    audit('create', 'salary_assignment', actor_id=w['maker'].user_id, row_id=sita, after={'from': '2025-01-01', 'baseAmounts': '***'})

    h = get(w['checker'].token, '/assignments/history', {'employeeId': sita})
    assert h.status == 200
    assert [(a['from'], a['to'], a['baseAmounts']['BASIC']) for a in h.body['current']] == [
        ('2026-09-17', None, '45000.00'), ('2026-01-01', '2026-09-16', '40000.00')]
    assert [(x['change'], x['from'], x['to'], x['toAfter'], x['replacedFrom']) for x in h.body['replaced']] == [
        ('closed', '2026-01-01', None, '2026-09-16', '2026-09-17')]
    legacy, latest = h.body['changes'][0], h.body['changes'][1]
    assert (legacy['amountsRecorded'], legacy['baseAmounts']) == (False, None)
    assert latest['baseAmounts'] == NEW and latest['replaced'][0]['baseAmounts'] == OLD and latest['from'] == '2026-09-17'
    # Nobody without the payroll module reads it, the employee included.
    for roles, emp in ((['employee'], sita), (['manager'], None)):
        assert get(login_as(roles, emp).token, '/assignments/history', {'employeeId': sita}).status == 403
    assert get(w['checker'].token, '/assignments/history', {}).status == 400
    assert get(w['checker'].token, '/assignments', {'employeeId': sita}).body['lockedThrough'] is None
