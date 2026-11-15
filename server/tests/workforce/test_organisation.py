"""Industrial baseline §1: lines, sections and cells as org units, cost centres, and the cost centre on the dated
assignment (docs/industrial-baseline.md)."""
from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import pytest

from hajiri.core.clock import npt_today
from hajiri.db.models import AuditLog, CostCentre, EmployeeAssignment, OrgUnit, PayrollPeriod
from hajiri.people.career import split_assignment
from hajiri.workforce.placement import placements
from tests.web.factories import make_company, make_employee, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))[0]


def _cc(hr, code, **kw):
    r = hr.post('/api/v1/workforce/cost-centres', {'code': code, 'nameEn': f'Centre {code}', **kw}, content_type=J)
    assert r.status_code == 201, r.content
    return r.json()['costCentre']


def test_lines_sections_and_cells_are_org_units_with_a_cost_centre(co, hr):
    cc = _cc(hr, 'CC-PROD')
    dept = hr.post('/api/v1/people/structure/units', {'kind': 'department', 'code': 'PROD', 'nameEn': 'Production'},
                   content_type=J).json()['unit']
    sec = hr.post('/api/v1/people/structure/units', {'kind': 'section', 'code': 'SPIN', 'nameEn': 'Spinning',
                                                     'parentId': dept['id'], 'costCentreId': cc['id']},
                  content_type=J)
    assert sec.status_code == 201, sec.content
    line = hr.post('/api/v1/people/structure/units', {'kind': 'line', 'code': 'L1', 'nameEn': 'Line 1',
                                                      'parentId': sec.json()['unit']['id']}, content_type=J)
    cell = hr.post('/api/v1/people/structure/units', {'kind': 'cell', 'code': 'L1-C1', 'nameEn': 'Cell 1',
                                                      'parentId': line.json()['unit']['id']}, content_type=J)
    assert line.status_code == 201 and cell.status_code == 201
    units = {u['code']: u for u in hr.get('/api/v1/people/structure').json()['units']}
    assert units['SPIN']['kind'] == 'section' and units['SPIN']['cost_centre_id'] == cc['id']
    assert units['L1']['kind'] == 'line' and units['L1']['cost_centre_id'] is None
    assert hr.post('/api/v1/people/structure/units', {'kind': 'plant', 'code': 'X', 'nameEn': 'X'},
                   content_type=J).status_code == 400


def test_a_cost_centre_of_another_company_is_refused_on_a_unit(co, hr):
    other = make_company('OTHER', 'Other Ltd.')
    foreign = CostCentre.objects.create(company=other, code='CC-X', name_en='Foreign')
    r = hr.post('/api/v1/people/structure/units', {'kind': 'line', 'code': 'L9', 'nameEn': 'Line 9',
                                                   'costCentreId': str(foreign.id)}, content_type=J)
    assert r.status_code == 400 and 'cost centre does not exist' in r.json()['error']


def test_cost_centre_list_rules(co, hr):
    root = _cc(hr, 'PLANT1')
    child = _cc(hr, 'PLANT1-L1', parentId=root['id'])
    assert hr.post('/api/v1/workforce/cost-centres', {'code': 'PLANT1', 'nameEn': 'Again'}, content_type=J).status_code == 409
    r = hr.patch(f"/api/v1/workforce/cost-centres/{root['id']}", {'parentId': child['id']}, content_type=J)
    assert r.status_code == 400 and 'under itself' in r.json()['error']
    assert hr.delete(f"/api/v1/workforce/cost-centres/{root['id']}").status_code == 409     # has a sub-centre
    assert hr.patch(f"/api/v1/workforce/cost-centres/{root['id']}", {'active': False}, content_type=J).json()[
        'costCentre']['active'] is False
    assert hr.delete(f"/api/v1/workforce/cost-centres/{child['id']}").json() == {'ok': True}
    assert {'create', 'update', 'delete'} <= set(AuditLog.objects.filter(table_name='cost_centre').values_list('action', flat=True))
    payroll = signed_in_client(co, roles=('payroll_admin',))[0]
    assert payroll.get('/api/v1/workforce/cost-centres').status_code == 200
    assert payroll.post('/api/v1/workforce/cost-centres', {'code': 'P2', 'nameEn': 'P2'}, content_type=J).status_code == 403
    staff = signed_in_client(co, roles=('employee',))[0]
    assert staff.get('/api/v1/workforce/cost-centres').status_code == 403


