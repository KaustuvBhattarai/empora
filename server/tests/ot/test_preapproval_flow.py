"""Overtime pre-approval that works end to end (05 §1.2 #7, §6.1 #9, §6.2 #23) and the OT-slip state guards (SEC-A-22).

With the shipped default (pre-approval required), overtime worked without an approved request is set to zero with the
flag OTPreapprovalMissing. These tests walk the whole path: the day shows up as waiting for approval, the employee asks,
the manager approves (never their own), the day is recomputed, and the slip that results carries the pre-approval.
"""
from __future__ import annotations

import json
import threading
from datetime import timedelta

import pytest
from django.db import connection
from django.test import Client

from empora.attendance.service import recompute_day
from empora.core.clock import npt_today
from empora.core.settings_store import get_setting, put_setting
from empora.db.models import (AuditLog, Employee, Holiday, LeaveLedger, OtRequest, OtSlip, PayrollPeriod, PayrollRun,
                              WorkflowInstance)
from tests.core.punches import insert_punch

from .helpers import Api, days_ago, slip

OT = '/api/v1/ot'


def _working_day_within(days: int = 6) -> str:
    """A recent date that is neither a Saturday (the demo weekly off) nor a holiday, inside the self-service window."""
    for n in range(1, days + 1):
        d = npt_today() - timedelta(days=n)
        if d.weekday() != 5 and not Holiday.objects.filter(local_date=d).exists():
            return d.isoformat()
    raise AssertionError('no working day found')


def _set_policy(company_id: str, **values) -> None:
    put_setting(company_id, 'attendance.policy', {**(get_setting(company_id, 'attendance.policy') or {}), **values})


def _instance(request_id: str) -> str:
    return str(WorkflowInstance.objects.get(object_type='ot_request', object_id=request_id).id)


def test_policy_comes_from_settings_and_caps_requests_and_approvals(world):
    cid = world.company
    p = world.sita.get(f'{OT}/policy').json()['policy']
    assert (p['requirePreapproval'], p['capDayMin'], p['capWeekMin']) == (True, 240, 1440)
    assert (p['statutoryCapDayMin'], p['statutoryCapWeekMin'], p['pastDatedDays']) == (240, 1440, 7)
    # A company may lower the caps; the statutory maxima are never raised (Sec 30(1)).
    _set_policy(cid, otCapDayMin=120, otCapWeekMin=600)
    p = world.hr.get(f'{OT}/policy').json()['policy']
    assert (p['capDayMin'], p['capWeekMin']) == (120, 600)
    r = world.sita.post(f'{OT}/requests', {'localDate': days_ago(1), 'requestedMin': 150})
    assert r.status_code == 400
    assert r.json()['error'] == ('overtime may not exceed 120 minutes per day under the company policy '
                                 '(the legal limit is 4 hours, Sec 30(1))')
    sid = slip(world.demo['sita'], days_ago(2), 200)
    assert world.hr.post(f'{OT}/slips/{sid}/approve', {}).json() == {'ok': True, 'approvedMin': 120}


def test_the_whole_path_from_zeroed_overtime_to_an_approved_slip(world):
    sita, cid = world.demo['sita'], world.company
    day = _working_day_within()
    insert_punch(sita, day, '10:00')
    insert_punch(sita, day, '20:00')
    r = recompute_day(sita, day)
    assert r.day.ot.minutes == 0 and any(f.kind == 'OTPreapprovalMissing' for f in r.day.flags)

    # The day waits for a pre-approval: the employee and their manager see it, with the raw minutes.
    mine = world.sita.get(f'{OT}/unapproved').json()['days']
    assert [(d['local_date'], d['raw_min'], d['day_type']) for d in mine] == [(day, 120, 'working')]
    assert [d['emp_code'] for d in world.ram.get(f'{OT}/unapproved').json()['days']] == ['E001']

    rid = world.sita.post(f'{OT}/requests', {'localDate': day, 'requestedMin': 60, 'reason': 'stock count'}).json()['id']
    assert world.sita.get(f'{OT}/unapproved').json()['days'] == []   # an open request covers it now
    # Corrected before anyone decides it.
    patch = world.sita.c.patch(f'{OT}/requests/{rid}', json.dumps({'requestedMin': 90}), content_type='application/json',
                               **world.sita.h)
    assert patch.status_code == 200 and patch.json() == {'ok': True}
    assert OtRequest.objects.get(pk=rid).requested_min == 90
    a = AuditLog.objects.get(table_name='ot_request', row_id=rid, action='update')
    assert a.before['requestedMin'] == 60 and a.after['requestedMin'] == 90

    # The employee cannot decide it; the manager can (the WP3 rule: nobody approves their own).
    own = world.sita.get(f'{OT}/requests').json()['requests'][0]
    assert own['can_decide'] is False and own['can_edit'] is True and own['day_ot_min'] == 120
    assert world.sita.post(f'/api/v1/workflow/{_instance(rid)}/approve', {}).status_code == 403
    team = world.ram.get(f'{OT}/requests').json()['requests'][0]
    assert team['id'] == rid and team['can_decide'] is True
    ok = world.ram.post(f'/api/v1/workflow/{_instance(rid)}/approve', {'approvedMin': 90})
    assert ok.status_code == 200 and ok.json()['state'] == 'approved'

    # The day was recomputed with the approval: 90 of the 120 raw minutes became a slip, linked both ways.
    s = OtSlip.objects.get(employee_id=sita, local_date=day)
    assert (s.detected_min, s.status) == (90, 'detected')
    req = world.sita.get(f'{OT}/requests').json()['requests'][0]
    assert (req['status'], req['approved_min'], req['slip_id'], req['slip_status'], req['detected_min']) == \
        ('approved', 90, str(s.id), 'detected', 90)
    assert req['can_edit'] is False
    row = next(x for x in world.hr.get(f'{OT}/slips').json()['slips'] if x['id'] == str(s.id))
    assert (row['request_id'], row['request_status'], row['preapproved_min'], row['pay_run']) == (rid, 'approved', 90, None)
    # Approved requests can no longer be edited.
    late = world.sita.c.patch(f'{OT}/requests/{rid}', json.dumps({'requestedMin': 30}), content_type='application/json',
                              **world.sita.h)
    assert late.status_code == 409 and late.json()['error'] == 'only pending requests can be changed (status approved)'


