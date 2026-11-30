"""
Approver absences and HR's delegation screen (EV-15, RigoHR's Approver Absence): approvers with full-day leave in the
next days, Confirmed or Potential, with what they approve and their replacement; HR sets and ends a replacement for
anyone, and the replacement history.
"""
from datetime import timedelta

import pytest
from django.test import Client

from empora.core.clock import npt_today
from empora.db.models import LeaveRequest
from empora.workflow import service

from .helpers import api, emp, file_leave, leave_type, unit


def _day(n: int):
    return npt_today() + timedelta(days=n)


def _leave(c, employee, frm, to, status, **kw):
    return LeaveRequest.objects.create(employee_id=employee, leave_type_id=leave_type(c, 'LWP'), from_date=frm, to_date=to,
                                       days_requested=(to - frm).days + 1, status=status, **kw)


@pytest.fixture
def w(demo, login_as, leave_handler):
    c, b = demo['company_id'], demo['branch_id']
    head = emp(c, branch=b, name='Hari Head')
    fin = unit(c, 'FIN', None, head)
    mgr = emp(c, org_unit=fin, manager=head, branch=b, name='Mina Manager')
    worker = emp(c, org_unit=fin, manager=mgr, branch=b, name='Willa Worker')
    named = emp(c, branch=b, name='Nora Named')
    plain = emp(c, branch=b, name='Pat Plain')
    return {'c': c, 'head': head, 'mgr': mgr, 'worker': worker, 'named': named, 'plain': plain,
            'hr': login_as(['hr']), 'mgr_l': login_as(['manager'], mgr), 'head_l': login_as(['employee'], head),
            'named_l': login_as(['employee'], named), 'plain_l': login_as(['employee'], plain),
            'worker_l': login_as(['employee'], worker)}


def _inbox(login):
    return [i['instanceId'] for i in api(login.token).get('/api/v1/workflow/inbox').json()['items']]


def test_absent_approvers_confirmed_or_potential(w):
    hr = api(w['hr'].token)
    assert hr.post('/api/v1/workflow/groups', {'name': 'Finance approvers', 'userIds': [w['named_l'].user_id]}).status_code == 201
    _leave(w['c'], w['mgr'], _day(7), _day(9), 'approved')                         # line manager, next week
    _leave(w['c'], w['head'], _day(3), _day(3), 'pending')                         # department head, still waiting
    _leave(w['c'], w['named'], _day(40), _day(41), 'approved')                     # beyond 30 days
    _leave(w['c'], w['plain'], _day(2), _day(2), 'approved')                       # approves nothing
    _leave(w['c'], w['mgr'], _day(1), _day(1), 'approved', half_day=LeaveRequest.HalfDay.values[0])   # a half day
    _leave(w['c'], w['head'], _day(5), _day(5), 'rejected')
    d = hr.get('/api/v1/workflow/absences').json()
    assert d['days'] == 30 and d['from'] == npt_today().isoformat()
    rows = {r['name']: r for r in d['absences']}
    assert set(rows) == {w['mgr_l'].email, w['head_l'].email}
    m = rows[w['mgr_l'].email]
    assert (m['state'], m['from'], m['to'], m['days']) == ('confirmed', _day(7).isoformat(), _day(9).isoformat(), 3)
    assert m['approves'] == ['Line manager of 1 person'] and m['delegate'] is None
    h = rows[w['head_l'].email]
    assert h['state'] == 'potential' and 'Head of FIN' in h['approves'] and 'Line manager of 1 person' in h['approves']
    later = {r['name'] for r in hr.get('/api/v1/workflow/absences', {'days': 60}).json()['absences']}
    assert w['named_l'].email in later
    assert next(r for r in hr.get('/api/v1/workflow/absences', {'days': 60}).json()['absences']
                if r['name'] == w['named_l'].email)['approves'] == ['Group Finance approvers']
    assert hr.get('/api/v1/workflow/absences', {'days': 0}).status_code == 400
    for path in ('/api/v1/workflow/absences', '/api/v1/workflow/delegates/history'):
        assert api(w['mgr_l'].token).get(path).status_code == 403


def test_hr_sets_and_ends_a_replacement(w):
    hr = api(w['hr'].token)
    _leave(w['c'], w['mgr'], _day(0), _day(4), 'approved')
    waiting = file_leave(w['c'], w['worker'], _day(10).isoformat())['instanceId']        # waits for the line manager
    assert waiting not in _inbox(w['plain_l'])
    r = hr.post('/api/v1/workflow/delegates', {'userId': w['mgr_l'].user_id, 'delegateId': w['plain_l'].user_id,
                                               'from': _day(0).isoformat(), 'to': _day(4).isoformat(), 'note': 'On leave'})
    assert r.status_code == 201
    did = r.json()['id']
    # The waiting request goes to the replacement at once, and the manager, away, no longer gets it.
    assert waiting in _inbox(w['plain_l']) and waiting not in _inbox(w['mgr_l'])
    row = next(x for x in hr.get('/api/v1/workflow/absences').json()['absences'] if x['name'] == w['mgr_l'].email)
    assert row['delegate'] == {'delegationId': did, 'id': w['plain_l'].user_id, 'name': w['plain_l'].email,
                               'from': _day(0).isoformat(), 'to': _day(4).isoformat(), 'covers': True}
    new = file_leave(w['c'], w['worker'], _day(12).isoformat())['instanceId']
    assert new in _inbox(w['plain_l'])
    # Only HR sets one for someone else.
    other = api(w['worker_l'].token).post('/api/v1/workflow/delegates', {'userId': w['mgr_l'].user_id,
                                                                         'delegateId': w['worker_l'].user_id,
                                                                         'from': _day(0).isoformat(), 'to': _day(1).isoformat()})
    assert other.status_code == 403
    # End substitution: routing stops from that moment.
    assert Client().delete(f'/api/v1/workflow/delegates/{did}',
                           HTTP_AUTHORIZATION=f"Bearer {w['hr'].token}").json() == {'ok': True}
    assert waiting not in _inbox(w['plain_l']) and new not in _inbox(w['plain_l'])
    hist = hr.get('/api/v1/workflow/delegates/history').json()['delegations']
    assert len(hist) == 1 and hist[0]['state'] == 'cancelled' and hist[0]['setBy'] == w['hr'].email
    assert (hist[0]['userId'], hist[0]['delegateId'], hist[0]['note']) == (w['mgr_l'].user_id, w['plain_l'].user_id, 'On leave')
    assert hist[0]['endedAt'] is not None
    assert service.get_instance(waiting)['state'] == 'pending'
