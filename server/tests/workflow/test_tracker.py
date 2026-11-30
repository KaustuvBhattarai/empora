"""
The company-wide approval tracker (EV-7, RigoHR's Approval Tracker): every request by state with HR's Force approve,
Change approver and Cancel, each with a note, for HR and administrators only.
"""
import json
from datetime import timedelta

import pytest
from django.db.models.functions import Now
from django.test import Client

from empora.core.clock import npt_today
from empora.db.models import ApprovalAction, AuditLog, LeaveRequest, WorkflowInstance
from empora.workflow import service

from .helpers import api, emp, file_leave, new_object_id, unit

TRACKER = '/api/v1/workflow/tracker'


@pytest.fixture
def w(demo, login_as, leave_handler):
    service.register_handler('letter_request', lambda *a: None)
    c, b = demo['company_id'], demo['branch_id']
    head = emp(c, branch=b, name='Dept Head')
    fin = unit(c, 'FIN', None, head)
    mgr = emp(c, org_unit=fin, manager=head, branch=b, name='Mina Manager')
    worker = emp(c, org_unit=fin, manager=mgr, branch=b, name='Willa Worker')
    other = emp(c, branch=b, name='Otto Other')
    hr_emp = emp(c, branch=b, name='Hana HR')
    from tests.support.sql import one
    c2 = str(one("INSERT INTO company (code, name_en) VALUES ('OTHER', 'Other Co') RETURNING id")['id'])
    yield {'c': c, 'b': b, 'fin': fin, 'head': head, 'mgr': mgr, 'worker': worker, 'other': other, 'hr_emp': hr_emp,
           'hr': login_as(['hr']), 'admin': login_as(['admin']), 'mgr_l': login_as(['manager'], mgr),
           'head_l': login_as(['employee'], head), 'worker_l': login_as(['employee'], worker),
           'other_l': login_as(['employee'], other), 'hr_self': login_as(['hr'], hr_emp),
           'foreign_hr': login_as(['hr'], company_id=c2)}
    service.unregister_handler('letter_request')


def _letter(w, employee):
    return service.start_workflow(company_id=w['c'], object_type='letter_request', object_id=new_object_id(),
                                  employee_id=employee, title='t', body='b')