def test_effective_cost_centre_comes_from_the_assignment_else_the_nearest_unit(co):
    plant = CostCentre.objects.create(company=co, code='P', name_en='Plant')
    own = CostCentre.objects.create(company=co, code='OWN', name_en='Own')
    dept = OrgUnit.objects.create(company=co, kind='department', code='D', name_en='D', cost_centre=plant)
    line = OrgUnit.objects.create(company=co, kind='line', code='L', name_en='L', parent=dept)
    a = make_employee(co, org_unit=line)
    b = make_employee(co, org_unit=line)
    EmployeeAssignment.objects.filter(employee=b).update(cost_centre=own)
    nobody = make_employee(co)
    got = placements(co.id, npt_today())
    assert got[str(a.id)]['cost_centre_id'] == str(plant.id) and got[str(a.id)]['cost_centre_source'] == 'unit'
    assert got[str(b.id)]['cost_centre_id'] == str(own.id) and got[str(b.id)]['cost_centre_source'] == 'assignment'
    assert got[str(nobody.id)]['cost_centre_id'] is None


def test_placement_from_a_date_splits_the_assignment_and_later_moves_keep_it(co, hr):
    cc = _cc(hr, 'CC-L2')
    emp = make_employee(co, since=date(2025, 1, 1))
    frm = npt_today() + timedelta(days=3)
    r = hr.put(f'/api/v1/workforce/employees/{emp.id}/placement', {'from': frm.isoformat(), 'costCentreId': cc['id']},
               content_type=J)
    assert r.status_code == 200, r.content
    periods = r.json()['periods']
    assert [p['costCentreId'] for p in periods] == [None, cc['id']] and periods[1]['validFrom'] == frm.isoformat()
    # A later transfer (career event split) keeps the cost centre on the new period.
    unit = OrgUnit.objects.create(company=co, kind='line', code='L2', name_en='Line 2')
    split_assignment(str(emp.id), frm + timedelta(days=10), {'org_unit_id': unit.id})
    rows = list(EmployeeAssignment.objects.filter(employee=emp).order_by('valid__startswith')
                .values_list('org_unit_id', 'cost_centre_id'))
    assert rows[-1] == (unit.id, UUID(cc['id'])) and rows[-2][1] == UUID(cc['id'])
    assert AuditLog.objects.filter(action='workforce_placement', row_id=str(emp.id)).exists()


def test_placement_refuses_locked_days_oneself_and_inactive_centres(co, hr):
    emp = make_employee(co, since=date(2025, 1, 1))
    cc = _cc(hr, 'CC-1')
    today = npt_today()
    PayrollPeriod.objects.create(company=co, bs_year=2082, bs_month=1, start_ad=today - timedelta(days=40),
                                 end_ad=today - timedelta(days=10), days=31, attendance_locked_at='2026-01-01T00:00:00Z')
    r = hr.put(f'/api/v1/workforce/employees/{emp.id}/placement',
               {'from': (today - timedelta(days=12)).isoformat(), 'costCentreId': cc['id']}, content_type=J)
    assert r.status_code == 400 and 'locked' in r.json()['error']
    hr.patch(f"/api/v1/workforce/cost-centres/{cc['id']}", {'active': False}, content_type=J)
    r = hr.put(f'/api/v1/workforce/employees/{emp.id}/placement', {'from': today.isoformat(), 'costCentreId': cc['id']},
               content_type=J)
    assert r.status_code == 400 and 'inactive' in r.json()['error']
    client, me = signed_in_client(co, roles=('hr',))
    r = client.put(f'/api/v1/workforce/employees/{me.employee_id}/placement',
                   {'from': today.isoformat(), 'costCentreId': None}, content_type=J)
    assert r.status_code == 403
