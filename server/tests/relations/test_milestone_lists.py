"""
Rigo's Employee Milestone lists (docs/rigo-parity CH-17): expired contracts, contracts ending, retirement and service
milestones, with branch and department filters, Rigo's columns, and a download that matches the list.
"""
import csv
import io
from datetime import date, timedelta

from empora.core.bsdate import service_period
from empora.core.clock import npt_today
from empora.db.models import Employee, EmployeeAssignment, OrgUnit, WorkerCategory
from empora.relations import services as S

from .conftest import client_for


def codes(rows):
    return [r['empCode'] for r in rows]


def lst(w, **q):
    return S.list_milestones(w.hr, {k: str(v) for k, v in q.items()})['milestones']


def add_months(d, n):
    return S._add_months(d, n)


def test_expired_and_ending_contracts(world):
    w = world
    today = npt_today()
    gone = w.new_employee('EXP1', contract_end=today - timedelta(days=1))
    w.new_employee('END1', contract_end=today + timedelta(days=20))
    w.new_employee('FAR1', contract_end=today + timedelta(days=90))
    con = WorkerCategory.objects.create(company_id=w.company_id, code='CON', name_en='Contract')
    EmployeeAssignment.objects.filter(employee_id=gone.id).update(worker_category_id=con.pk)
    expired = lst(w, kind='expired_contract')
    assert codes(expired) == ['EXP1']
    row = expired[0]
    assert (row['jobStatus'], row['contractEnd'], row['contractStart'], row['branch'], row['detail']) == \
        ('Contract', (today - timedelta(days=1)).isoformat(), '2020-01-01', 'Head Office', 'Contract ended')
    assert row['servicePeriod'] == service_period(date(2020, 1, 1), today - timedelta(days=1))
    assert codes(lst(w, kind='contract_end', days=30)) == ['END1']
    assert codes(lst(w, kind='contract_end', days=120)) == ['END1', 'FAR1']
    # Someone who has left is not on the lists.
    Employee.objects.filter(pk=gone.id).update(status='exited')
    assert lst(w, kind='expired_contract') == []


def test_service_milestones_by_months_and_by_range(world):
    w = world
    today = npt_today()
    six = w.new_employee('SIX1', join_date=add_months(today, -6) + timedelta(days=5))
    w.new_employee('ONE1', join_date=add_months(today, -1) + timedelta(days=3))
    rows = lst(w, kind='service', months=6, days=30)
    assert codes(rows) == ['SIX1'] and rows[0]['detail'] == 'Completes 6 months of service'
    assert rows[0]['date'] == (add_months(six.join_date, 6)).isoformat()
    assert codes(lst(w, kind='service', months=1, days=30)) == ['ONE1']
    # A range: service today between 5 and 6 whole months (the staff who joined in 2020 are out).
    in_range = codes(lst(w, kind='service', months=5, monthsTo=6))
    assert in_range == ['SIX1']


def test_retirement_and_the_filters(world):
    w = world
    today = npt_today()
    old = w.new_employee('RET1', dob=date(today.year - 58, today.month, 1) + timedelta(days=40))
    w.new_employee('RET2', dob=date(today.year - 70, 1, 1))
    assert codes(lst(w, kind='retirement', days=60)) == ['RET2', 'RET1']
    dept = OrgUnit.objects.create(company_id=w.company_id, kind='department', code='OPS', name_en='Operations')
    team = OrgUnit.objects.create(company_id=w.company_id, kind='team', code='LN1', name_en='Line 1', parent_id=dept.pk)
    EmployeeAssignment.objects.filter(employee_id=old.id).update(org_unit_id=team.pk)
    assert codes(lst(w, kind='retirement', days=60, orgUnitId=dept.pk)) == ['RET1']
    assert codes(lst(w, kind='retirement', days=60, branchId=w.branch)) == ['RET2', 'RET1']


def test_the_download_agrees_with_the_list(world):
    w = world
    w.new_employee('END1', contract_end=npt_today() + timedelta(days=20))
    w.new_employee('END2', contract_end=npt_today() + timedelta(days=40))
    r = client_for(w.hr).get('/api/v1/relations/milestones', {'kind': 'contract_end', 'days': '30', 'format': 'csv'})
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.content.decode('utf-8').lstrip('﻿'))))
    assert rows[0][:3] == ['Employee code', 'Name', 'Branch'] and [x[0] for x in rows[1:]] == codes(lst(w, kind='contract_end', days=30))
    assert client_for(w.ram).get('/api/v1/relations/milestones', {'kind': 'contract_end', 'format': 'csv'}).status_code == 403