def _day(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


def test_states_counts_rows_filters_and_csv(w):
    hr = api(w['hr'].token)
    put = Client().put('/api/v1/workflow/flows/defaults/letter_request',
                       json.dumps({'steps': [{'kind': 'manager'}, {'kind': 'department_head'}]}), content_type='application/json',
                       HTTP_AUTHORIZATION=f"Bearer {w['hr'].token}")
    assert put.status_code == 200
    crossed = file_leave(w['c'], w['worker'], _day(-3))           # its day has passed while it waits
    future = file_leave(w['c'], w['worker'], _day(10))
    overdue = file_leave(w['c'], w['mgr'], _day(12))              # waiting longer than the reminder time
    WorkflowInstance.objects.filter(pk=overdue['instanceId']).update(created_at=Now() - timedelta(hours=30))
    two = _letter(w, w['worker'])                                  # level 1 approved, level 2 waiting
    assert api(w['mgr_l'].token).post(f"/api/v1/workflow/{two['id']}/approve").json() == {'state': 'pending'}
    done = file_leave(w['c'], w['other'], _day(5))
    assert api(w['hr'].token).post(f"/api/v1/workflow/{done['instanceId']}/approve", {'reason': 'fine'}).json()['state'] == 'approved'
    gone = file_leave(w['c'], w['worker'], _day(6))
    assert api(w['mgr_l'].token).post(f"/api/v1/workflow/{gone['instanceId']}/reject", {'reason': 'busy'}).json()['state'] == 'rejected'

    r = hr.get(TRACKER)
    assert r.status_code == 200
    d = r.json()
    assert d['counts'] == {'pending': 4, 'further': 1, 'overdue': 1, 'crossed': 1, 'approved': 1, 'declined': 1}
    assert d['total'] == 6 and d['page'] == 1 and d['slaHours'] == 24       # every state: all six
    by = {x['id']: x for x in d['requests']}
    row = by[crossed['instanceId']]
    assert row['flags'] == ['crossed'] and row['eventDate'] == _day(-3) and row['state'] == 'pending'
    assert row['employee']['name'] == 'Willa Worker' and row['employee']['department'] == 'FIN'
    assert [p['name'] for p in row['pendingOn']] == [w['mgr_l'].email]
    assert row['progress'] == [{'level': 1, 'label': 'Line manager', 'state': 'pending'}]
    assert row['title'].startswith('Leave') and row['typeLabel'] == 'Leave'
    assert by[overdue['instanceId']]['flags'] == ['overdue']
    assert [p['state'] for p in by[two['id']]['progress']] == ['approved', 'pending']
    assert by[done['instanceId']]['pendingOn'] == [] and by[done['instanceId']]['progress'][0]['state'] == 'approved'
    assert by[gone['instanceId']]['progress'][0]['state'] == 'rejected'
    assert (row['canForce'], row['canReassign'], row['canCancel']) == (True, True, True)
    assert (by[done['instanceId']]['canForce'], by[done['instanceId']]['canCancel']) == (False, True)
    assert by[gone['instanceId']]['canCancel'] is False

    def ids(**q):
        return {x['id'] for x in hr.get(TRACKER, q).json()['requests']}
    assert ids(state='pending') == {crossed['instanceId'], future['instanceId'], overdue['instanceId'], two['id']}
    assert ids(state='further') == {two['id']}
    assert ids(state='overdue') == {overdue['instanceId']}
    assert ids(state='crossed') == {crossed['instanceId']}
    assert ids(state='approved') == {done['instanceId']}
    assert ids(state='declined') == {gone['instanceId']}
    assert ids(objectType='letter_request') == {two['id']}
    assert ids(employeeId=w['mgr']) == {overdue['instanceId']}
    assert ids(orgUnitId=w['fin']) == {crossed['instanceId'], future['instanceId'], overdue['instanceId'], two['id'],
                                       gone['instanceId']}
    lt = LeaveRequest.objects.values_list('leave_type_id', flat=True).get(pk=done['requestId'])
    assert len(ids(leaveTypeId=str(lt))) == 5
    assert ids(**{'from': _day(1)}) == set()
    p = hr.get(TRACKER, {'pageSize': 2, 'page': 2}).json()
    assert p['total'] == 6 and len(p['requests']) == 2 and p['counts']['pending'] == 4
    assert hr.get(TRACKER, {'state': 'nope'}).status_code == 400

    csv = hr.get(f'{TRACKER}.csv', {'state': 'pending'})
    assert csv.status_code == 200 and 'approval-tracker-pending' in csv['Content-Disposition']
    text = csv.content.decode('utf-8-sig')
    assert text.splitlines()[0].startswith('Employee code,Employee,Level,Job title,Branch,Department,Request')
    assert len(text.strip().splitlines()) == 5 and 'L1 approved, L2 pending' in text
    assert AuditLog.objects.filter(action='export', table_name='workflow_instance').exists()


def test_only_hr_and_admin_see_it(w):
    file_leave(w['c'], w['worker'], _day(3))
    assert api(w['admin'].token).get(TRACKER).json()['total'] == 1
    for who in ('mgr_l', 'worker_l', 'head_l'):
        assert api(w[who].token).get(TRACKER).status_code == 403
        assert api(w[who].token).get(f'{TRACKER}.csv').status_code == 403
    assert api(w['foreign_hr'].token).get(TRACKER).json()['total'] == 0


def test_force_approve_with_a_note(w):
    named, own = _letter(w, w['worker']), _letter(w, w['hr_emp'])
    # The level belongs to a named person, so HR is not its approver.
    WorkflowInstance.objects.filter(pk__in=[named['id'], own['id']]).update(steps=[{'kind': 'user', 'userId': w['other_l'].user_id}])
    hr = api(w['hr'].token)
    assert hr.post(f"/api/v1/workflow/{named['id']}/approve", {'reason': 'try'}).status_code == 403
    assert hr.post(f"/api/v1/workflow/{named['id']}/force-approve", {}).status_code == 400
    assert api(w['mgr_l'].token).post(f"/api/v1/workflow/{named['id']}/force-approve", {'note': 'away'}).status_code == 403
    assert api(w['hr_self'].token).post(f"/api/v1/workflow/{own['id']}/force-approve",
                                        {'note': 'mine'}).status_code == 403            # never their own request
    assert api(w['foreign_hr'].token).post(f"/api/v1/workflow/{named['id']}/force-approve", {'note': 'x y z'}).status_code == 404
    r = hr.post(f"/api/v1/workflow/{named['id']}/force-approve", {'note': 'Approver on leave'})
    assert r.status_code == 200 and r.json() == {'state': 'approved'}
    a = ApprovalAction.objects.get(instance_id=named['id'])
    assert a.override is True and a.reason == 'Approver on leave' and str(a.actor_id) == w['hr'].user_id
    assert hr.post(f"/api/v1/workflow/{named['id']}/force-approve", {'note': 'again'}).status_code == 409


def test_change_approver(w):
    lv = file_leave(w['c'], w['worker'], _day(4))
    iid = lv['instanceId']
    hr = api(w['hr'].token)
    url = f'/api/v1/workflow/{iid}/reassign'
    assert hr.post(url, {'userId': w['other_l'].user_id}).status_code == 400                       # a note is required
    assert hr.post(url, {'userId': w['worker_l'].user_id, 'note': 'cover'}).status_code == 400      # the subject
    assert hr.post(url, {'userId': w['foreign_hr'].user_id, 'note': 'cover'}).status_code == 400    # another company
    assert api(w['mgr_l'].token).post(url, {'userId': w['other_l'].user_id, 'note': 'cover'}).status_code == 403
    r = hr.post(url, {'userId': w['other_l'].user_id, 'note': 'Manager on leave'})
    assert r.status_code == 200 and r.json()['approver']['id'] == w['other_l'].user_id
    inst = service.get_instance(iid)
    assert inst['steps'][0]['kind'] == 'user' and inst['steps'][0]['label'] == 'Line manager'
    assert inst['steps'][0]['reassignedFrom'] == {'role': 'manager'}
    assert any('Manager on leave' in n for x in inst['routing'] for n in x['notes'])
    inbox = lambda who: [i['instanceId'] for i in api(w[who].token).get('/api/v1/workflow/inbox').json()['items']]  # noqa: E731
    assert iid in inbox('other_l') and iid not in inbox('mgr_l')
    row = next(x for x in hr.get(TRACKER).json()['requests'] if x['id'] == iid)
    assert [p['id'] for p in row['pendingOn']] == [w['other_l'].user_id] and row['progress'][0]['label'] == 'Line manager'
    assert AuditLog.objects.filter(action='reassign', table_name='leave_request', row_id=lv['requestId']).exists()
    assert api(w['other_l'].token).post(f'/api/v1/workflow/{iid}/approve').json() == {'state': 'approved'}
    assert hr.post(url, {'userId': w['mgr_l'].user_id, 'note': 'late'}).status_code == 409


def test_cancel_through_the_module(w):
    lv = file_leave(w['c'], w['worker'], _day(8))
    hr = api(w['hr'].token)
    url = f"/api/v1/workflow/{lv['instanceId']}/cancel"
    assert hr.post(url, {}).status_code == 400
    assert api(w['mgr_l'].token).post(url, {'note': 'not needed'}).status_code == 403
    r = hr.post(url, {'note': 'Plans changed'})
    assert r.status_code == 200 and r.json() == {'state': 'cancelled'}
    assert LeaveRequest.objects.get(pk=lv['requestId']).status == 'cancelled'
    assert service.get_instance(lv['instanceId'])['state'] == 'cancelled'
    assert hr.post(url, {'note': 'again'}).status_code == 409
    assert AuditLog.objects.filter(action='tracker_cancel', row_id=lv['requestId']).exists()
    ts = service.start_workflow(company_id=w['c'], object_type='timesheet', object_id=new_object_id(),
                                employee_id=w['worker'], title='t', body='b')
    assert next(x for x in hr.get(TRACKER).json()['requests'] if x['id'] == ts['id'])['canCancel'] is False
    r = hr.post(f"/api/v1/workflow/{ts['id']}/cancel", {'note': 'wrong week'})
    assert r.status_code == 409 and 'own page' in r.json()['error']
