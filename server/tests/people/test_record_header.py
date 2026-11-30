"""
The record's header and Profile summary as Rigo has them (docs/rigo-parity CH-5): the service period in years, months
and days, the job status, department and sub-department, the branch's province, the direct-report count, and the
org-tree overlay one level around a person.
"""
from datetime import date, timedelta

import pytest

from engines.bs_calendar import BsDate, bs_to_ad, days_in_bs_month

from empora.core.bsdate import service_period
from empora.core.clock import npt_today
from empora.db.models import Branch, Employee, EmployeeAssignment, OrgUnit, WorkerCategory
from empora.employees import service as emp
from tests.people.conftest import Api, build_world


def bs(y, m, d):
    return bs_to_ad(BsDate(y, m, d))


def test_the_service_period_counts_whole_nepali_months_and_the_days_left():
    assert service_period(bs(2080, 1, 2), bs(2083, 4, 12)) == {'years': 3, 'months': 3, 'days': 10}
    # The day of the month not reached yet: one month fewer, and the days run on from the same day of the last month.
    assert service_period(bs(2082, 1, 20), bs(2082, 3, 5)) == {'years': 0, 'months': 1,
                                                              'days': days_in_bs_month(2082, 2) - 20 + 5}
    assert service_period('2026-07-17', '2026-07-17') == {'years': 0, 'months': 0, 'days': 0}
    assert service_period('2026-07-17', '2026-07-01') is None
    assert service_period(None, '2026-07-01') is None


@pytest.fixture
def world(db):
    return build_world()


def test_the_record_carries_what_the_header_and_job_card_show(world):
    w = world
    Branch.objects.filter(pk=w.branch_id).update(province='Bagmati')
    dept = OrgUnit.objects.create(company_id=w.company.id, kind='department', code='FIN', name_en='Finance')
    team = OrgUnit.objects.create(company_id=w.company.id, kind='team', code='PAY', name_en='Payroll', parent_id=dept.pk)
    EmployeeAssignment.objects.filter(employee_id=w.sita_id).update(org_unit_id=team.pk)
    join = npt_today() - timedelta(days=400)
    Employee.objects.filter(pk=w.sita_id).update(join_date=join, probation_end=npt_today() + timedelta(days=10))
    e = emp.get_employee(w.hr, w.sita_id)
    assert (e['department_name'], e['sub_department_name'], e['branch_province']) == ('Finance', 'Payroll', 'Bagmati')
    assert e['service_period'] == service_period(join, npt_today()) and e['service_period']['years'] == 1
    assert e['job_status'] == 'Probation'
    # A job status set on the placement is the job status.
    con = WorkerCategory.objects.create(company_id=w.company.id, code='CON', name_en='Contract')
    EmployeeAssignment.objects.filter(employee_id=w.sita_id).update(worker_category_id=con.pk)
    assert emp.get_employee(w.hr, w.sita_id)['job_status'] == 'Contract'
    ram = emp.get_employee(w.hr, w.ram_id)
    assert ram['direct_reports'] == 1 and ram['sub_department_name'] is None
    # Someone who has left: the service period stops at the exit date.
    Employee.objects.filter(pk=w.peer_id).update(join_date=date(2025, 1, 1), exit_date=date(2025, 3, 1), status='exited')
    assert emp.get_employee(w.hr, w.peer_id)['service_period'] == service_period(date(2025, 1, 1), date(2025, 3, 1))


def test_the_org_tree_overlay_shows_the_manager_and_direct_reports_with_counts(world):
    w = world
    around_ram = Api(w.hr).get('/people/org-chart', rootId=w.ram_id).json()
    assert around_ram['manager'] is None and around_ram['person']['reports'] == 1
    assert [(r['name_en'], r['reports']) for r in around_ram['reports']] == [('Sita Sharma', 0)]
    around_sita = Api(w.sita).get('/people/org-chart', rootId=w.sita_id).json()
    assert (around_sita['manager']['name_en'], around_sita['manager']['reports']) == ('Ram Bahadur', 1)
    assert around_sita['reports'] == []
    assert Api(w.foreign_hr).get('/people/org-chart', rootId=w.sita_id).status_code == 404
