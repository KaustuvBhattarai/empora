"""PS-25: the defined pay matrix (Rigo: Defined Pay Matrix and its changes). An employee whose salary takes a head from
the matrix is paid the cell for their level and grade; a new version applies from its date."""
from __future__ import annotations

import pytest

from .helpers import attendance_for, execute, get, master_data, one, post
from .test_education_fee import call
from .test_payroll_exceptions import P5, P6, period

MATRIX = '/api/v1/payroll/pay-matrix'


@pytest.fixture
def h(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    execute("UPDATE employee SET job_level = '5', grade = 'B' WHERE id = %s", [demo['sita']])
    execute("UPDATE employee SET job_level = '4', grade = 'A' WHERE id = %s", [demo['ram']])
    return {'hr': hr, 'demo': demo}


def _basic(hr, run, emp):
    ps = one('SELECT id FROM payslip WHERE run_id = %s AND employee_id = %s', [run, emp])['id']
    return {ln['code']: ln['amount'] for ln in get(hr, f'/payslips/{ps}').body['lines']}.get('BASIC')


def test_the_cell_for_level_and_grade_is_paid_and_a_new_version_applies_from_its_date(h):
    hr, demo = h['hr'], h['demo']
    first = {'componentCode': 'BASIC', 'validFrom': '2026-01-01', 'cells': [
        {'level': '5', 'grade': 'B', 'amount': '45000'}, {'level': '4', 'grade': 'A', 'amount': '38000'},
        {'level': '4', 'grade': 'B', 'amount': '39000'}]}
    assert call('put', hr, MATRIX, first).status_code == 200
    # Only earnings paid by an amount, each cell once.
    assert call('put', hr, MATRIX, {**first, 'componentCode': 'TDS'}).status_code == 400
    assert call('put', hr, MATRIX, {**first, 'cells': first['cells'] + [first['cells'][0]]}).status_code == 400
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        # BASIC comes from the matrix, so it has no amount here.
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '1.00'}, 'matrixCodes': ['BASIC']}).status == 400
        r = post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': {},
                                      'matrixCodes': ['BASIC']})
        assert r.status == 201, r
        attendance_for(emp, P5[2], P6[3])
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                     'baseAmounts': {}, 'matrixCodes': ['NOPE']}).status == 400
    run5 = post(hr, '/runs', {'periodId': period({'hr': hr}, P5)}).body['id']
    assert post(hr, f'/runs/{run5}/compute').status == 200
    assert (_basic(hr, run5, demo['sita']), _basic(hr, run5, demo['ram'])) == ('45000.00', '38000.00')

    # A version from Ashwin (after Bhadra's last day) leaves Bhadra as it was; one from inside Bhadra applies to it.
    later = {'componentCode': 'BASIC', 'validFrom': P6[2], 'cells': [
        {'level': '5', 'grade': 'B', 'amount': '50000'}, {'level': '4', 'grade': 'A', 'amount': '40000'}]}
    assert call('put', hr, MATRIX, later).status_code == 200
    assert post(hr, f'/runs/{run5}/compute').status == 200
    assert _basic(hr, run5, demo['sita']) == '45000.00'
    within = {'componentCode': 'BASIC', 'validFrom': '2026-09-01', 'cells': [
        {'level': '5', 'grade': 'B', 'amount': '48000'}, {'level': '4', 'grade': 'A', 'amount': '39000'}]}
    assert call('put', hr, MATRIX, within).status_code == 200
    versions = call('get', hr, f'{MATRIX}?componentCode=BASIC').json()['versions']
    assert [(v['validFrom'], v['levels'], v['grades']) for v in versions] == [
        (P6[2], ['4', '5'], ['A', 'B']), ('2026-09-01', ['4', '5'], ['A', 'B']), ('2026-01-01', ['4', '5'], ['A', 'B'])]
    assert post(hr, f'/runs/{run5}/compute').status == 200
    assert (_basic(hr, run5, demo['sita']), _basic(hr, run5, demo['ram'])) == ('48000.00', '39000.00')

    # A grade with no cell stops the calculation and says which.
    execute("UPDATE employee SET grade = 'B' WHERE id = %s", [demo['ram']])
    r = post(hr, f'/runs/{run5}/compute')
    assert r.status == 409 and 'E002: no BASIC cell for level 4, grade B' in r.body['error'], r
    # A version can be deleted while no locked pay used it.
    assert call('delete', hr, f'{MATRIX}?componentCode=BASIC&validFrom={P6[2]}').status_code == 200
    assert [v['validFrom'] for v in call('get', hr, MATRIX).json()['versions']] == ['2026-09-01', '2026-01-01']
