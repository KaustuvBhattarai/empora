"""
The org chart (People > Org chart): the directory's rules apply to it (people.directory), the people.orgChart setting
says who may open the whole chart, heads and acting assignments travel with each node, and HR sees open roles.
"""
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from empora.core.clock import npt_today
from empora.core.errors import ValidationError
from empora.db.models import EmployeeTempAssignment, HiringRequisition
from empora.people import service as ppl
from tests.support.sql import execute, one
from tests.web.factories import make_employee, make_user

from .conftest import Api


def _set(world, key, body):
    r = Api(world.hr).put(f'/settings/{key}', body)
    assert r.status_code == 200, r.json()


def _chart(user):
    r = Api(user).get('/people/org-chart')
    assert r.status_code == 200, r.json()
    return r.json()


def _ids(body):
    return {n['id'] for n in body['nodes']}


def _unit(world, code, name, parent=None, head=None):
    return str(one('INSERT INTO org_unit (company_id, kind, code, name_en, parent_id, head_employee_id) '
                   "VALUES (%s, 'department', %s, %s, %s, %s) RETURNING id", [world.company.id, code, name, parent, head])['id'])


def test_nodes_carry_where_people_sit_and_who_heads_what(world):
    unit = _unit(world, 'WEB', 'Web', head=world.ram_id)
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id IN (%s, %s)', [unit, world.sita_id, world.ram_id])
    execute("UPDATE employee SET functional_title = 'Team lead' WHERE id = %s", [world.ram_id])
    today = npt_today()
    EmployeeTempAssignment.objects.create(company=world.company, employee_id=world.sita_id, kind='acting', designation='Head of QA',
                                          start_date=today - timedelta(days=1), end_date=today + timedelta(days=3))
    body = _chart(world.sita)
    assert body['chartAllowed'] is True and 'openRoles' not in body
    nodes = {n['id']: n for n in body['nodes']}
    ram, sita = nodes[world.ram_id], nodes[world.sita_id]
    assert {'org_unit_id', 'branch_id', 'branch_name', 'functional_title', 'temp_assignment', 'is_head', 'parent_id'} <= set(ram)
    assert ram['is_head'] is True and ram['head_of'] == 'Web' and ram['head_acting'] is False
    assert ram['functional_title'] == 'Team lead' and ram['branch_name'] == 'Kathmandu' and ram['org_unit_id'] == unit
    assert sita['is_head'] is False and sita['parent_id'] == world.ram_id == sita['manager_id']
    assert sita['temp_assignment']['kind'] == 'acting' and sita['temp_assignment']['label'] == 'Head of QA'


def test_a_hidden_manager_leaves_the_chart_and_their_reports_hang_under_the_next_one_up(world):
    boss = make_employee(world.company, code='E900', name='Big Boss', branch=world.branch_id)
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [boss.id, world.ram_id])
    _set(world, 'people.directory', {'hiddenEmployeeIds': [world.ram_id]})
    body = _chart(world.peer)
    assert world.ram_id not in _ids(body) and world.ram_id not in str(body)
    sita = next(n for n in body['nodes'] if n['id'] == world.sita_id)
    assert sita['manager_id'] is None and sita['parent_id'] == str(boss.id)
    # HR sees everyone; Sita still sees her own manager.
    assert world.ram_id in _ids(_chart(world.hr))
    assert world.ram_id in _ids(_chart(world.sita))


def test_department_visibility_and_hidden_fields(world):
    a, b = _unit(world, 'A', 'Alpha'), _unit(world, 'B', 'Beta')
    for emp, unit in ((world.sita_id, a), (world.ram_id, a), (world.peer_id, b)):
        execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [unit, emp])
    execute("UPDATE employee SET designation = 'Clerk' WHERE id = %s", [world.ram_id])
    _set(world, 'people.directory', {'visibility': 'department', 'fields': ['name', 'department']})
    body = _chart(world.sita)
    assert _ids(body) == {world.sita_id, world.ram_id}
    ram = next(n for n in body['nodes'] if n['id'] == world.ram_id)
    assert ram['designation'] is None and ram['branch_name'] is None and ram['has_avatar'] is False and ram['unit_name'] == 'Alpha'
    # Her own node is in full.
    assert next(n for n in body['nodes'] if n['id'] == world.sita_id)['branch_name'] == 'Kathmandu'


