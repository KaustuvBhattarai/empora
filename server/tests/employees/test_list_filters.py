"""
The employee list filters behind Insights' clickable numbers (audit 03 §4): department with the units below it, join
and exit dates and "on the books on a day", read exactly the way Insights counts people, so a click on an Insights
number lists exactly the people behind it. Company scoping and the manager's scope still apply.
"""
from datetime import timedelta

import pytest

from hajiri.core.clock import npt_today
from hajiri.core.errors import ValidationError
from hajiri.employees import service as emp
from hajiri.insights import services as insights
from tests.people.conftest import Api, build_world
from tests.support.sql import execute, one
from tests.web.factories import make_employee, make_user


def _unit(company, code, parent=None) -> str:
    return str(one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                   [company.id, 'team' if parent else 'department', code, code.title(), parent])['id'])


def _ids(user, **query) -> set[str]:
    return {e['id'] for e in emp.list_employees(user, query)}


@pytest.fixture
def world(db):
    w = build_world()
    w.eng = _unit(w.company, 'ENG')
    w.web = _unit(w.company, 'WEB', parent=w.eng)
    w.ops = _unit(w.company, 'OPS')
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [w.eng, w.ram_id])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [w.web, w.sita_id])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [w.ops, w.peer_id])
    return w


def test_department_includes_the_units_below_it(world):
    w = world
    assert _ids(w.hr, orgUnitId=w.eng) == {w.ram_id, w.sita_id}
    assert _ids(w.hr, orgUnitId=w.web) == {w.sita_id}
    assert _ids(w.hr, orgUnitId=w.ops) == {w.peer_id}


def test_only_the_department_itself_when_asked(world):
    """An Insights department bar counts each unit on its own: orgUnitOnly leaves out the units below it."""
    w = world
    assert _ids(w.hr, orgUnitId=w.eng, orgUnitOnly='true') == {w.ram_id}
    assert _ids(w.hr, orgUnitId=w.web, orgUnitOnly='true') == {w.sita_id}
    assert _ids(w.hr, orgUnitId=w.eng, orgUnitOnly='false') == {w.ram_id, w.sita_id}
    assert Api(w.hr).get('/employees', orgUnitId=w.eng, orgUnitOnly='maybe').status_code == 400


def test_a_department_of_another_company_lists_nobody(world):
    w = world
    foreign_unit = _unit(w.other, 'ENG')
    make_employee(w.other, code='F1', name='Foreign', org_unit=foreign_unit)
    assert _ids(w.hr, orgUnitId=foreign_unit) == set()
    # And the other company's HR does not see this company's people through this company's department.
    assert _ids(w.foreign_hr, orgUnitId=w.eng) == set()


def test_manager_scope_still_applies(world):
    w = world
    assert _ids(w.ram, orgUnitId=w.eng) == {w.ram_id, w.sita_id}
    assert _ids(w.ram, orgUnitId=w.ops) == set()


def test_join_dates_fall_back_to_the_day_the_record_was_created(world):
    w = world
    # Sita and Ram joined on 2024-01-01, Peer on 2025-01-01 (build_world).
    assert _ids(w.hr, joinedFrom='2024-01-01', joinedTo='2024-01-01') == {w.sita_id, w.ram_id}
    assert _ids(w.hr, joinedFrom='2024-06-01') == {w.peer_id}
    new = make_employee(w.company, code='N1', name='No Join Date')
    created = one('SELECT (created_at AT TIME ZONE %s)::date AS d FROM employee WHERE id = %s', ['Asia/Kathmandu', new.id])['d']
    assert str(new.id) in _ids(w.hr, joinedFrom=created.isoformat(), joinedTo=created.isoformat())


def test_exit_dates_and_the_exited_status_fallback(world):
    w = world
    execute("UPDATE employee SET status = 'exited', exit_date = '2026-03-31' WHERE id = %s", [w.peer_id])
    execute("UPDATE employee SET status = 'exited', exit_date = NULL WHERE id = %s", [w.sita_id])
    updated = one('SELECT (updated_at AT TIME ZONE %s)::date AS d FROM employee WHERE id = %s', ['Asia/Kathmandu', w.sita_id])['d']
    assert _ids(w.hr, exitedFrom='2026-03-01', exitedTo='2026-03-31') == {w.peer_id}
    assert w.sita_id in _ids(w.hr, exitedFrom=updated.isoformat(), exitedTo=updated.isoformat())
    assert w.ram_id not in _ids(w.hr, exitedFrom='2000-01-01')