def test_edit_keeps_the_rules_of_a_new_request(world):
    rid = world.sita.post(f'{OT}/requests', {'localDate': days_ago(1), 'requestedMin': 60}).json()['id']
    other = world.sita.post(f'{OT}/requests', {'localDate': days_ago(2), 'requestedMin': 60}).json()['id']

    def patch(api, body, which=rid):
        return api.c.patch(f'{OT}/requests/{which}', json.dumps(body), content_type='application/json', **api.h)

    assert patch(world.sita, {'requestedMin': 300}).status_code == 400
    moved = patch(world.sita, {'localDate': days_ago(2)})
    assert moved.status_code == 409 and moved.json()['error'] == 'an overtime request already exists for that day'
    assert patch(world.sita, {}).json()['error'] == 'give localDate, requestedMin or reason to change'
    # Someone outside the team may not touch it; the manager may.
    stranger = Employee.objects.create(company_id=world.company, emp_code='E903', name_en='Stranger')
    outsider = Api(world.login_as(['employee'], str(stranger.id)).token)
    assert patch(outsider, {'requestedMin': 30}).status_code == 403
    assert patch(world.ram, {'reason': 'audit week'}).status_code == 200
    # Once an approver decided a step, the request is fixed.
    from empora.db.models import ApprovalAction
    ApprovalAction.objects.create(instance_id=_instance(other), step=0, actor_id=world.ram_login.user_id, decision='approve',
                                  signature='x', acted_at='2026-11-01T00:00:00Z')
    r = patch(world.sita, {'requestedMin': 30}, which=other)
    assert r.status_code == 409 and r.json()['error'] == 'an approver already decided a step of this request; cancel it and ask again'


def test_a_supervisor_asks_for_a_crew_and_each_request_stands_alone(world):
    stranger = Employee.objects.create(company_id=world.company, emp_code='E904', name_en='Not In Team')
    body = {'employeeIds': [world.demo['sita'], str(stranger.id), world.demo['sita']], 'localDate': days_ago(1),
            'requestedMin': 60, 'reason': 'line changeover'}
    res = world.ram.post(f'{OT}/requests/bulk', body).json()['results']
    assert [r['employeeId'] for r in res] == [world.demo['sita'], str(stranger.id)]   # a repeated id counts once
    assert 'id' in res[0] and res[1]['error'] == 'not allowed to act for this employee'
    a = AuditLog.objects.get(table_name='ot_request', row_id=res[0]['id'], action='create')
    assert a.after['bulk'] is True and a.after['employeeId'] == world.demo['sita']
    again = world.ram.post(f'{OT}/requests/bulk', {**body, 'employeeIds': [world.demo['sita']]}).json()['results']
    assert again == [{'employeeId': world.demo['sita'], 'error': 'an overtime request already exists for that day'}]


def test_bulk_slip_approval_skips_the_approvers_own_overtime(world):
    hr_emp = Employee.objects.create(company_id=world.company, emp_code='E905', name_en='HR Officer')
    hr_self = world.login_as(['hr'], str(hr_emp.id))
    mine = slip(str(hr_emp.id), days_ago(3), 60)
    a = slip(world.demo['sita'], days_ago(3), 120)
    b = slip(world.demo['ram'], days_ago(3), 300)
    res = Api(hr_self.token).post(f'{OT}/slips/bulk-approve', {'ids': [a, mine, b, a]}).json()['results']
    assert res == [{'id': a, 'approvedMin': 120}, {'id': mine, 'error': 'cannot decide your own overtime'},
                   {'id': b, 'approvedMin': 240}]
    assert OtSlip.objects.get(pk=mine).status == 'detected'
    # The employee is no reviewer at all.
    assert world.sita.post(f'{OT}/slips/bulk-approve', {'ids': [b]}).status_code == 403


