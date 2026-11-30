"""
Pre-payroll attendance check (docs/rigo-parity/08-payroll-setup.md PS-14), as Rigo's Pre-Payroll Attendance Check: the
branch, department, level, worker category and employee filters narrow the lists and the counts; Notify All reminds each
person or approver once, skips anyone already reminded today and says how many were sent; waiting approvals show the step
and the days waiting.
"""
from __future__ import annotations

import pytest

from empora.attendance.service import recompute_day
from empora.leave.services import leave_type_by_code
from tests.punch.api import get, post
from tests.support.sql import execute, one, rows

HARI = '00000000-0000-7000-8000-0000000000e4'
RANGE = {'from': '2026-10-01', 'to': '2026-10-10'}


@pytest.fixture
def x(demo, login_as):
    co = demo['company_id']
    hr = login_as(['hr']).token
    sita = login_as(['employee'], demo['sita'])
    ram = login_as(['manager'], demo['ram'])
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    pkr = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [co])['id'])
    ops = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'OPS', 'Operations') RETURNING id",
                  [co])['id'])
    cat = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'LOAD', 'Loaders') RETURNING id", [co])['id'])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [ops, demo['sita']])
    execute("INSERT INTO employee (id, company_id, emp_code, name_en, gender, job_level) VALUES (%s, %s, 'E004', 'Hari Karki', 'male', 'L5')",
            [HARI, co])
    execute("INSERT INTO employee_assignment (employee_id, valid, branch_id, employment_type, worker_category_id) "
            "VALUES (%s, daterange('2026-01-01', NULL), %s, 'regular', %s)", [HARI, pkr, cat])
    execute("INSERT INTO shift_assignment (employee_id, shift_id, valid) VALUES (%s, %s, daterange('2026-01-01', NULL))",
            [HARI, demo['shift_id']])
    hari = login_as(['employee'], HARI)
    for emp in (demo['sita'], HARI):
        recompute_day(emp, '2026-10-05')
    home = str(leave_type_by_code(co, 'HOME')['id'])
    post(hr, '/leave/adjust', {'employeeId': demo['sita'], 'leaveTypeId': home, 'deltaDays': 5, 'reason': 'opening balance',
                               'kind': 'allocation', 'effectiveDate': '2026-07-20'})
    lv = post(sita.token, '/leave/requests', {'leaveTypeId': home, 'from': '2026-10-07', 'to': '2026-10-07', 'reason': 'errand'})
    assert lv.status == 201, lv.body
    return {'hr': hr, 'ram': ram, 'sita': sita, 'hari': hari, 'pkr': pkr, 'ops': ops, 'cat': cat, 'leave': lv.body['id']}


def codes(r):
    return {z['empCode'] for z in r.body['rows']}


def test_filters_narrow_the_lists_and_the_counts(demo, x):
    hr = x['hr']
    every = get(hr, '/attendance-tools/issues', RANGE)
    assert every.status == 200 and {'E001', 'E004'} <= codes(every)
    for f, want in (({'branchId': x['pkr']}, {'E004'}), ({'level': 'l5'}, {'E004'}), ({'workerCategoryId': x['cat']}, {'E004'}),
                    ({'orgUnitId': x['ops']}, {'E001'}), ({'employeeId': demo['sita']}, {'E001'})):
        r = get(hr, '/attendance-tools/issues', {**RANGE, **f})
        assert r.status == 200 and codes(r) == want, (f, codes(r))
        assert r.body['summary']['employees'] == len(want)
        assert r.body['remind']['absent'] == len(want)
    only_hari = get(hr, '/attendance-tools/issues', {**RANGE, 'branchId': x['pkr']}).body
    assert only_hari['summary']['pendingLeave'] == 0 and only_hari['remind']['leave'] == 0
    assert get(hr, '/attendance-tools/issues', {**RANGE, 'branchId': 'nope'}).status == 400


def test_waiting_approvals_show_the_step_and_the_days(demo, x):
    r = get(x['hr'], '/attendance-tools/issues', {**RANGE, 'employeeId': demo['sita']})
    p = r.body['rows'][0]['pending'][0]
    assert p['type'] == 'leave' and p['step'] == 0 and p['totalSteps'] >= 1 and p['ageDays'] == 0
    assert r.body['remind']['leave'] == 1


def test_remind_all_reminds_each_person_once_and_skips_those_reminded_today(demo, x):
    hr = x['hr']
    # Sita is reminded on her own first; Remind all then skips her and reaches Hari.
    one_ = post(hr, '/attendance-tools/issues/nudge', {'target': 'employee', 'employeeId': demo['sita'], **RANGE})
    assert one_.body['sent'] == 1
    before = get(hr, '/attendance-tools/issues', RANGE).body['remind']['absent']
    r = post(hr, '/attendance-tools/issues/nudge-all', {'kind': 'absent', **RANGE})
    assert r.status == 200, r.body
    assert r.body['sent'] + r.body['skipped'] + r.body['noSignIn'] == before
    assert r.body['skipped'] >= 1
    assert len(rows("SELECT 1 AS x FROM notification_outbox WHERE user_id = %s AND template = 'attendance.nudge' AND channel = 'in_app'",
                    [x['hari'].user_id])) == 1
    assert len(rows("SELECT 1 AS x FROM notification_outbox WHERE user_id = %s AND template = 'attendance.nudge' AND channel = 'in_app'",
                    [x['sita'].user_id])) == 1
    again = post(hr, '/attendance-tools/issues/nudge-all', {'kind': 'absent', **RANGE})
    assert again.body['sent'] == 0 and again.body['skipped'] == r.body['sent'] + r.body['skipped']

    # Approvers of waiting leave: Ram once, as one message; the single reminder of the same request is then refused for today.
    a = post(hr, '/attendance-tools/issues/nudge-all', {'kind': 'leave', **RANGE, 'employeeId': demo['sita']})
    assert (a.body['sent'], a.body['skipped']) == (1, 0)
    msgs = rows("SELECT title FROM notification_outbox WHERE user_id = %s AND template = 'attendance.nudge_approver' AND channel = 'in_app'",
                [x['ram'].user_id])
    assert [m['title'] for m in msgs] == ['1 leave request waiting for you']
    inst = one('SELECT workflow_instance_id FROM leave_request WHERE id = %s', [x['leave']])['workflow_instance_id']
    assert post(hr, '/attendance-tools/issues/nudge', {'target': 'approver', 'instanceId': str(inst)}).body['already'] is True
    assert post(hr, '/attendance-tools/issues/nudge-all', {'kind': 'leave', **RANGE}).body['sent'] == 0


def test_remind_all_is_for_staff_and_managers_reach_their_team(demo, x):
    assert post(x['sita'].token, '/attendance-tools/issues/nudge-all', {'kind': 'absent', **RANGE}).status == 403
    r = post(x['ram'].token, '/attendance-tools/issues/nudge-all', {'kind': 'absent', **RANGE})
    assert r.status == 200 and r.body['sent'] == 1   # Sita only: Hari is not in Ram's team
    assert post(x['hr'], '/attendance-tools/issues/nudge-all', {'kind': 'other', **RANGE}).status == 400
