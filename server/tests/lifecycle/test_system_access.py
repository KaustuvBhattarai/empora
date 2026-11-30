"""
System access register (docs/rigo-parity/02-core-hr-events.md EV-28): HR keeps systems (with an owner), roles and
access groups; giving or removing access waits for the system's owner; the log shows who asked and who decided; an
exit's "remove system access" task lists what the person holds and asks every owner to remove it.
"""
from datetime import date

import pytest

from empora.workflow.services import decide, inbox_for
from tests.people.conftest import Api, build_world
from tests.support.sql import one


@pytest.fixture
def w(db):
    return build_world(join_days_ago=200)


@pytest.fixture
def a(w):
    return {k: Api(getattr(w, k)) for k in ('hr', 'sita', 'ram', 'peer', 'foreign_hr')}


def _setup(a, owner_id):
    tally = a['hr'].post('/access/systems', {'name': 'Tally', 'description': 'Accounting', 'ownerUserId': owner_id}).json()['id']
    user = a['hr'].post(f'/access/systems/{tally}/roles', {'name': 'User'}).json()['id']
    approver = a['hr'].post(f'/access/systems/{tally}/roles', {'name': 'Approver'}).json()['id']
    email = a['hr'].post('/access/systems', {'name': 'Email'}).json()['id']          # no owner: HR decides
    return tally, user, approver, email


def _instance(row_id: str) -> str:
    return str(one('SELECT workflow_instance_id AS i FROM employee_access WHERE id = %s', [row_id])['i'])


def test_giving_access_waits_for_the_owner_and_the_log_shows_who_asked_and_who_decided(w, a):
    tally, user, approver, email = _setup(a, str(w.ram.id))
    assert a['hr'].post('/access/systems', {'name': 'tally'}).status_code == 409
    assert a['sita'].get('/access/systems').status_code == 403
    assert a['foreign_hr'].get('/access/systems').json() == {'systems': [], 'groups': []}

    r = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally, 'roleId': user,
                                          'reason': 'Joins accounts'})
    assert r.status_code == 201, r.content
    [rid] = r.json()['ids']
    assert a['hr'].get(f'/access/employees/{w.sita_id}').json()['holds'] == []          # not until the owner approves
    assert a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally,
                                             'roleId': user}).status_code == 409   # already waiting
    # The owner has it in the inbox; HR does not (the step names the owner), and cannot decide it.
    assert [i['objectId'] for i in inbox_for(w.ram) if i['objectType'] == 'access_change'] == [rid]
    assert [i for i in inbox_for(w.hr) if i['objectType'] == 'access_change'] == []
    summary = next(i for i in inbox_for(w.ram) if i['objectId'] == rid)['summary']
    assert summary['headline'] == 'Give access to Tally as User' and 'Sita Sharma' in summary['detail']
    with pytest.raises(Exception):
        decide(w.hr, _instance(rid), 'approve')
    assert decide(w.ram, _instance(rid), 'approve') == 'approved'
    [held] = a['hr'].get(f'/access/employees/{w.sita_id}').json()['holds']
    assert (held['system_name'], held['role_name'], held['decided_by_name']) == ('Tally', 'User', w.ram.name)
    assert a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally,
                                             'roleId': user}).json() == {'error': 'Tally as User: already has it'}

    # The owner rejects the approver role: nothing changes, and the reason is kept.
    rid2 = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally,
                                             'roleId': approver}).json()['ids'][0]
    assert decide(w.ram, _instance(rid2), 'reject', reason='Not in the role') == 'rejected'
    assert len(a['hr'].get(f'/access/employees/{w.sita_id}').json()['holds']) == 1
    # A system with no owner goes to HR; a role of another system is refused.
    assert a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': email,
                                             'roleId': user}).status_code == 400
    rid3 = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': email}).json()['ids'][0]
    assert [i['objectId'] for i in inbox_for(w.hr2) if i['objectType'] == 'access_change'] == [rid3]   # not who asked

    log = {r['id']: r for r in a['hr'].get('/access/log').json()['log']}
    assert (log[rid]['requested_by_name'], log[rid]['decided_by_name'], log[rid]['status']) == (w.hr.name, w.ram.name, 'approved')
    assert (log[rid2]['status'], log[rid2]['decision_note'], log[rid2]['decided_by_name']) == ('rejected', 'Not in the role', w.ram.name)
    assert log[rid3]['status'] == 'pending' and log[rid3]['decided_by_name'] is None
    assert a['ram'].get('/access/log').status_code == 403
    # The owner's tracker lists the changes to their systems only.
    assert {r['id'] for r in a['ram'].get('/access/requests').json()['requests']} == {rid, rid2}
    assert a['peer'].get('/access/requests').status_code == 403
    # Who asked (or HR) withdraws a waiting change.
    assert a['sita'].post(f'/access/requests/{rid3}/cancel').status_code == 403
    assert a['hr'].post(f'/access/requests/{rid3}/cancel').json() == {'ok': True}
    assert one('SELECT state FROM workflow_instance WHERE id = %s', [_instance(rid3)])['state'] == 'cancelled'
    # Another company cannot see or ask for this person.
    assert a['foreign_hr'].get(f'/access/employees/{w.sita_id}').status_code == 404
    assert a['foreign_hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally}).status_code == 404
    # The manager sees the access check of their report; a colleague does not.
    assert a['ram'].get(f'/access/employees/{w.sita_id}').status_code == 200
    assert a['peer'].get(f'/access/employees/{w.sita_id}').status_code == 403
    # A system people had cannot be deleted, only switched off; then nobody is given it.
    assert a['hr'].delete(f'/access/systems/{tally}').status_code == 409
    assert a['hr'].delete(f'/access/roles/{user}').status_code == 409
    assert a['hr'].patch(f'/access/systems/{tally}', {'active': False}).json() == {'ok': True}
    assert a['hr'].post('/access/requests', {'employeeId': w.ram_id, 'action': 'grant', 'systemId': tally}).status_code == 409
    audits = one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'employee_access'")['n']
    assert audits == 6       # three asked, one approved, one rejected, one withdrawn


def test_an_access_group_asks_for_each_role_and_skips_what_the_person_has(w, a):
    tally, user, approver, email = _setup(a, str(w.ram.id))
    email_user = a['hr'].post(f'/access/systems/{email}/roles', {'name': 'Mailbox'}).json()['id']
    g = a['hr'].post('/access/groups', {'name': 'Accountant', 'roleIds': [user, email_user]}).json()['id']
    assert a['hr'].post('/access/groups', {'name': 'Bad', 'roleIds': ['00000000-0000-7000-8000-00000000ffff']}).status_code == 400
    groups = a['hr'].get('/access/systems').json()['groups']
    assert [(x['name'], sorted(r['name'] for r in x['roles'])) for x in groups] == [('Accountant', ['Mailbox', 'User'])]
    first = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally, 'roleId': user}).json()
    decide(w.ram, _instance(first['ids'][0]), 'approve')
    r = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'groupId': g}).json()
    assert len(r['ids']) == 1 and r['skipped'] == ['Tally as User: already has it']
    assert one('SELECT group_id FROM employee_access WHERE id = %s', [r['ids'][0]])['group_id'] is not None
    assert a['hr'].delete(f'/access/roles/{email_user}').status_code == 409        # a group and a request use it
    assert a['hr'].delete(f'/access/groups/{g}').json() == {'ok': True}           # the request keeps its system and role
    assert one('SELECT role_id FROM employee_access WHERE id = %s', [r['ids'][0]])['role_id'] is not None
    # The owner asking for their own system (here, as Sita's manager): HR decides, not the owner.
    own = a['ram'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally, 'roleId': approver})
    assert own.status_code == 201, own.content
    oid = own.json()['ids'][0]
    assert oid in [i['objectId'] for i in inbox_for(w.hr)]
    assert oid not in [i['objectId'] for i in inbox_for(w.ram)]