def test_with_the_directory_off_a_person_sees_their_own_reporting_line(world):
    _set(world, 'people.directory', {'enabled': False})
    assert _ids(_chart(world.sita)) == {world.sita_id, world.ram_id}
    assert _ids(_chart(world.ram)) == {world.sita_id, world.ram_id}
    assert _ids(_chart(world.peer)) == {world.peer_id}


def test_every_node_opens_its_card(world):
    far_branch = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id",
                         [world.company.id])['id'])
    make_employee(world.company, code='E500', name='Far Away', branch=far_branch)
    _set(world, 'people.directory', {'visibility': 'branch', 'hiddenEmployeeIds': [world.peer_id]})
    for user in (world.sita, world.ram, world.peer):
        api = Api(user)
        for n in _chart(user)['nodes']:
            assert api.get(f'/people/{n["id"]}/card').status_code == 200, (user.name, n['name_en'])


@pytest.mark.parametrize('audience, sita_all, ram_all', [('everyone', True, True), ('managers_hr', False, True), ('hr', False, False)])
def test_the_audience_setting(world, audience, sita_all, ram_all):
    _set(world, 'people.orgChart', {'audience': audience})
    for user, whole in ((world.sita, sita_all), (world.ram, ram_all)):
        body = _chart(user)
        assert body['chartAllowed'] is whole
        assert (world.peer_id in _ids(body)) is whole
        assert {world.sita_id, world.ram_id} <= _ids(body)      # the approvals' team clash still finds the team
    hr = _chart(world.hr)
    assert hr['chartAllowed'] is True and world.peer_id in _ids(hr)
    me = Api(world.sita).get('/auth/me').json()['user']
    assert me['orgChart'] is sita_all


def test_the_audience_setting_is_validated_and_hr_only(world):
    assert Api(world.hr).put('/settings/people.orgChart', {'audience': 'nobody'}).status_code == 400
    assert Api(world.sita).put('/settings/people.orgChart', {'audience': 'hr'}).status_code == 403
    listed = next(s for s in Api(world.hr).get('/settings').json()['settings'] if s['key'] == 'people.orgChart')
    assert listed['value'] == {'audience': 'everyone'} and listed['description']
    with pytest.raises(ValidationError):
        from empora.company_settings.service import parse_setting
        parse_setting('people.orgChart', {'audience': 'all'})


def _requisition(world, title, unit, headcount=2, filled=0, status='approved'):
    return str(HiringRequisition.objects.create(company=world.company, raised_by_id=world.hr.id, title=title, designation=title,
                                                org_unit_id=unit, headcount=headcount, filled=filled, status=status,
                                                justification='growth').id)


def test_open_roles_for_hr_anchored_under_the_nearest_head(world):
    top = _unit(world, 'ENG', 'Engineering', head=world.ram_id)
    web = _unit(world, 'WEB', 'Web', parent=top)
    lone = _unit(world, 'OPS', 'Operations')
    near = _requisition(world, 'Frontend engineer', web)
    far = _requisition(world, 'Ops analyst', lone, headcount=1)
    _requisition(world, 'Filled role', web, headcount=1, filled=1)
    _requisition(world, 'Pending role', web, status='pending')
    roles = {r['id']: r for r in _chart(world.hr)['openRoles']}
    assert set(roles) == {near, far}
    assert roles[near]['anchor_id'] == world.ram_id and roles[near]['open'] == 2 and roles[near]['title'] == 'Frontend engineer'
    assert roles[far]['anchor_id'] is None and roles[far]['unit_name'] == 'Operations'
    assert 'openRoles' not in _chart(world.ram)


def test_other_companies_see_nothing_of_this_one(world):
    body = _chart(world.foreign_hr)
    assert body['nodes'] == [] and body['openRoles'] == []
    assert world.sita_id not in str(body)


@pytest.mark.django_db
def test_the_chart_does_not_query_per_person(world):
    _requisition(world, 'Analyst', _unit(world, 'X', 'X', head=world.ram_id))

    def count(user):
        with CaptureQueriesContext(connection) as q:
            ppl.org_chart(user)
        return len(q)
    before = {u: count(getattr(world, u)) for u in ('hr', 'sita')}
    for i in range(6):
        e = make_employee(world.company, code=f'N{i:03d}', name=f'New Person {i}', branch=world.branch_id, manager=world.ram_id)
        make_user(world.company, roles=['employee'], employee=e, email=f'n{i}@chart.test')
    assert {u: count(getattr(world, u)) for u in ('hr', 'sita')} == before
