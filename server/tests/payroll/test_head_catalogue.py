"""PS-16: Rigo's Incomes and Deductions list (Active and Archived, search, type filter, each head's method) and eligible
statuses: a head's condition can test the worker category, the level and the employment type."""
from __future__ import annotations

import pytest

from .helpers import attendance_for, execute, get, master_data, one, patch, post
from .test_payroll_exceptions import P5, period


@pytest.fixture
def h(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token}


def _codes(r):
    assert r.status == 200, r
    return [c['code'] for c in r.body['components']]


def test_the_list_filters_by_kind_state_and_search_and_names_each_method(h):
    hr = h['hr']
    assert post(hr, '/components', {'code': 'MESS', 'nameEn': 'Mess expense', 'type': 'deduction'}).status == 201
    assert post(hr, '/components', {'code': 'OLDALW', 'nameEn': 'Old allowance', 'type': 'earning'}).status == 201
    assert patch(hr, '/components/OLDALW', {'active': False}).status == 200
    everything = get(hr, '/components').body['components']
    method = {c['code']: c['method'] for c in everything}
    assert (method['BASIC'], method['FESTIVAL'], method['OT'], method['TDS'], method['MESS']) == \
        ('fixed', 'festival', 'variable', 'calculated', 'fixed')
    incomes = _codes(get(hr, '/components', {'type': 'earning', 'active': 'true'}))
    assert 'BASIC' in incomes and 'OLDALW' not in incomes and 'MESS' not in incomes
    assert _codes(get(hr, '/components', {'type': 'earning', 'active': 'false'})) == ['OLDALW']
    assert 'MESS' in _codes(get(hr, '/components', {'type': 'deduction'}))
    assert _codes(get(hr, '/components', {'q': 'mess'})) == ['MESS']
    assert get(hr, '/components', {'type': 'weekly'}).status == 400


def test_a_condition_on_the_worker_category_limits_a_head_to_that_category(h):
    hr, demo = h['hr'], h['demo']
    cat = one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'PERM', 'Permanent') RETURNING id",
              [demo['company_id']])['id']
    execute('UPDATE employee_assignment SET worker_category_id = %s WHERE employee_id = %s', [cat, demo['sita']])
    made = post(hr, '/components', {'code': 'RETAIN', 'nameEn': 'Retention', 'type': 'earning',
                                    'condition': "worker_category == 'Permanent'"})
    assert made.status == 201, made
    # The level and the employment type can be tested too.
    assert post(hr, '/components', {'code': 'LVLX', 'nameEn': 'Level extra', 'type': 'earning',
                                    'condition': "level == '5' and employment_type == 'regular'"}).status == 201
    assert post(hr, '/structures', {'code': 'STAFF', 'nameEn': 'Staff',
                                    'components': [{'code': 'BASIC'}, {'code': 'RETAIN'}]}).status == 201
    version = next(s for s in get(hr, '/structures').body['structures'] if s['code'] == 'STAFF')['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': version, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '30000.00', 'RETAIN': '5000.00'}}).status == 201
        attendance_for(emp, P5[2], P5[3])
    run = post(hr, '/runs', {'periodId': period({'hr': hr}, P5)}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    slips = {s['employee_id']: s for s in get(hr, f'/runs/{run}').body['payslips']}
    lines = {emp: {ln['code']: ln['amount'] for ln in get(hr, f"/payslips/{slips[emp]['id']}").body['lines']}
             for emp in (demo['sita'], demo['ram'])}
    assert lines[demo['sita']].get('RETAIN') == '5000.00'
    assert 'RETAIN' not in lines[demo['ram']]