def test_a_decision_after_the_pay_run_is_calculated_says_it_is_paid_in_the_next_run(world):
    cid = world.company
    day = days_ago(4)
    period = PayrollPeriod.objects.create(company_id=cid, bs_year=2083, bs_month=7, start_ad=days_ago(20),
                                          end_ad=days_ago(0), days=21)
    run = PayrollRun.objects.create(company_id=cid, period=period, status='computed')
    sid = slip(world.demo['sita'], day, 60)
    row = next(x for x in world.hr.get(f'{OT}/slips').json()['slips'] if x['id'] == sid)
    assert row['pay_run'] == 'computed'
    r = world.hr.post(f'{OT}/slips/{sid}/approve', {}).json()
    assert r['ok'] is True and r['nextRun'] is True
    assert r['message'].endswith('pay run is already calculated, so this overtime will be paid in the next pay run.')
    PayrollRun.objects.filter(pk=run.pk).update(status='locked')
    other = slip(world.demo['ram'], day, 60)
    r = world.hr.post(f'{OT}/slips/{other}/approve', {}).json()
    assert 'is locked, so this overtime will be paid in the next pay run.' in r['message']
    # A draft run has not read anything yet: no notice.
    PayrollRun.objects.filter(pk=run.pk).update(status='draft')
    third = slip(world.demo['sita'], days_ago(5), 60)
    assert world.hr.post(f'{OT}/slips/{third}/approve', {}).json() == {'ok': True, 'approvedMin': 60}


def test_the_register_export_follows_the_status_filter(world):
    a = slip(world.demo['sita'], '2026-09-21', 60)
    slip(world.demo['ram'], '2026-09-22', 90)
    world.hr.post(f'{OT}/slips/{a}/approve', {})
    q = {'from': '2026-09-01', 'to': '2026-09-30'}
    assert len(world.hr.get(f'{OT}/register', q).json()['register']) == 2
    rows = world.hr.get(f'{OT}/register', {**q, 'status': 'approved'}).json()['register']
    assert [(r['emp_code'], r['status']) for r in rows] == [('E001', 'approved')]
    csv = world.hr.get(f'{OT}/register', {**q, 'status': 'detected', 'format': 'csv'}).content.decode('utf-8-sig')
    assert csv.count('\r\n') == 2 and 'E002' in csv and 'E001' not in csv


def test_expected_status_turns_a_decision_on_a_slip_someone_else_decided_into_a_409(world):
    sid = slip(world.demo['sita'], days_ago(3), 120)
    assert world.hr.post(f'{OT}/slips/{sid}/approve', {'expectedStatus': 'detected'}).status_code == 200
    r = world.ram.post(f'{OT}/slips/{sid}/comp-off', {'expectedStatus': 'detected'})
    assert r.status_code == 409
    assert r.json()['error'] == 'someone else already decided this overtime (it is now approved); reload to see it'
    assert not LeaveLedger.objects.filter(ref_type='ot_slip', ref_id=sid).exists()
    # Converting an approval on purpose still works when the decider saw it approved.
    assert world.ram.post(f'{OT}/slips/{sid}/comp-off', {'expectedStatus': 'approved'}).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_concurrent_approve_and_comp_off_on_one_slip_only_one_succeeds(demo, login_as):
    """SEC-A-22: two reviewers act on the same detected slip at the same instant; the row lock serialises them and the
    second, who saw it as detected, gets 409. The slip is either paid or credited as substitute leave, never both."""
    from empora.db.models import EmployeeAssignment
    EmployeeAssignment.objects.filter(employee_id=demo['sita']).update(manager_id=demo['ram'])
    hr = login_as(['hr'])
    ram = login_as(['manager'], demo['ram'])
    for attempt in range(3):
        sid = slip(demo['sita'], (npt_today() - timedelta(days=attempt + 1)).isoformat(), 120)
        codes: dict[str, int] = {}
        barrier = threading.Barrier(2)

        def go(name, token, path):
            try:
                barrier.wait()
                r = Client().post(path, json.dumps({'expectedStatus': 'detected'}), content_type='application/json',
                                  HTTP_AUTHORIZATION=f'Bearer {token}')
                codes[name] = r.status_code
            finally:
                connection.close()

        threads = [threading.Thread(target=go, args=('approve', hr.token, f'{OT}/slips/{sid}/approve')),
                   threading.Thread(target=go, args=('comp_off', ram.token, f'{OT}/slips/{sid}/comp-off'))]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        assert sorted(codes.values()) == [200, 409], codes
        s = OtSlip.objects.get(pk=sid)
        credited = LeaveLedger.objects.filter(ref_type='ot_slip', ref_id=sid).count()
        if codes['approve'] == 200:
            assert s.status == 'approved' and credited == 0
        else:
            assert s.status == 'comp_off' and credited == 1
