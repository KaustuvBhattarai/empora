"""PS-21: rate heads for any income (Rigo's Daily Rate and Hourly Rate methods, Unit and Daily Allowance Rates, Hours
Input for Hourly Income). The salary amount of a rate head is its rate; a run pays rate × units, the units from a run
input or, for days and hours, from attendance, where a half day counts 0.5."""
from __future__ import annotations

from decimal import Decimal

import pytest

from .helpers import attendance_for, execute, get, master_data, one, post
from .test_payroll_exceptions import P5, period


@pytest.fixture
def h(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    return {'demo': demo, 'hr': hr.token}


def _lines(hr, run, emp):
    slip = next(s for s in get(hr, f'/runs/{run}').body['payslips'] if s['employee_id'] == emp)
    return {ln['code']: ln for ln in get(hr, f"/payslips/{slip['id']}").body['lines']}


def test_rate_heads_pay_rate_times_units_from_attendance_or_inputs(h):
    hr, demo = h['hr'], h['demo']
    for code, name, basis in (('SITE_DAY', 'Site allowance', 'day'), ('TUTOR_HR', 'Tutoring', 'hour'), ('PIECE', 'Piece rate', 'unit')):
        r = post(hr, '/components', {'code': code, 'nameEn': name, 'type': 'earning', 'rateBasis': basis})
        assert r.status == 201, r
    method = {c['code']: c['method'] for c in get(hr, '/components').body['components']}
    assert (method['SITE_DAY'], method['TUTOR_HR'], method['PIECE']) == ('daily_rate', 'hourly_rate', 'unit_rate')
    # Only earnings paid by an amount can be rate heads.
    assert post(hr, '/components', {'code': 'X1', 'nameEn': 'X', 'type': 'deduction', 'rateBasis': 'day'}).status == 400
    assert post(hr, '/components', {'code': 'X2', 'nameEn': 'X', 'type': 'earning', 'rateBasis': 'day',
                                    'formula': 'BASIC * 0.1'}).status == 400
    assert post(hr, '/structures', {'code': 'SITE', 'nameEn': 'Site staff', 'components': [
        {'code': c} for c in ('BASIC', 'SITE_DAY', 'TUTOR_HR', 'PIECE')]}).status == 201
    version = next(s for s in get(hr, '/structures').body['structures'] if s['code'] == 'SITE')['versions'][0]['id']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': version, 'from': '2026-01-01',
                                     'baseAmounts': {'BASIC': '30000.00', 'SITE_DAY': '500.00', 'TUTOR_HR': '200.00',
                                                     'PIECE': '20.00'}}).status == 201
    attendance_for(demo['sita'], P5[2], P5[3], absent=('2026-08-20',))
    # One half day: it counts 0.5.
    execute("UPDATE attendance_day SET status = 'HalfDay', worked_min = 240 WHERE employee_id = %s AND local_date = '2026-08-18'",
            [demo['sita']])
    days = one("""SELECT sum(CASE WHEN status = 'Present' THEN 1 WHEN status = 'HalfDay' THEN 0.5 ELSE 0 END) AS d,
                         sum(worked_min) AS m
                  FROM attendance_day WHERE employee_id = %s AND local_date BETWEEN %s AND %s""", [demo['sita'], P5[2], P5[3]])
    assert Decimal(days['d']) % 1 == Decimal('0.5')
    run = post(hr, '/runs', {'periodId': period({'hr': hr}, P5), 'employeeIds': [demo['sita']]}).body['id']
    # Units for a head that is not a rate head are refused; amount and units together are refused.
    r = post(hr, f'/runs/{run}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'BASIC', 'units': '3'}]})
    assert r.status == 400 and 'not a rate head' in r.body['error'], r
    assert post(hr, f'/runs/{run}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'PIECE', 'units': '3',
                                                        'amount': '10.00'}]}).status == 400
    assert post(hr, f'/runs/{run}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'PIECE',
                                                        'units': '150'}]}).status == 201
    assert get(hr, f'/runs/{run}/inputs').body['inputs'][0]['units'] == '150.00'
    assert post(hr, f'/runs/{run}/compute').status == 200
    lines = _lines(hr, run, demo['sita'])
    assert lines['SITE_DAY']['amount'] == f"{Decimal('500') * Decimal(days['d']):.2f}"
    assert lines['TUTOR_HR']['amount'] == f"{Decimal('200') * Decimal(days['m']) / 60:.2f}"
    assert lines['PIECE']['amount'] == '3000.00'
    # Hours given as an input replace attendance (Rigo: Hours Input for Hourly Income).
    assert post(hr, f'/runs/{run}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'TUTOR_HR',
                                                        'units': '12.5'}]}).status == 201
    assert post(hr, f'/runs/{run}/compute').status == 200
    assert _lines(hr, run, demo['sita'])['TUTOR_HR']['amount'] == '2500.00'
