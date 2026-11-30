"""
Facilities and personal vehicles (docs/rigo-parity/01-core-hr-people.md CH-14, 02-core-hr-events.md EV-25): HR adds,
ends and removes a facility on the record; one whose end date has passed moves to history; the register filters by
branch and department; vehicles (and their numbers) are HR only; both lists are in the report builder.
"""
from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from tests.people.conftest import Api, build_world
from tests.support.sql import one
from tests.web.factories import make_employee


@pytest.fixture
def w(db):
    return build_world(join_days_ago=200)


@pytest.fixture
def a(w):
    return {k: Api(getattr(w, k)) for k in ('hr', 'sita', 'ram', 'foreign_hr')}


def day(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


def test_facilities_on_the_record_and_the_register(w, a):
    hr = a['hr']
    base = f'/lifecycle/employees/{w.sita_id}/facilities'
    r = hr.post(base, {'name': 'Staff quarters', 'description': 'Room 4, Block B', 'startDate': day(-90), 'note': 'Rent waived'})
    assert r.status_code == 201, r.content
    quarters = r.json()['id']
    old = hr.post(base, {'name': 'Fuel card', 'startDate': day(-300), 'endDate': day(-30)}).json()['id']
    assert hr.post(base, {'name': 'Bad dates', 'startDate': day(-1), 'endDate': day(-5)}).status_code == 400
    assert hr.post(base, {'name': ''}).status_code == 400

    rows = hr.get(base).json()['facilities']
    assert [(x['name'], x['current']) for x in rows] == [('Staff quarters', True), ('Fuel card', False)]
    assert rows[0]['note'] == 'Rent waived' and rows[0]['description'] == 'Room 4, Block B'

    # The register: current and history split by the end date.
    reg = lambda **q: [x['name'] for x in hr.get('/lifecycle/facilities', **q).json()['facilities']]  # noqa: E731
    assert reg() == ['Staff quarters'] and reg(view='history') == ['Fuel card']
    assert sorted(reg(view='all')) == ['Fuel card', 'Staff quarters']

    # Ending it today keeps it current today; an end date in the past moves it to history.
    assert hr.patch(f'/lifecycle/facilities/{quarters}', {'endDate': day(0)}).json() == {'ok': True}
    assert reg() == ['Staff quarters']
    assert hr.patch(f'{base}/{quarters}', {'endDate': day(-1)}).json() == {'ok': True}
    assert reg() == [] and sorted(reg(view='history')) == ['Fuel card', 'Staff quarters']
    assert hr.patch(f'{base}/{quarters}', {'endDate': day(-200)}).status_code == 400          # before its start

    # The register adds for someone, and filters by where they work.
    co = w.company
    br2 = one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [co.id])['id']
    dept = one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'STO', 'Stores') RETURNING id",
               [co.id])['id']
    gita = make_employee(co, code='E400', name='Gita Rai', branch=br2, org_unit=dept)
    r = hr.post('/lifecycle/facilities', {'employeeId': str(gita.id), 'name': 'Mobile phone bill', 'startDate': day(-10)})
    assert r.status_code == 201
    assert reg(branchId=str(br2)) == ['Mobile phone bill'] and reg(orgUnitId=str(dept)) == ['Mobile phone bill']
    assert set(reg(branchId=w.branch_id, view='all')) == {'Fuel card', 'Staff quarters'}
    row = hr.get('/lifecycle/facilities', search='gita').json()['facilities'][0]
    assert (row['emp_code'], row['branch_name'], row['department_name']) == ('E400', 'Pokhara', 'Stores')

    # Removing deletes it; every change is audited.
    assert hr.delete(f'{base}/{old}').json() == {'ok': True}
    assert [x['name'] for x in hr.get(base).json()['facilities']] == ['Staff quarters']
    n = one("SELECT count(*) AS n FROM audit_log WHERE table_name = 'employee_facility'")['n']
    assert n == 6          # two added, two changes, one added from the register, one removed

    # HR only, and only this company.
    assert a['sita'].get(base).status_code == 403
    assert a['ram'].get('/lifecycle/facilities').status_code == 403
    assert a['foreign_hr'].get(base).status_code == 404
    assert a['foreign_hr'].patch(f'/lifecycle/facilities/{quarters}', {'name': 'x'}).status_code == 404
    assert a['foreign_hr'].get('/lifecycle/facilities', view='all').json() == {'facilities': []}


def test_personal_vehicles_are_hr_only(w, a):
    hr = a['hr']
    base = f'/lifecycle/employees/{w.sita_id}/vehicles'
    r = hr.post(base, {'type': 'motorbike', 'brand': 'Honda', 'model': 'Shine', 'number': 'Ba 12 Pa 3456'})
    assert r.status_code == 201
    vid = r.json()['id']
    assert hr.post(base, {'type': 'tractor'}).status_code == 400
    assert hr.patch(f'{base}/{vid}', {'number': 'Ba 12 Pa 9999'}).json() == {'ok': True}
    rows = hr.get(base).json()['vehicles']
    assert [(x['vehicle_type'], x['brand'], x['number']) for x in rows] == [('motorbike', 'Honda', 'Ba 12 Pa 9999')]
    # The number is never shown to the employee or their manager.
    assert a['sita'].get(base).status_code == 403 and a['ram'].get(base).status_code == 403
    assert a['foreign_hr'].get(base).status_code == 404
    assert hr.patch(f'/lifecycle/employees/{w.ram_id}/vehicles/{vid}', {'brand': 'x'}).status_code == 404   # not Ram's
    assert hr.delete(f'{base}/{vid}').json() == {'ok': True}
    assert hr.get(base).json()['vehicles'] == []
    assert one("SELECT count(*) AS n FROM audit_log WHERE table_name = 'employee_vehicle'")['n'] == 3


def test_both_lists_in_the_report_builder(w, a):
    hr = a['hr']
    hr.post(f'/lifecycle/employees/{w.sita_id}/facilities', {'name': 'Staff quarters', 'startDate': day(-5)})
    hr.post(f'/lifecycle/employees/{w.sita_id}/vehicles', {'type': 'scooter', 'brand': 'Yamaha', 'number': 'Ga 1 Pa 11'})
    keys = {d['key'] for d in hr.get('/reports/adhoc/datasets').json()['datasets']}
    assert {'facilities', 'vehicles'} <= keys
    # Each builder row carries the person's id (hidden) to open their record.
    f = hr.post('/reports/adhoc/run', {'dataset': 'facilities', 'columns': ['emp_code', 'facility', 'current']}).json()
    assert f['rows'] == [{'emp_code': 'E001', 'facility': 'Staff quarters', 'current': True, 'employee_id': str(w.sita_id)}]
    v = hr.post('/reports/adhoc/run', {'dataset': 'vehicles', 'columns': ['emp_code', 'vehicle_type', 'number']}).json()
    assert v['rows'] == [{'emp_code': 'E001', 'vehicle_type': 'Scooter', 'number': 'Ga 1 Pa 11', 'employee_id': str(w.sita_id)}]
    assert a['sita'].post('/reports/adhoc/run', {'dataset': 'vehicles', 'columns': ['number']}).status_code == 403
