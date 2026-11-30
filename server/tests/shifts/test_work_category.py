"""AT-13: RigoHR's Employee Work Category list (GET /api/v1/shifts/assignments): who is on which shift since when, the
shift history, filters and the CSV download."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.test import Client

from empora.core.bsdate import bs_iso
from empora.core.clock import npt_today
from empora.db.models import EmployeeAssignment, OrgUnit
from tests.support.sql import execute
from tests.web.factories import bearer


@pytest.fixture
def call(demo, login_as):
    def make(roles):
        client, headers = Client(), bearer(login_as(roles).token)

        def go(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return client.get(url, query, **headers)
            return getattr(client, method)(url, json.dumps(body or {}), content_type='application/json', **headers)
        return go
    return make


def _night(hr) -> str:
    return hr('post', '', {'code': 'NIGHT', 'nameEn': 'Night Shift', 'start': '22:00', 'end': '06:00'}).json()['id']


def test_lists_each_person_with_their_shift_since_when(call, demo):
    hr = call(['hr'])
    r = hr('get', '/assignments')
    assert r.status_code == 200
    body = r.json()
    assert [c['header'] for c in body['columns']] == ['EID', 'Employee name', 'Branch', 'Department', 'Assigned shift',
                                                      'Shift type', 'Effective from']
    rows = {x['emp_code']: x for x in body['rows']}
    assert set(rows) == {'E001', 'E002'}
    sita = rows['E001']
    assert sita['shift_code'] == 'GEN' and sita['shift'] == 'General 10-18 (GEN)'
    assert sita['shift_type'] == 'Fixed hours'
    assert sita['effective_from'] == '2026-01-01'
    assert sita['branch'] == 'Head Office'


def test_a_shift_change_shows_from_its_date_and_in_the_history(call, demo):
    hr = call(['hr'])
    night = _night(hr)
    frm = npt_today() - timedelta(days=10)
    assert hr('post', '/assign', {'employeeId': demo['ram'], 'shiftId': night, 'from': frm.isoformat()}).status_code == 201
    now = {x['emp_code']: x for x in hr('get', '/assignments').json()['rows']}
    assert now['E002']['shift_code'] == 'NIGHT' and now['E002']['effective_from'] == frm.isoformat()

    history = hr('get', '/assignments', employeeId=demo['ram'], history='true').json()
    assert history['columns'][-1]['header'] == 'Effective to'
    periods = [(x['shift_code'], x['effective_from'], x['effective_to']) for x in history['rows']]
    assert periods == [('GEN', '2026-01-01', (frm - timedelta(days=1)).isoformat()), ('NIGHT', frm.isoformat(), None)]


def test_roster_people_show_as_roster(call, demo):
    hr = call(['hr'])
    execute('INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, %s)',
            [demo['sita'], npt_today() + timedelta(days=2), demo['shift_id']])
    rows = {x['emp_code']: x['shift_type'] for x in hr('get', '/assignments').json()['rows']}
    assert rows == {'E001': 'Roster', 'E002': 'Fixed hours'}


def test_filters_by_branch_department_and_person(call, demo):
    hr = call(['hr'])
    unit = OrgUnit.objects.create(company_id=demo['company_id'], code='ACC', name_en='Accounts', kind='department')
    EmployeeAssignment.objects.filter(employee_id=demo['sita']).update(org_unit_id=unit.id)
    by_unit = hr('get', '/assignments', orgUnitId=str(unit.id)).json()['rows']
    assert [(x['emp_code'], x['department']) for x in by_unit] == [('E001', 'Accounts')]
    assert len(hr('get', '/assignments', branchId=demo['branch_id']).json()['rows']) == 2
    assert [x['emp_code'] for x in hr('get', '/assignments', employeeId=demo['ram']).json()['rows']] == ['E002']
    assert hr('get', '/assignments', branchId='not-a-uuid').status_code == 400


def test_csv_download_with_bs_dates(call, demo):
    hr = call(['hr'])
    r = hr('get', '/assignments', format='csv')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    assert 'employee-work-category.csv' in r['Content-Disposition']
    text = r.content.decode('utf-8-sig')
    lines = text.strip().splitlines()
    # The date in BS and in AD, as every table download writes a date (reports/csv.py dual_dates).
    assert lines[0] == 'EID,Employee name,Branch,Department,Assigned shift,Shift type,Effective from (BS),Effective from (AD)'
    assert any(line.startswith('E001,Sita Sharma,Head Office,,General 10-18 (GEN),Fixed hours,') for line in lines[1:])
    assert f"{bs_iso('2026-01-01')},2026-01-01" in text
    hist = hr('get', '/assignments', format='csv', history='1')
    assert 'employee-work-category-history.csv' in hist['Content-Disposition']


def test_only_attendance_admins_and_hr(call, demo):
    assert call(['employee'])('get', '/assignments').status_code == 403
