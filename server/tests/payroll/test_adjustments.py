"""PR-10 (docs/rigo-parity/09-payroll-reports.md): Rigo's Adjustment in Payroll, the one-time amounts added to a run
against the head they changed, and who added them."""
from __future__ import annotations

import pytest

from engines.payroll.numeric import D

from .helpers import attendance_for, get, master_data, one, post
from .test_report_placement import lock

MONTH = {'bsYear': 2083, 'bsMonth': 5}


@pytest.fixture
def adjusted(demo, login_as):
    """A locked Bhadra 2083 run with a bonus for Sita (two inputs by two HR users) and an allowance for Ram."""
    first, second = login_as(['hr']), login_as(['hr'])
    hr = first.token
    master_data(demo)
    version = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for key, amount in (('sita', '60000.00'), ('ram', '30000.00')):
        post(hr, '/assignments', {'employeeId': demo[key], 'structureVersionId': version, 'from': '2026-01-01',
                                  'baseAmounts': {'BASIC': amount}})
    attendance_for(demo['sita'], '2026-08-17', '2026-09-16')
    attendance_for(demo['ram'], '2026-08-17', '2026-09-16')
    p = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5})
    run = post(hr, '/runs', {'periodId': p.body['period']['id']}).body['id']
    r = post(hr, f'/runs/{run}/inputs', {'inputs': [
        {'employeeId': demo['sita'], 'componentCode': 'BONUS', 'amount': '1000.00', 'note': 'Target met'},
        {'employeeId': demo['ram'], 'componentCode': 'ALLOWANCE', 'amount': '1500.00'}]})
    assert r.status == 201, r
    assert post(second.token, f'/runs/{run}/inputs', {'inputs': [
        {'employeeId': demo['sita'], 'componentCode': 'BONUS', 'amount': '250.00'}]}).status == 201
    assert post(hr, f'/runs/{run}/compute').status == 200
    lock(hr, run)
    return {'demo': demo, 'hr': hr, 'run': run, 'first': first.email, 'second': second.email}


def test_every_adjustment_with_its_calculated_and_final_amounts(adjusted):
    demo, hr = adjusted['demo'], adjusted['hr']
    r = get(hr, '/reports/adjustments', MONTH)
    assert r.status == 200, r
    a = r.body
    assert a['title'] == 'Adjustment in Payroll'
    assert [c['header'] for c in a['columns']] == ['Employee name', 'EID', 'Adjusted', 'Type', 'Calculated Amount', 'Adjustment',
                                                   'Final Amount', 'Adjusted by', 'Adjusted on', 'Note']
    rows = {(x['employeeId'], x['code']): x for x in a['rows']}
    assert set(rows) == {(demo['sita'], 'BONUS'), (demo['ram'], 'ALLOWANCE')}
    for x in a['rows']:
        assert D(x['calculated']) + D(x['adjustment']) == D(x['final'])
        assert x['type'] == 'Income' and x['adjustedAt']
    bonus = rows[(demo['sita'], 'BONUS')]
    assert bonus['adjustment'] == '1250.00' and bonus['note'] == 'Target met'
    assert bonus['adjustedBy'] == f"{adjusted['first']}, {adjusted['second']}"
    sheet = get(hr, f"/runs/{adjusted['run']}/salary-sheet").body
    sita = next(x for x in sheet['rows'] if x['employeeId'] == demo['sita'])
    assert D(bonus['final']) == D(sita['earnings']['BONUS'])
    # The head filter, one run, the file.
    only = get(hr, '/reports/adjustments', {**MONTH, 'component': 'ALLOWANCE'}).body['rows']
    assert [x['code'] for x in only] == ['ALLOWANCE']
    assert get(hr, '/reports/adjustments', {'runId': adjusted['run']}).body['rows'] == a['rows']
    assert get(hr, '/reports/adjustments', {**MONTH, 'employeeId': demo['ram']}).body['rows'] == [rows[(demo['ram'], 'ALLOWANCE')]]
    basic = next(h for h in a['heads'] if h['code'] == 'BASIC')
    assert basic['label'].endswith('(Income)')
    assert any(h['label'].endswith('(Tax)') for h in a['heads']) or not any(h['code'] == 'TDS' for h in a['heads'])
    csv = get(hr, '/reports/adjustments', {**MONTH, 'format': 'csv'})
    assert 'adjustments-2083-05.csv' in csv.headers['Content-Disposition']
    assert csv.text.lstrip('﻿').startswith('Employee name,EID,Adjusted,Type,Calculated Amount,Adjustment,Final Amount,Adjusted by')
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'export' AND table_name = 'payroll_adjustments'")['n'] == 1
    assert get(hr, '/reports/adjustments', {}).status == 400
    # Paged as at Rigo, with no totals row; a page past the end shows the last one.
    assert (a['page'], a['pages'], a['total'], a['pageSize']) == (1, 1, 2, 20) and 'footer' not in a
    p2 = get(hr, '/reports/adjustments', {**MONTH, 'pageSize': '10', 'page': '3'}).body
    assert (p2['page'], p2['pages'], len(p2['rows'])) == (1, 1, 2)


def test_the_run_inputs_name_who_added_them(adjusted):
    inputs = get(adjusted['hr'], f"/runs/{adjusted['run']}/inputs").body['inputs']
    assert sorted(i['added_by'] for i in inputs) == sorted([adjusted['first'], adjusted['first'], adjusted['second']])
    assert all(i['created_at'] for i in inputs)
