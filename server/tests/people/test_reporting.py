"""
Managers and reporting (CH-7): the three tabs and their counts, bulk manager changes as one request applied as one
career event per person, Replace a manager, the upload with its check, and the refusals (own manager, loops).
"""
from empora.core.clock import npt_today
from empora.workflow import services as wf
from tests.support.sql import one, rows
from tests.web.factories import make_employee, make_user, set_safeguards

from .conftest import Api

R = '/people/reporting'


def _list(api, **q):
    r = api.get(R, **q)
    assert r.status_code == 200, r.json()
    return r.json()


def _manager_on(employee_id, day):
    r = one('SELECT manager_id FROM employee_assignment WHERE employee_id = %s AND valid @> %s::date', [employee_id, day])
    return str(r['manager_id']) if r and r['manager_id'] else None


def test_tabs_counts_and_hr_only(world):
    hr = Api(world.hr)
    d = _list(hr)
    # Sita reports to Ram; Ram and the peer have no manager; Ram manages one person.
    assert d['counts'] == {'with': 1, 'without': 2, 'managers': 1}
    row = d['rows'][0]
    assert row['name_en'] == 'Sita Sharma' and row['manager_id'] == world.ram_id and row['manager_name'] == 'Ram Bahadur'
    assert row['since'] and row['branch_name'] == 'Kathmandu'
    assert [r['name_en'] for r in _list(hr, tab='without')['rows']] == ['Peer Person', 'Ram Bahadur']
    m = _list(hr, tab='managers')['rows']
    assert [(r['name_en'], r['reports']) for r in m] == [('Ram Bahadur', 1)]
    assert _list(hr, tab='with', managerId=world.ram_id)['counts']['with'] == 1
    assert _list(hr, tab='without', q='peer')['rows'][0]['emp_code'] == 'E077'
    for who in (world.ram, world.sita):
        assert Api(who).get(R).status_code == 403


def test_bulk_change_applies_one_event_each_and_refuses_self_and_loops(world):
    hr = Api(world.hr)
    today = npt_today().isoformat()
    # Add reports: the peer and Ram report to a new lead from today (maker-checker off in this world).
    lead = make_employee(world.company, code='E900', name='Lead Person', branch=world.branch_id)
    r = hr.post(f'{R}/bulk', {'employeeIds': [world.peer_id, world.ram_id], 'managerId': str(lead.id), 'effectiveDate': today})
    assert r.status_code == 200 and r.json() == {'pending': False, 'applied': 2}, r.json()
    assert _manager_on(world.peer_id, today) == _manager_on(world.ram_id, today) == str(lead.id)
    events = rows("SELECT employee_id, details FROM career_event WHERE kind = 'manager_change' AND effective_date = %s", [today])
    assert sorted(str(e['employee_id']) for e in events) == sorted([world.peer_id, world.ram_id])
    assert _list(hr, tab='managers')['counts']['managers'] == 2

    # Nobody manages themselves; Lead cannot report to Ram, who reports to Lead (a loop through Sita too).
    own = hr.post(f'{R}/bulk', {'employeeIds': [world.ram_id], 'managerId': world.ram_id, 'effectiveDate': today})
    assert own.status_code == 400 and 'own manager' in own.json()['error']
    loop = hr.post(f'{R}/bulk', {'employeeIds': [str(lead.id)], 'managerId': world.sita_id, 'effectiveDate': today})
    assert loop.status_code == 400 and 'reporting to someone who reports to them' in loop.json()['error']
    # HR does not change their own manager.
    hr_emp = make_employee(world.company, code='E901', name='Hr Person')
    hr_self = Api(make_user(world.company, roles=['hr'], employee=hr_emp))
    assert hr_self.post(f'{R}/bulk', {'employeeIds': [str(hr_emp.id)], 'managerId': None, 'effectiveDate': today}).status_code == 403

    # Remove manager.
    gone = hr.post(f'{R}/bulk', {'employeeIds': [world.sita_id], 'managerId': None, 'effectiveDate': today})
    assert gone.status_code == 200 and _manager_on(world.sita_id, today) is None


def test_replace_waits_as_one_request_and_applies_to_every_report_once_approved(world):
    hr, hr2 = Api(world.hr), Api(world.hr2)
    today = npt_today().isoformat()
    worker = make_employee(world.company, code='E700', name='Worker Two', branch=world.branch_id, manager=world.ram_id)
    set_safeguards(world.company, maker_checker=True)
    r = hr.post(f'{R}/replace', {'fromManagerId': world.ram_id, 'toManagerId': world.peer_id, 'effectiveDate': today})
    assert r.status_code == 202 and r.json()['pending'] is True and r.json()['people'] == 2, r.json()
    req = r.json()['requestId']
    # Nothing changes while it waits; a second change for the same people is refused.
    assert _manager_on(world.sita_id, today) == world.ram_id
    again = hr.post(f'{R}/bulk', {'employeeIds': [world.sita_id], 'managerId': None, 'effectiveDate': today})
    assert again.status_code == 409
    inst = one('SELECT id, object_type, steps FROM workflow_instance WHERE object_id = %s', [req])
    assert inst['object_type'] == 'manager_change'
    item = next(i for i in wf.inbox_for(world.hr2) if i['objectId'] == req)
    assert len(item['summary']['changes']) == 2
    # The maker never decides it.
    assert next((i for i in wf.inbox_for(world.hr) if i['objectId'] == req), None) is None
    assert wf.decide(world.hr2, str(inst['id']), 'approve') == 'approved'
    assert _manager_on(world.sita_id, today) == _manager_on(str(worker.id), today) == world.peer_id
    assert one("SELECT count(*) AS n FROM career_event WHERE kind = 'manager_change' AND details->>'managerId' = %s",
               [world.peer_id])['n'] == 2
    assert hr2.get(f'/people/{world.sita_id}/career').status_code == 200


def test_upload_checks_first_and_writes_nothing_on_a_problem(world):
    hr = Api(world.hr)
    today = npt_today().isoformat()
    bad = f'employee_code,manager_code,effective_from\nE077,E002,{today}\nE404,E002,{today}\n'
    r = hr.post(f'{R}/upload', {'csv': bad})
    assert r.status_code == 400
    body = r.json()
    assert [x['errors'] for x in body['rows']] == [[], ['unknown employee code']]
    assert _manager_on(world.peer_id, today) is None
    good = f'employee_code,manager_code,effective_from\nE077,E002,{today}\nE001,,{today}\n'
    check = hr.post(f'{R}/upload', {'csv': good, 'check': True})
    assert check.status_code == 200 and check.json()['check'] is True
    assert [x['managerName'] for x in check.json()['rows']] == ['Ram Bahadur', None]
    assert _manager_on(world.peer_id, today) is None
    done = hr.post(f'{R}/upload', {'csv': good})
    assert done.status_code == 200 and done.json()['applied'] == 2
    assert _manager_on(world.peer_id, today) == world.ram_id and _manager_on(world.sita_id, today) is None
