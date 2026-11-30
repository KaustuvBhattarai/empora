"""PR-17 (docs/rigo-parity/09-payroll-reports.md): Rigo's Pay Variance over a range (one row per locked run, bonus runs
included, with Total, Amount Change and % Change, and Empora's reasons for one employee) and Pay Trend Analysis."""
from __future__ import annotations

import pytest

from engines.payroll.numeric import D

from .helpers import get, post
from .test_pay_lines import two as two_months  # noqa: F401
from .test_report_placement import ACCOUNTS, PLANT, lock, transfer_after_lock

RANGE = {'from': '2083-04', 'to': '2083-06'}


@pytest.fixture
def three(two_months):  # noqa: F811
    """Bhadra and Ashwin 2083 regular runs, and a bonus run in Bhadra, all locked."""
    hr = two_months['hr']
    b = post(hr, '/runs/bonus', {'periodId': two_months['periodId'], 'fiscalYearStart': 2083, 'netProfit': '1000000.00'})
    assert b.status == 201, b
    assert post(hr, f"/runs/{b.body['id']}/compute").status == 200
    lock(hr, b.body['id'])
    return {**two_months, 'bonus': b.body['id']}


def test_an_employees_variance_lists_every_run_with_totals_and_reasons(three):
    demo, hr = three['demo'], three['hr']
    r = get(hr, '/reports/pay-variance', {**RANGE, 'employeeId': demo['sita']})
    assert r.status == 200, r
    v = r.body
    assert v['title'] == 'Employee Pay Variance' and v['subtitle'] == 'Shrawan 2083 - Ashwin 2083'
    assert [x['period'] for x in v['rows']] == ['Bhadra - 2083', 'Bonus (Bhadra - 2083)', 'Ashwin - 2083']
    heads = [c['header'] for c in v['columns']]
    assert heads[0] == 'Period' and heads[-1] == 'Why' and heads[-2] == 'Net Salary' and 'Gross Income' in heads
    why = [x['why'] for x in v['rows']]
    assert why[0] == 'New in payroll' and why[1] == 'Bonus run' and 'Salary revision' in why[2]
    total, change, pct = v['footer']
    assert [total['period'], change['period'], pct['period']] == ['Total', 'Amount Change', '% Change']
    first, last = v['rows'][0], v['rows'][-1]
    for k in ('net', 'gross', 'h:BASIC'):
        assert D(total[k]) == sum((D(x[k]) for x in v['rows']), D(0)), k
        assert D(change[k]) == D(last[k]) - D(first[k]), k
        assert D(pct[k]) == (D(change[k]) / D(first[k]) * 100).quantize(D('0.01')), k
    assert D(change['h:BASIC']) == D('6000.00') and D(pct['h:BASIC']) == D('10.00')
    csv = get(hr, '/reports/pay-variance', {**RANGE, 'employeeId': demo['sita'], 'format': 'csv'})
    lines = csv.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0].startswith('Period,') and lines[-3].startswith('Total,') and lines[-1].startswith('% Change,')


def test_variance_scopes_use_the_saved_placement(three):
    demo, hr = three['demo'], three['hr']
    org = get(hr, '/reports/pay-variance', {**RANGE, 'scope': 'organization'}).body
    assert org['title'] == 'Pay Variance' and 'why' not in [c['key'] for c in org['columns']]
    assert len(org['rows']) == 3
    transfer_after_lock(three)
    dept = get(hr, '/reports/pay-variance', {**RANGE, 'scope': 'department', 'orgUnitId': ACCOUNTS}).body
    assert dept['rows'] == org['rows']
    assert get(hr, '/reports/pay-variance', {**RANGE, 'scope': 'department', 'orgUnitId': PLANT}).body['rows'] == []
    assert get(hr, '/reports/pay-variance', RANGE).status == 400
    assert get(hr, '/reports/pay-variance', {**RANGE, 'scope': 'branch'}).status == 400
    # Empora's run-against-the-previous-month view is still there.
    old = get(hr, '/reports/pay-variance', {'runId': three['ashwin']}).body
    assert old['previous']['bsMonth'] == 5 and {r['name'] for r in old['rows']}
    assert demo['sita']


def test_pay_trend(three):
    hr = three['hr']
    q = {**RANGE, 'components': 'GROSS,NET,BASIC'}
    r = get(hr, '/reports/pay-trend', q)
    assert r.status == 200, r
    t = r.body
    assert t['title'] == 'Pay Trend Analysis' and [c['key'] for c in t['columns']] == ['period', 'gross', 'net', 'h:BASIC']
    assert [x['period'] for x in t['rows']] == ['Bhadra - 2083', 'Ashwin - 2083']
    sheet = get(hr, '/reports/salary-sheet', {'bsYear': 2083, 'bsMonth': 5}).body
    assert D(t['rows'][0]['net']) == D(sheet['totals']['net'])
    total, change, pct = t['footer']
    assert D(change['h:BASIC']) == D(t['rows'][1]['h:BASIC']) - D(t['rows'][0]['h:BASIC'])
    assert D(total['net']) == D(t['rows'][0]['net']) + D(t['rows'][1]['net'])
    assert pct['period'] == '% Change'
    assert {c['code'] for c in t['components']} >= {'GROSS', 'TOTAL_DEDUCTION', 'NET', 'BASIC'}
    four = get(hr, '/reports/pay-trend', {**RANGE, 'components': 'GROSS,NET,BASIC,TDS'})
    assert four.status == 400 and 'up to 3' in four.text
    assert get(hr, '/reports/pay-trend', {**RANGE, 'components': 'NET', 'scope': 'level'}).status == 400
    lvl = get(hr, '/reports/pay-trend', {**RANGE, 'components': 'NET', 'scope': 'level', 'jobLevel': 'L4'}).body
    assert len(lvl['rows']) == 2 and D(lvl['rows'][0]['net']) < D(t['rows'][0]['net'])
