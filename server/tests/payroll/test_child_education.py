"""PS-24: the children education allowance (Rigo: Children Education Allowance Rules, off at HKU). Off by default; on, a
salary run pays amount × eligible children, the children with an approved education fee entry for the year (PP-4)."""
from __future__ import annotations

import pytest

from .helpers import attendance_for, execute, get, master_data, one, post
from .test_education_fee import call
from .test_payroll_exceptions import P5

RULE = '/api/v1/payroll/child-education'


@pytest.fixture
def h(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                     'baseAmounts': {'BASIC': '50000.00'}}).status == 201
    attendance_for(demo['sita'], P5[2], P5[3])
    kids = {}
    for name, rel, dob in (('Asha', 'daughter', '2015-01-01'), ('Ravi', 'son', '2000-01-01'), ('Mina', 'daughter', '2018-01-01')):
        kids[name] = str(one('INSERT INTO employee_family (employee_id, name, relation, dob) VALUES (%s, %s, %s, %s) RETURNING id',
                             [demo['sita'], name, rel, dob])['id'])
    for name in ('Asha', 'Ravi'):   # Mina has no fee entry this year
        execute("""INSERT INTO education_fee_entry (company_id, employee_id, family_id, fiscal_year_start, status, assigned)
                   VALUES (%s, %s, %s, 2083, 'approved', true)""", [demo['company_id'], demo['sita'], kids[name]])
    period = post(hr, '/periods', {'bsYear': P5[0], 'bsMonth': P5[1]}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period, 'employeeIds': [demo['sita']]}).body['id']
    return {'hr': hr, 'demo': demo, 'run': run}


def _allowance(h):
    assert post(h['hr'], f"/runs/{h['run']}/compute").status == 200
    ps = one('SELECT id FROM payslip WHERE run_id = %s', [h['run']])['id']
    return {ln['code']: ln['amount'] for ln in get(h['hr'], f'/payslips/{ps}').body['lines']}.get('CHILD_EDU')


def test_off_by_default_and_paid_per_eligible_child_when_on(h):
    hr = h['hr']
    rule = call('get', hr, RULE).json()['rule']
    assert rule['enabled'] is False and rule['needsFeeEntry'] is True
    assert _allowance(h) is None
    # Switching it on needs an amount per child.
    assert call('put', hr, RULE, {'enabled': True, 'amountPerChild': '0', 'maxChildren': 2}).status_code == 400
    r = call('put', hr, RULE, {'enabled': True, 'amountPerChild': '1500', 'maxChildren': 2})
    assert r.status_code == 200, r.content
    assert one("SELECT type, taxable FROM salary_component WHERE company_id = %s AND code = 'CHILD_EDU'",
               [h['demo']['company_id']]) == {'type': 'earning', 'taxable': True}
    # Asha and Ravi have approved fee entries for 2083/84; Mina has none.
    assert _allowance(h) == '3000.00'
    eligible = call('get', hr, f'{RULE}/eligible?fy=2083').json()
    assert [(x['empCode'], x['count'], x['monthly']) for x in eligible['rows']] == [('E001', 2, '3000.00')]
    # Under an age limit of 18, Ravi (26) no longer counts.
    assert call('put', hr, RULE, {'enabled': True, 'amountPerChild': '1500', 'maxChildren': 2, 'maxAge': 18}).status_code == 200
    assert _allowance(h) == '1500.00'
    # Without the fee entry condition every child counts, up to the maximum.
    assert call('put', hr, RULE, {'enabled': True, 'amountPerChild': '1500', 'maxChildren': 2, 'maxAge': None,
                                  'needsFeeEntry': False}).status_code == 200
    assert _allowance(h) == '3000.00'
    # Off again: nothing is paid.
    assert call('put', hr, RULE, {'enabled': False, 'amountPerChild': '1500', 'maxChildren': 2}).status_code == 200
    assert _allowance(h) is None
