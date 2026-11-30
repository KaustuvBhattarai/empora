"""
Access authority (CH-15): HR names a time-office clerk who may file leave and corrections for one worker. The clerk
files for that worker only, each filing says who filed it (inbox and audit log), the clerk never decides what they
filed, and removing the proxy stops access at once.
"""
from datetime import timedelta

import pytest

from empora.core import auth
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError
from empora.workflow import service as wf
from tests.support.sql import execute, one

from .helpers import Api

L = '/api/v1/leave'


def _clerk(world):
    co = world.company
    emp = one("INSERT INTO employee (company_id, emp_code, name_en, designation) VALUES (%s, 'TO1', 'Tika Office', 'Time office clerk') "
              'RETURNING id', [co])['id']
    login = world.login_as(['employee'], str(emp))
    return str(emp), login, Api(login.token)


def test_a_named_clerk_files_for_one_worker_only_and_never_decides_it(world):
    sita, ram = world.demo['sita'], world.demo['ram']
    clerk_id, clerk_login, clerk = _clerk(world)
    assert world.hr.post(f'{L}/adjust', {'employeeId': sita, 'leaveTypeId': world.t('HOME'), 'deltaDays': 10,
                                         'reason': 'opening balance', 'kind': 'allocation'}).status_code == 201
    leave = {'employeeId': sita, 'leaveTypeId': world.t('HOME'), 'from': '2026-09-21', 'to': '2026-09-21', 'reason': 'sent word'}
    # Not a proxy yet: refused, and My team shows nobody.
    assert clerk.post(f'{L}/requests', leave).status_code == 403

    added = world.hr.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': clerk_id, 'scopes': ['leave', 'attendance']})
    assert added.status_code == 201, added.json()
    p = added.json()['proxy']
    assert p['name_en'] == 'Tika Office' and p['designation'] == 'Time office clerk' and p['current'] is True
    assert p['scopes'] == ['leave', 'attendance'] and p['from'] == npt_today().isoformat() and p['to'] is None
    assert world.hr.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': clerk_id}).status_code == 409
    assert world.hr.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': sita}).status_code == 400
    assert world.sita.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': clerk_id}).status_code == 403
    assert world.hr.get(f'/api/v1/people/{sita}/proxies').json()['proxies'][0]['added_by_name']

    mine = clerk.get('/api/v1/me/proxied').json()['people']
    assert [(x['id'], x['scopes']) for x in mine] == [(sita, ['leave', 'attendance'])]
    team = clerk.get('/api/v1/people/my-team').json()
    assert team['view'] == 'proxied' and team['counts']['proxied'] == 1 and team['people'][0]['scopes'] == ['leave', 'attendance']

    # Leave and a correction for Sita; nothing for Ram; no overtime (not in the scopes).
    made = clerk.post(f'{L}/requests', leave)
    assert made.status_code == 201, made.json()
    day = (npt_today() - timedelta(days=1)).isoformat()
    fix = clerk.post('/api/v1/regularisation', {'employeeId': sita, 'localDate': day, 'kind': 'missed_punch',
                                                 'punchTime': f'{day}T12:15:00.000Z', 'punchDirection': 'out', 'reason': 'forgot'})
    assert fix.status_code == 201, fix.json()
    assert clerk.post(f'{L}/requests', {**leave, 'employeeId': ram}).status_code == 403
    assert clerk.post('/api/v1/ot/requests', {'employeeId': sita, 'localDate': day, 'requestedMin': 60}).status_code == 403

    # The audit log marks the filings; the inbox card says who filed it.
    a = one("SELECT actor_id, after FROM audit_log WHERE table_name = 'leave_request' AND row_id = %s AND action = 'create'",
            [made.json()['id']])
    assert str(a['actor_id']) == clerk_login.user_id and a['after']['asProxy'] is True and a['after']['employeeId'] == sita
    assert one("SELECT after FROM audit_log WHERE table_name = 'regularisation_request' AND row_id = %s",
               [fix.json()['id']])['after']['asProxy'] is True
    inst_id = str(one('SELECT workflow_instance_id FROM leave_request WHERE id = %s', [made.json()['id']])['workflow_instance_id'])

    # The clerk never decides it, even with an administrator's role.
    inst = wf.get_instance(inst_id)
    assert wf.maker_users(inst) == {clerk_login.user_id}
    execute("UPDATE app_user SET roles = '{employee,admin}' WHERE id = %s", [clerk_login.user_id])
    as_admin = auth.resolve_session(clerk_login.token)
    assert wf.can_act(as_admin, inst) is False
    with pytest.raises(ForbiddenError):
        wf.decide(as_admin, inst_id, 'approve')
    execute("UPDATE app_user SET roles = '{employee}' WHERE id = %s", [clerk_login.user_id])

    # Removing the proxy stops access at once; the row stays as history.
    row = world.hr.get(f'/api/v1/people/{sita}/proxies').json()['proxies'][0]
    assert world.hr.c.delete(f'/api/v1/people/{sita}/proxies/{row["id"]}', **world.hr.h).status_code == 200
    assert clerk.post(f'{L}/requests', {**leave, 'from': '2026-09-22', 'to': '2026-09-22'}).status_code == 403
    assert clerk.get('/api/v1/me/proxied').json()['people'] == []
    gone = world.hr.get(f'/api/v1/people/{sita}/proxies').json()['proxies'][0]
    assert gone['state'] == 'removed' and gone['removed_by_name'] and gone['current'] is False
    assert world.hr.c.delete(f'/api/v1/people/{sita}/proxies/{row["id"]}', **world.hr.h).status_code == 409
    # Still never put to the clerk to decide; HR can name them again.
    assert wf.maker_users(wf.get_instance(inst_id)) == {clerk_login.user_id}
    assert world.hr.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': clerk_id, 'scopes': ['leave']}).status_code == 201


def test_the_inbox_says_who_filed_a_request(world):
    sita = world.demo['sita']
    clerk_id, _, clerk = _clerk(world)
    world.hr.post(f'{L}/adjust', {'employeeId': sita, 'leaveTypeId': world.t('HOME'), 'deltaDays': 5, 'reason': 'opening balance', 'kind': 'allocation'})
    world.hr.post(f'/api/v1/people/{sita}/proxies', {'proxyEmployeeId': clerk_id, 'scopes': ['leave']})
    made = clerk.post(f'{L}/requests', {'employeeId': sita, 'leaveTypeId': world.t('HOME'), 'from': '2026-09-21', 'to': '2026-09-21',
                                        'reason': 'sent word'})
    assert made.status_code == 201, made.json()
    own = world.sita.post(f'{L}/requests', {'leaveTypeId': world.t('HOME'), 'from': '2026-09-23', 'to': '2026-09-23', 'reason': 'mine'})
    assert own.status_code == 201
    ram = auth.resolve_session(world.ram.h['HTTP_AUTHORIZATION'].split()[1])
    items = {i['objectId']: i for i in wf.inbox_for(ram)}
    assert items[made.json()['id']]['summary']['filedBy'] == one('SELECT name FROM app_user WHERE employee_id = %s', [clerk_id])['name']
    assert 'filedBy' not in items[own.json()['id']]['summary']
    single = wf.summarise(wf.get_instance(items[made.json()['id']]['instanceId']))
    assert single == items[made.json()['id']]['summary']
