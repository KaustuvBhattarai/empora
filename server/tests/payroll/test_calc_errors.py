"""
Per-employee calculation errors (docs/rigo-parity/07-payroll-processing.md PP-11), as Rigo's Save Calculation result:
two employees with different errors come back in one answer, nothing is written, and each row says how to resolve it
and links to where.
"""
from __future__ import annotations

import pytest

from .helpers import attendance_for, get, master_data, one, post

P6 = (2083, 6, '2026-09-17', '2026-10-17')


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    std = next(s for s in get(hr.token, '/structures').body['structures'] if s['code'] == 'STD')['versions'][0]['id']
    assert post(hr.token, '/components', {'code': 'RATIO', 'nameEn': 'Ratio pay', 'type': 'earning', 'formula': 'BASIC / ALLOWANCE'}).status == 201
    bad = post(hr.token, '/structures', {'code': 'BAD', 'nameEn': 'Broken', 'components': [{'code': 'BASIC'}, {'code': 'ALLOWANCE'},
                                                                                         {'code': 'RATIO'}]}).body['versionId']
    # Sita: no Allowance, so Ratio pay divides by zero. Ram: a monthly salary that turns into a daily wage mid-month.
    assert post(hr.token, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': bad, 'from': '2026-01-01',
                                           'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    assert post(hr.token, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-01-01',
                                           'baseAmounts': {'BASIC': '30000.00'}}).status == 201
    assert post(hr.token, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-10-01',
                                           'baseAmounts': {}, 'wageBasis': 'daily', 'wageRate': '1200.00'}).status == 201
    for emp in (demo['sita'], demo['ram']):
        attendance_for(emp, P6[2], P6[3])
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    run = post(hr.token, '/runs', {'periodId': pid}).body['id']
    return {'demo': demo, 'hr': hr.token, 'run': run}


def test_every_employee_to_fix_comes_back_in_one_answer_and_nothing_is_written(w):
    demo = w['demo']
    r = post(w['hr'], f"/runs/{w['run']}/compute", {'overrideReason': 'the daily wage is checked below'})
    assert r.status == 422, r
    assert r.body['error'] == 'Calculation stopped: 2 employees need fixing'
    rows = {e['empCode']: e for e in r.body['errors']}
    assert set(rows) == {'E001', 'E002'}
    sita, ram = rows['E001'], rows['E002']
    assert sita['employeeId'] == demo['sita'] and sita['name'] and sita['field'] == 'RATIO' and sita['issue'] == 'division by zero'
    assert sita['link'] == '/payroll/structures' and 'formula' in sita['fix']
    assert ram['field'] == 'Salary' and 'daily or hourly wage' in ram['issue']
    assert ram['link'] == f"/payroll/assignments?employeeId={demo['ram']}" and 'first day of a period' in ram['fix']
    # All or nothing: no payslip, and the run is not calculated.
    assert one('SELECT count(*)::int AS n FROM payslip WHERE run_id = %s', [w['run']])['n'] == 0
    assert get(w['hr'], f"/runs/{w['run']}").body['run']['status'] != 'computed'


def test_once_fixed_the_run_calculates(w):
    demo = w['demo']
    std = next(s for s in get(w['hr'], '/structures').body['structures'] if s['code'] == 'STD')['versions'][0]['id']
    assert post(w['hr'], '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                          'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    assert post(w['hr'], '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-01-01',
                                          'baseAmounts': {'BASIC': '30000.00'}}).status == 201
    r = post(w['hr'], f"/runs/{w['run']}/compute")
    assert r.status == 200 and r.body['payslips'] == 2, r
