"""
My team (CH-16): a manager's direct reports, the branch and the department (with the units below it) a person heads,
their own manager's card, and nothing for someone who manages no one.
"""
from tests.support.sql import execute, one
from tests.web.factories import make_employee

from .conftest import Api


def _team(api, **q):
    r = api.get('/people/my-team', **q)
    assert r.status_code == 200, r.json()
    return r.json()


def _names(body):
    return [p['name_en'] for p in body['people']]


def test_direct_reports_manager_card_and_nobody_for_a_non_manager(world):
    ram, sita = Api(world.ram), Api(world.sita)
    d = _team(ram)
    assert d['view'] == 'direct' and _names(d) == ['Sita Sharma']
    assert d['counts'] == {'direct': 1, 'branch': 0, 'department': 0, 'proxied': 0}
    assert d['manager'] is None
    row = d['people'][0]
    for key in ('id', 'emp_code', 'designation', 'branch_name', 'unit_name', 'work_email', 'work_phone', 'manager_name',
                'today_status', 'first_in', 'last_out'):
        assert key in row, key
    assert row['manager_id'] == world.ram_id

    # Sita manages no one: every view is empty, even when asked for; her manager's card is Ram.
    s = _team(sita, view='branch')
    assert s['counts'] == {'direct': 0, 'branch': 0, 'department': 0, 'proxied': 0} and s['people'] == []
    assert s['manager']['id'] == world.ram_id and s['manager']['name_en'] == 'Ram Bahadur'
    assert sita.get('/people/my-team', view='everyone').status_code == 400


def test_a_branch_head_sees_the_whole_branch_and_a_department_head_the_units_below(world):
    execute('UPDATE branch SET head_employee_id = %s WHERE id = %s', [world.peer_id, world.branch_id])
    head = Api(world.peer)   # an employee account: heading the branch makes them a manager
    b = _team(head, view='branch')
    assert _names(b) == ['Ram Bahadur', 'Sita Sharma'] and b['counts']['branch'] == 2
    assert _names(_team(head, view='branch', q='sita')) == ['Sita Sharma']
    assert _team(head, view='branch', q='E002')['people'][0]['name_en'] == 'Ram Bahadur'

    co = world.company.id
    dept = one("INSERT INTO org_unit (company_id, kind, code, name_en, head_employee_id) VALUES (%s, 'department', 'OPS', 'Operations', %s) "
               'RETURNING id', [co, world.ram_id])['id']
    team = one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'team', 'OPS-1', 'Floor', %s) RETURNING id",
               [co, dept])['id']
    worker = make_employee(world.company, code='E500', name='Hari Floor', branch=world.branch_id, org_unit=team)
    make_employee(world.company, code='E501', name='Gone Person', org_unit=team, status='exited')
    r = _team(Api(world.ram), view='department')
    assert _names(r) == ['Hari Floor'] and r['counts'] == {'direct': 1, 'branch': 0, 'department': 1, 'proxied': 0}
    assert r['people'][0]['id'] == str(worker.id) and r['people'][0]['unit_name'] == 'Floor'
    # The branch head now has Hari too: the branch view follows the assignment's branch.
    assert 'Hari Floor' in _names(_team(head, view='branch'))
