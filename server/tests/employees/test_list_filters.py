"""
The employee list as Rigo has it (docs/rigo-parity CH-4): every Rigo filter has an equivalent in the URL, search finds
the second number (Rigo's EIN), rows carry the branch, department, level, job status and photo, retired people are
found under Retired and not under Active, and the download is exactly the filtered rows and the columns shown.
"""
import csv
import io
from datetime import date

import pytest

from empora.db.models import Branch, Contractor, Employee, EmployeeAssignment, EmployeeExit, WorkerCategory
from tests.people.conftest import Api, build_world


@pytest.fixture
def world(db):
    w = build_world()
    Branch.objects.filter(pk=w.branch_id).update(province='Bagmati')
    Employee.objects.filter(pk=w.sita_id).update(job_level='Officer', designation='Accountant', business_unit='HKU',
                                                 work_location='Head Office', cluster='Food', functional_title='Finance lead',
                                                 gender='female', civil_status='married', alt_code='EHKU005')
    Employee.objects.filter(pk=w.ram_id).update(job_level='Manager', designation='Plant head', gender='male', civil_status='single')
    con = WorkerCategory.objects.create(company_id=w.company.id, code='CON', name_en='Contract')
    sup = Contractor.objects.create(company_id=w.company.id, code='SUP', name='Prime Manpower')
    EmployeeAssignment.objects.filter(employee_id=w.sita_id).update(worker_category_id=con.pk, contractor_id=sup.pk,
                                                                    engagement_type='contract_labour')
    # Peer has retired.
    Employee.objects.filter(pk=w.peer_id).update(status='exited', exit_date=date(2026, 6, 30))
    EmployeeExit.objects.create(company_id=w.company.id, employee_id=w.peer_id, kind='retirement', voluntary=False,
                                submitted_on=date(2026, 6, 1), proposed_lwd=date(2026, 6, 30), status='completed')
    w.con, w.sup = str(con.pk), str(sup.pk)
    return w


def codes(api, **q):
    r = api.get('/employees', page=1, pageSize=50, **{'status': 'active', **q})
    assert r.status_code == 200, r.json()
    return [e['emp_code'] for e in r.json()['employees']]


def test_each_rigo_filter_narrows_the_list(world):
    api = Api(world.hr)
    assert codes(api) == ['E001', 'E002']
    for q, expected in [
        ({'jobLevel': 'officer'}, ['E001']), ({'designation': 'Plant head'}, ['E002']), ({'workerCategoryId': world.con}, ['E001']),
        ({'businessUnit': 'HKU'}, ['E001']), ({'workLocation': 'head office'}, ['E001']), ({'province': 'Bagmati'}, ['E001', 'E002']),
        ({'province': 'Koshi'}, []), ({'cluster': 'Food'}, ['E001']), ({'contractorId': world.sup}, ['E001']),
        ({'functionalTitle': 'Finance lead'}, ['E001']), ({'gender': 'male'}, ['E002']), ({'civilStatus': 'married'}, ['E001']),
        ({'branchId': world.branch_id, 'jobLevel': 'Manager'}, ['E002']),
    ]:
        assert codes(api, **q) == expected, q


def test_search_finds_the_second_number_and_rows_carry_the_names(world):
    api = Api(world.hr)
    r = api.get('/employees', page=1, pageSize=50, search='hku005').json()['employees']
    assert [e['emp_code'] for e in r] == ['E001']
    row = r[0]
    assert (row['branch_name'], row['job_level'], row['worker_category_name'], row['province'], row['has_avatar']) == \
        ('Kathmandu', 'Officer', 'Contract', 'Bagmati', False)
    assert 'org_unit_name' in row and row['retired'] is False


def test_retired_people_are_under_retired_not_active(world):
    api = Api(world.hr)
    assert 'E077' not in codes(api, status='active')
    assert codes(api, status='retired') == ['E077']
    assert codes(api, status='exited') == ['E077']
    peer = Api(world.hr).get('/employees', page=1, pageSize=50, status='retired').json()['employees'][0]
    assert peer['retired'] is True
    # A cancelled retirement is not one.
    EmployeeExit.objects.filter(employee_id=world.peer_id).update(status='cancelled')
    assert codes(api, status='retired') == []


def test_the_download_is_the_filtered_rows_and_the_columns_shown(world):
    r = Api(world.hr).get('/employees', format='csv', jobLevel='Officer', columns='name_en,job_level,worker_category,province,nope')
    assert r.status_code == 200
    text = b''.join(r.streaming_content).decode('utf-8')[1:]
    rows = list(csv.reader(io.StringIO(text)))
    assert rows == [['Employee code', 'Name', 'Level', 'Job status', 'Region'], ['E001', 'Sita Sharma', 'Officer', 'Contract', 'Bagmati']]
    retired = list(csv.reader(io.StringIO(b''.join(Api(world.hr).get('/employees', format='csv', status='retired',
                                                                       columns='status').streaming_content).decode()[1:])))
    assert retired == [['Employee code', 'Status'], ['E077', 'retired']]
