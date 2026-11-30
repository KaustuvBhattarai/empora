"""
Approver update (EV-14, RigoHR's Approver Update): approvers to review, Replace approver across chains, flows, groups,
delegations and waiting requests, Keep, and the update history.
"""
import json
from datetime import timedelta

import pytest
from django.test import Client

from empora.core.clock import npt_today
from empora.db.models import (AppUser, ApprovalFlow, ApproverChange, ApproverDelegate, AuditLog, CareerEvent, EmployeeExit,
                              UserGroupMember, WorkflowDefinition)
from empora.workflow import service

from .helpers import api, emp, file_leave, new_object_id, unit


def _put(token, path, body):
    return Client().put(path, json.dumps(body), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}')


@pytest.fixture
def w(demo, login_as, leave_handler):
    service.register_handler('letter_request', lambda *a: None)
    c, b = demo['company_id'], demo['branch_id']
    fin = unit(c, 'FIN')
    a = emp(c, org_unit=fin, branch=b, name='Asha Approver')
    worker = emp(c, org_unit=fin, manager=a, branch=b, name='Willa Worker')
    other = emp(c, org_unit=fin, branch=b, name='Otto Other')
    bee, cee = emp(c, branch=b, name='Bina Backup'), emp(c, branch=b, name='Chet Colleague')
    yield {'c': c, 'fin': fin, 'a': a, 'worker': worker, 'other': other, 'bee': bee, 'cee': cee,
           'hr': login_as(['hr']), 'a_l': login_as(['manager'], a), 'b_l': login_as(['manager'], bee),
           'c_l': login_as(['employee'], cee), 'mgr_only': login_as(['manager'])}
    service.unregister_handler('letter_request')


def _inbox(login):
    return [i['instanceId'] for i in api(login.token).get('/api/v1/workflow/inbox').json()['items']]


def _setup(w):
    """A is named in the letter chain and a flow, is in a group, is a delegate and is the worker's line manager."""
    hr = api(w['hr'].token)
    a_id, c_id = w['a_l'].user_id, w['c_l'].user_id
    assert _put(w['hr'].token, '/api/v1/workflow/flows/defaults/letter_request',
                {'steps': [{'kind': 'user', 'userId': a_id}]}).status_code == 200
    g = hr.post('/api/v1/workflow/groups', {'name': 'Finance approvers', 'userIds': [a_id, c_id]})
    assert g.status_code == 201
    f = hr.post('/api/v1/workflow/flows', {'objectType': 'ot_request', 'name': 'Finance overtime',
                                           'conditions': {'orgUnitIds': [w['fin']]},
                                           'steps': [{'kind': 'manager'}, {'kind': 'user', 'userId': a_id}]})
    assert f.status_code == 201
    ApproverDelegate.objects.create(company_id=w['c'], user_id=c_id, delegate_id=a_id, from_date=npt_today(),
                                    to_date=npt_today() + timedelta(days=5))
    leave = file_leave(w['c'], w['worker'], (npt_today() + timedelta(days=3)).isoformat())        # line manager A
    letter = service.start_workflow(company_id=w['c'], object_type='letter_request', object_id=new_object_id(),
                                    employee_id=w['other'], title='t', body='b')                   # names A
    return {'group': g.json()['id'], 'flow': f.json()['id'], 'leave': leave['instanceId'], 'letter': letter['id']}


def test_review_lists_approvers_leaving_or_moved(w):
    s = _setup(w)
    hr = api(w['hr'].token)
    assert hr.get('/api/v1/workflow/approver-review').json() == {'approvers': []}     # nobody left, leaving or moved
    EmployeeExit.objects.create(company_id=w['c'], employee_id=w['a'], kind='resignation', voluntary=True,
                                submitted_on=npt_today(), proposed_lwd=npt_today() + timedelta(days=30),
                                accepted_lwd=npt_today() + timedelta(days=30), status='accepted')
    CareerEvent.objects.create(company_id=w['c'], employee_id=w['cee'], kind='promotion', status='applied',
                               effective_date=npt_today() - timedelta(days=10), details={})
    CareerEvent.objects.create(company_id=w['c'], employee_id=w['other'], kind='promotion', status='applied',
                               effective_date=npt_today() - timedelta(days=10), details={})          # not an approver
    rows = {r['name']: r for r in hr.get('/api/v1/workflow/approver-review').json()['approvers']}
    assert set(rows) == {w['a_l'].email, w['c_l'].email}
    a = rows[w['a_l'].email]
    assert [r['kind'] for r in a['reasons']] == ['exit'] and 'accepted, last working day' in a['reasons'][0]['detail']
    assert a['uses'] == {'flows': 2, 'groups': 1, 'delegations': 1, 'requests': 1}
    assert {'Finance overtime', 'group Finance approvers'} <= set(a['where'])
    assert [r['kind'] for r in rows[w['c_l'].email]['reasons']] == ['designation']
    # Keeping C is the review: they leave the list until something changes again.
    k = hr.post('/api/v1/workflow/approver-review/keep', {'userId': w['c_l'].user_id, 'note': 'Still approves'})
    assert k.status_code == 201
    assert [r['userId'] for r in hr.get('/api/v1/workflow/approver-review').json()['approvers']] == [w['a_l'].user_id]
    h = hr.get('/api/v1/workflow/approver-changes').json()['changes']
    assert h[0]['kind'] == 'kept' and h[0]['to'] is None and h[0]['note'] == 'Still approves'
    assert s['letter'] in _inbox(w['a_l'])


