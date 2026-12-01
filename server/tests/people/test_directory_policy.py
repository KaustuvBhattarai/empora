"""
Directory visibility and fields (AD-12): the fields the directory shows, branch or department colleagues only, the
people and job levels who see everyone, and the hide list. HR always sees everyone in full.
"""
from tests.support.sql import execute, one
from tests.web.factories import make_employee

from .conftest import Api


def _set(world, body):
    r = Api(world.hr).put('/settings/people.directory', body)
    assert r.status_code == 200, r.json()


def _names(api, **q):
    r = api.get('/people/directory', **q)
    assert r.status_code == 200, r.json()
    return sorted(p['name_en'] for p in r.json()['people'])


def _other_branch_person(world):
    br = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [world.company.id])['id'])
    return make_employee(world.company, code='E500', name='Far Away', branch=br)


def test_the_default_shows_everyone_with_every_field(world):
    far = _other_branch_person(world)
    execute("UPDATE employee SET work_phone = '9800000000' WHERE id = %s", [far.id])
    rows = Api(world.sita).get('/people/directory').json()['people']
    assert 'Far Away' in [p['name_en'] for p in rows]
    assert next(p for p in rows if p['name_en'] == 'Far Away')['work_phone'] == '9800000000'


def test_branch_colleagues_and_only_the_listed_fields(world):
    far = _other_branch_person(world)
    execute("UPDATE employee SET work_phone = '9800000000', designation = 'Clerk' WHERE id = %s", [world.ram_id])
    _set(world, {'fields': ['photo', 'name', 'department', 'title'], 'visibility': 'branch'})
    sita = Api(world.sita)
    assert _names(sita) == ['Peer Person', 'Ram Bahadur', 'Sita Sharma']
    ram = next(p for p in sita.get('/people/directory').json()['people'] if p['name_en'] == 'Ram Bahadur')
    assert ram['work_phone'] is None and ram['work_email'] is None and ram['branch_name'] is None
    assert ram['designation'] == 'Clerk'
    # Her own row and one of her reports are shown in full.
    me = next(p for p in sita.get('/people/directory').json()['people'] if p['name_en'] == 'Sita Sharma')
    assert me['branch_name'] == 'Kathmandu'
    # HR still sees everyone, in full.
    hr = Api(world.hr).get('/people/directory').json()['people']
    assert 'Far Away' in [p['name_en'] for p in hr]
    assert next(p for p in hr if p['name_en'] == 'Ram Bahadur')['branch_name'] == 'Kathmandu'
    # The far person's card cannot be opened by URL.
    assert sita.get(f'/people/{far.id}/card').status_code == 404
    assert Api(world.hr).get(f'/people/{far.id}/card').status_code == 200


def test_people_in_the_exception_lists_see_everyone(world):
    _other_branch_person(world)
    _set(world, {'visibility': 'branch', 'seeAllEmployeeIds': [world.sita_id]})
    assert 'Far Away' in _names(Api(world.sita))
    assert 'Far Away' not in _names(Api(world.peer))
    # A job level works the same way.
    lvl = str(one("INSERT INTO job_level (company_id, code, name_en) VALUES (%s, 'CEO', 'Chief Executive Officer') RETURNING id",
                  [world.company.id])['id'])
    execute("UPDATE employee SET job_level = 'Chief Executive Officer' WHERE id = %s", [world.peer_id])
    _set(world, {'visibility': 'branch', 'seeAllLevelIds': [lvl]})
    assert 'Far Away' in _names(Api(world.peer))


def test_hidden_people_are_left_out_for_everyone_but_hr(world):
    _set(world, {'hiddenEmployeeIds': [world.peer_id]})
    sita = Api(world.sita)
    assert 'Peer Person' not in _names(sita)
    assert 'Peer Person' not in _names(sita, search='Peer')
    assert sita.get(f'/people/{world.peer_id}/card').status_code == 404
    assert 'Peer Person' in _names(Api(world.hr))
    # They still see themselves.
    assert 'Peer Person' in _names(Api(world.peer))


def test_department_visibility(world):
    co = world.company.id
    a = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'A', 'Alpha') RETURNING id", [co])['id'])
    b = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'B', 'Beta') RETURNING id", [co])['id'])
    for emp, unit in ((world.sita_id, a), (world.ram_id, a), (world.peer_id, b)):
        execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [unit, emp])
    _set(world, {'visibility': 'department'})
    assert _names(Api(world.sita)) == ['Ram Bahadur', 'Sita Sharma']


def test_switching_the_directory_off_empties_it_for_employees(world):
    _set(world, {'enabled': False})
    body = Api(world.sita).get('/people/directory').json()
    assert body['people'] == [] and body['disabled'] is True
    assert len(Api(world.hr).get('/people/directory').json()['people']) >= 3