def test_an_exit_lists_the_systems_held_and_asks_every_owner_to_remove_them(w, a):
    tally, user, approver, email = _setup(a, str(w.ram.id))
    rid = a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'grant', 'systemId': tally, 'roleId': user}).json()['ids'][0]
    decide(w.ram, _instance(rid), 'approve')
    case = str(one("INSERT INTO lifecycle_case (company_id, employee_id, kind, anchor_date) VALUES (%s, %s, 'offboarding', %s) "
                   "RETURNING id", [w.company.id, w.sita_id, date.today()])['id'])
    one("INSERT INTO lifecycle_task (case_id, company_id, employee_id, title, assignee_type) "
        "VALUES (%s, %s, %s, 'Return laptop and devices; remove email and system access', 'hr') RETURNING id",
        [case, w.company.id, w.sita_id])
    one("INSERT INTO lifecycle_task (case_id, company_id, employee_id, title, assignee_type) "
        "VALUES (%s, %s, %s, 'Exit interview', 'hr') RETURNING id", [case, w.company.id, w.sita_id])

    def task():
        tasks = a['hr'].get(f'/lifecycle/cases/{case}').json()['tasks']
        assert 'systems' not in next(t for t in tasks if t['title'] == 'Exit interview')
        return next(t for t in tasks if 'system access' in t['title'])
    assert [(s['system_name'], s['role_name'], s['removal_asked']) for s in task()['systems']] == [('Tally', 'User', False)]
    assert a['ram'].post(f'/access/employees/{w.sita_id}/revoke-all').status_code == 403
    r = a['hr'].post(f'/access/employees/{w.sita_id}/revoke-all', {'reason': 'Leaving'})
    assert r.status_code == 201 and len(r.json()['ids']) == 1
    assert task()['systems'][0]['removal_asked'] is True
    assert a['hr'].post(f'/access/employees/{w.sita_id}/revoke-all').json() == {'ids': []}   # already asked
    summary = next(i for i in inbox_for(w.ram) if i['objectId'] == r.json()['ids'][0])['summary']
    assert summary['headline'] == 'Remove access to Tally as User' and summary['note'] == 'Leaving'
    decide(w.ram, _instance(r.json()['ids'][0]), 'approve')
    assert task()['systems'] == []
    # Removing what someone does not have is refused.
    assert a['hr'].post('/access/requests', {'employeeId': w.sita_id, 'action': 'revoke', 'systemId': tally,
                                             'roleId': user}).json() == {'error': 'Tally as User: does not have it'}
    assert [h['employee_id'] for h in a['hr'].get(f'/access/systems/{tally}/holders').json()['holders']] == []