def test_replace_swaps_the_person_everywhere(w):
    s = _setup(w)
    hr = api(w['hr'].token)
    a_id, b_id, c_id = w['a_l'].user_id, w['b_l'].user_id, w['c_l'].user_id
    assert s['leave'] in _inbox(w['a_l']) and s['letter'] in _inbox(w['a_l'])
    r = hr.post('/api/v1/workflow/replace-approver', {'fromUserId': a_id, 'toUserId': b_id, 'note': 'Asha is leaving'})
    assert r.status_code == 200
    assert r.json()['changes'] == {'flows': 2, 'groups': 1, 'delegations': 1, 'requests': 2}
    named = lambda steps: [(x.get('kind'), x.get('userId')) for x in steps]  # noqa: E731
    assert named(WorkflowDefinition.objects.get(company_id=w['c'], object_type='letter_request').steps) == [('user', b_id)]
    assert named(ApprovalFlow.objects.get(pk=s['flow']).steps)[1] == ('user', b_id)
    assert ApprovalFlow.objects.get(pk=s['flow']).steps[0]['kind'] == 'manager'        # positions follow on their own
    assert {str(u) for u in UserGroupMember.objects.filter(group_id=s['group']).values_list('user_id', flat=True)} == {b_id, c_id}
    assert str(ApproverDelegate.objects.get(user_id=c_id).delegate_id) == b_id
    leave = service.get_instance(s['leave'])
    assert leave['steps'][0]['kind'] == 'user' and leave['steps'][0]['userId'] == b_id
    assert leave['steps'][0]['label'] == 'Line manager' and leave['steps'][0]['reassignedFrom']['role'] == 'manager'
    assert any('Asha is leaving' in n for x in leave['routing'] for n in x['notes'])
    assert set(_inbox(w['b_l'])) >= {s['leave'], s['letter']}
    assert s['leave'] not in _inbox(w['a_l']) and s['letter'] not in _inbox(w['a_l'])
    assert api(w['b_l'].token).post(f"/api/v1/workflow/{s['letter']}/approve").json() == {'state': 'approved'}
    # New requests use the replacement too.
    new = service.start_workflow(company_id=w['c'], object_type='letter_request', object_id=new_object_id(),
                                 employee_id=w['other'], title='t', body='b')
    assert named(new['steps']) == [('user', b_id)]
    h = hr.get('/api/v1/workflow/approver-changes').json()['changes']
    assert len(h) == 1 and h[0]['kind'] == 'replaced' and h[0]['to']['id'] == b_id and h[0]['from']['id'] == a_id
    assert h[0]['note'] == 'Asha is leaving' and h[0]['changes']['requests'] == 2 and h[0]['by'] == w['hr'].email
    assert AuditLog.objects.filter(action='replace_approver', table_name='approver_change').exists()
    # Nothing names A any more, so they are off the review list even with an exit.
    EmployeeExit.objects.create(company_id=w['c'], employee_id=w['a'], kind='resignation', voluntary=True,
                                submitted_on=npt_today(), proposed_lwd=npt_today() + timedelta(days=30), status='pending')
    assert hr.get('/api/v1/workflow/approver-review').json() == {'approvers': []}


def test_replace_checks(w, login_as, demo):
    hr = api(w['hr'].token)
    a_id, b_id = w['a_l'].user_id, w['b_l'].user_id
    url = '/api/v1/workflow/replace-approver'
    assert hr.post(url, {'fromUserId': a_id, 'toUserId': a_id, 'note': 'same'}).status_code == 400
    assert hr.post(url, {'fromUserId': a_id, 'toUserId': b_id}).status_code == 400                      # a note is required
    AppUser.objects.filter(pk=b_id).update(status='disabled')
    assert hr.post(url, {'fromUserId': a_id, 'toUserId': b_id, 'note': 'gone'}).status_code == 400       # switched off
    for path in ('/api/v1/workflow/approver-review', '/api/v1/workflow/approver-changes'):
        assert api(w['mgr_only'].token).get(path).status_code == 403
    assert api(w['mgr_only'].token).post(url, {'fromUserId': a_id, 'toUserId': w['c_l'].user_id, 'note': 'x y'}).status_code == 403
    from tests.support.sql import one
    c2 = str(one("INSERT INTO company (code, name_en) VALUES ('OTHER', 'Other Co') RETURNING id")['id'])
    foreign = login_as(['hr'], company_id=c2)
    r = api(foreign.token).post(url, {'fromUserId': a_id, 'toUserId': foreign.user_id, 'note': 'take over'})
    assert r.status_code == 400 and ApproverChange.objects.count() == 0
    assert api(foreign.token).get('/api/v1/workflow/approver-changes').json() == {'changes': []}