def test_active_on_a_day_is_joined_by_then_and_not_yet_left(world):
    w = world
    execute("UPDATE employee SET status = 'exited', exit_date = '2026-03-31' WHERE id = %s", [w.peer_id])
    # Insights' month-end headcount counts someone until the day before their exit date.
    assert _ids(w.hr, activeOn='2026-03-30') == {w.sita_id, w.ram_id, w.peer_id}
    assert _ids(w.hr, activeOn='2026-03-31') == {w.sita_id, w.ram_id}
    assert _ids(w.hr, activeOn='2024-06-01') == {w.sita_id, w.ram_id}                # Peer joined in 2025


def test_branch_keeps_the_last_branch_of_someone_who_left(world):
    w = world
    pkr = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [w.company.id])['id'])
    # Peer worked in Pokhara until last month and has no assignment today.
    execute("""UPDATE employee_assignment SET branch_id = %s, valid = daterange('2025-01-01', %s)
               WHERE employee_id = %s""", [pkr, npt_today() - timedelta(days=30), w.peer_id])
    execute("UPDATE employee SET status = 'exited', exit_date = %s WHERE id = %s", [npt_today() - timedelta(days=31), w.peer_id])
    assert _ids(w.hr, branchId=pkr, status='exited') == {w.peer_id}
    assert _ids(w.hr, branchId=w.branch_id) == {w.sita_id, w.ram_id}
    # The row still shows today's placement (none), as before.
    row = next(e for e in emp.list_employees(w.hr, {'branchId': pkr}) if e['id'] == w.peer_id)
    assert row['branch_id'] is None


def test_bad_ranges_are_rejected(world):
    w = world
    with pytest.raises(ValidationError):
        emp.list_employees(w.hr, {'joinedFrom': '2026-05-01', 'joinedTo': '2026-04-01'})
    with pytest.raises(ValidationError):
        emp.list_employees(w.hr, {'exitedFrom': '2026-13-01'})
    hr = Api(w.hr)
    assert hr.get('/employees', activeOn='yesterday').status_code == 400
    assert hr.get('/employees', orgUnitId='not-a-uuid').status_code == 400
    r = hr.get('/employees', orgUnitId=w.eng, joinedFrom='2024-01-01', joinedTo='2024-12-31')
    assert r.status_code == 200
    assert {e['id'] for e in r.json()['employees']} == {w.sita_id, w.ram_id}


def test_the_list_shows_exactly_the_people_behind_an_insights_number(world):
    """Joined, Left and Headcount of a BS month, and a department's headcount, equal the length of the filtered list."""
    w = world
    today = npt_today()
    month = insights.months_between(None, None, today.isoformat())[-1]
    start, end = month['startAd'], month['endAd']
    joiner = make_employee(w.company, code='J1', name='Joiner', branch=w.branch_id, org_unit=w.eng)
    execute('UPDATE employee SET join_date = %s WHERE id = %s', [start, joiner.id])
    execute("UPDATE employee SET status = 'exited', exit_date = %s WHERE id = %s", [start, w.peer_id])
    result = insights.insights(w.hr, {'from': month['key'], 'to': month['key']})
    kpi = {k['key']: k['value'] for k in result['kpis']}
    assert kpi['joins'] == len(_ids(w.hr, joinedFrom=start, joinedTo=end)) == 1
    assert kpi['exits'] == len(_ids(w.hr, exitedFrom=start, exitedTo=end)) == 1
    assert kpi['headcount'] == len(_ids(w.hr, activeOn=end))
    eng = insights.insights(w.hr, {'from': month['key'], 'to': month['key'], 'orgUnitId': w.eng})
    assert eng['headcount'][-1]['headcount'] == len(_ids(w.hr, activeOn=end, orgUnitId=w.eng)) == 3
    # Each department and branch bar carries its id, and opens exactly the people it counts.
    as_of = result['asOf']
    for bar in result['departments']:
        if bar['id']:
            assert bar['count'] == len(_ids(w.hr, activeOn=as_of, orgUnitId=bar['id'], orgUnitOnly='true')), bar
    for bar in result['branches']:
        assert bar['id'] and bar['count'] == len(_ids(w.hr, activeOn=as_of, branchId=bar['id'])), bar


def test_payroll_admin_reads_the_filters_but_an_employee_cannot_list(world):
    w = world
    payroll = make_user(w.company, roles=['payroll_admin'])
    assert _ids(payroll, orgUnitId=w.eng) == {w.ram_id, w.sita_id}
    assert Api(w.sita).get('/employees', orgUnitId=w.eng).status_code == 403
