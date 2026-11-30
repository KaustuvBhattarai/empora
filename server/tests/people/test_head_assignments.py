"""Branch manager and department head appointments (docs/rigo-parity CH-8): requested, decided by the approval chain,
the head in force written to the branch or unit (acting before regular), completion, history and the timeline."""
from datetime import timedelta

from empora.core.clock import npt_today
from empora.people import heads as H
from empora.workflow import services as wf
from empora.workflow.flows import department_head
from tests.support.sql import execute, one

from .test_api_people import setup


def _inst(kind, id_):
    if kind == 'head_completion':   # each completion request has its own approval
        id_ = str(one('SELECT completion_ref FROM head_assignment WHERE id = %s', [id_])['completion_ref'])
    return wf.instance_for_object(kind, id_)['id']


def _head_of(unit_id):
    return str(one('SELECT head_employee_id FROM org_unit WHERE id = %s', [unit_id])['head_employee_id'] or '')


def test_an_acting_head_takes_over_on_the_start_date_and_the_regular_head_resumes(world):
    a, s = setup(world)          # Engineering is created with Ram as its head: a regular appointment from today
    w = world
    dept = s['dept']
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [dept, w.sita_id])
    today = npt_today()
    listed = a['hr'].get('/people/heads', scope='unit').json()['heads']
    assert [(h['employeeId'], h['kind'], h['state']) for h in listed] == [(w.ram_id, 'regular', 'in_force')]

    # A second regular head for the same department and dates is refused.
    dup = a['hr'].post('/people/heads', {'scope': 'unit', 'orgUnitId': dept, 'employeeId': w.peer_id, 'kind': 'regular',
                                         'startDate': today.isoformat()})
    assert dup.status_code == 409 and dup.json()['error'].startswith('already assigned')

    end = today + timedelta(days=5)
    r = a['hr'].post('/people/heads', {'scope': 'unit', 'orgUnitId': dept, 'employeeId': w.peer_id, 'kind': 'acting',
                                       'reason': 'Ram on leave', 'startDate': today.isoformat(), 'endDate': end.isoformat(),
                                       'letterNo': 'HR/081/12'})
    assert r.status_code == 201, r.json()
    hid = r.json()['id']
    assert _head_of(dept) == w.ram_id                                   # nothing changes while it waits
    assert wf.decide(w.hr2, _inst('head_assignment', hid), 'approve') == 'approved'
    assert _head_of(dept) == w.peer_id
    assert department_head(w.sita_id, today) == w.peer_id              # the acting head approves for the department

    # After the end date the regular head resumes.
    H.sync_all(end + timedelta(days=1))
    assert _head_of(dept) == w.ram_id

    # The appointment is on the person's timeline (Rigo's Assignment).
    ev = next(e for e in a['hr'].get(f'/people/{w.peer_id}/career').json()['events'] if e['kind'] == 'head_assignment')
    assert (ev['category'], ev['label'], ev['endDate']) == ('assignment', 'Department head (acting)', end.isoformat())
    assert [e['kind'] for e in a['hr'].get(f'/people/{w.peer_id}/career', category='assignment').json()['events']] == [
        'head_assignment']


def test_a_rejected_request_changes_nothing_and_completion_follows_the_chain(world):
    a, s = setup(world)
    w = world
    today = npt_today()
    r = a['hr'].post('/people/heads', {'scope': 'branch', 'branchId': s['branch2'], 'employeeId': w.sita_id,
                                       'kind': 'regular', 'startDate': today.isoformat()})
    assert r.status_code == 201
    hid = r.json()['id']
    # While it waits it can be changed or withdrawn; others cannot see the list.
    assert a['hr'].patch(f'/people/heads/{hid}', {'scope': 'branch', 'branchId': s['branch2'], 'employeeId': w.sita_id,
                                                  'kind': 'regular', 'startDate': today.isoformat(),
                                                  'note': 'From the board meeting'}).json() == {'ok': True}
    assert a['sita'].get('/people/heads').status_code == 403
    assert wf.decide(w.hr2, _inst('head_assignment', hid), 'reject', reason='Not yet') == 'rejected'
    assert one('SELECT head_employee_id FROM branch WHERE id = %s', [s['branch2']])['head_employee_id'] is None
    hist = a['hr'].get('/people/heads', view='history').json()['heads']
    assert [(h['id'], h['state']) for h in hist] == [(hid, 'rejected')]

    # Appoint, approve, then end it: the end waits for its own approval.
    start, end = today - timedelta(days=3), today - timedelta(days=1)
    hid = a['hr'].post('/people/heads', {'scope': 'branch', 'branchId': s['branch2'], 'employeeId': w.sita_id,
                                         'kind': 'regular', 'startDate': start.isoformat()}).json()['id']
    wf.decide(w.hr2, _inst('head_assignment', hid), 'approve')
    assert str(one('SELECT head_employee_id FROM branch WHERE id = %s', [s['branch2']])['head_employee_id']) == w.sita_id
    assert a['hr'].post(f'/people/heads/{hid}/complete', {'endDate': end.isoformat(), 'note': 'Moved on'}).json() == {'ok': True}
    row = next(h for h in a['hr'].get('/people/heads', scope='branch').json()['heads'] if h['id'] == hid)
    assert row['state'] == 'completion_requested' and row['completionEnd'] == end.isoformat()
    # A rejected completion leaves the appointment as it was; it can be asked again.
    assert wf.decide(w.hr2, _inst('head_completion', hid), 'reject', reason='Not yet') == 'rejected'
    row = next(h for h in a['hr'].get('/people/heads', scope='branch').json()['heads'] if h['id'] == hid)
    assert (row['state'], row['endDate'], row['completionEnd']) == ('in_force', None, None)
    assert a['hr'].post(f'/people/heads/{hid}/complete', {'endDate': end.isoformat(), 'note': 'Moved on'}).json() == {'ok': True}
    assert wf.decide(w.hr2, _inst('head_completion', hid), 'approve') == 'approved'
    assert one('SELECT head_employee_id FROM branch WHERE id = %s', [s['branch2']])['head_employee_id'] is None
    row = next(h for h in a['hr'].get('/people/heads', view='history').json()['heads'] if h['id'] == hid)
    assert (row['status'], row['state'], row['endDate'], row['note']) == ('completed', 'ended', end.isoformat(), 'Moved on')


def test_withdrawing_a_request_and_org_structure_edits(world):
    a, s = setup(world)
    w = world
    today = npt_today().isoformat()
    hid = a['hr'].post('/people/heads', {'scope': 'unit', 'orgUnitId': s['team'], 'employeeId': w.sita_id,
                                         'kind': 'acting', 'startDate': today}).json()['id']
    assert a['hr'].delete(f'/people/heads/{hid}').json() == {'ok': True}
    assert wf.instance_for_object('head_assignment', hid)['state'] == 'cancelled'
    assert a['hr'].delete(f'/people/heads/{hid}').status_code == 409
    # A head set on Org structure is a regular appointment; changing it ends the earlier one.
    assert a['hr'].patch(f"/people/structure/units/{s['dept']}", {'headEmployeeId': w.peer_id}).status_code == 200
    cur = a['hr'].get('/people/heads', scope='unit').json()['heads']
    assert [(h['employeeId'], h['kind']) for h in cur if h['placeId'] == s['dept']] == [(w.peer_id, 'regular')]
    assert _head_of(s['dept']) == w.peer_id
