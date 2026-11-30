"""PR-15 (docs/rigo-parity/09-payroll-reports.md): Rigo's Annual Tax Summary (TDS and SST tabs, add-on tax shown
separately or combined) and Retirement Fund Statement."""
from __future__ import annotations

from engines.payroll.numeric import D

from .helpers import get
from .test_deposit_sheets import taxed  # noqa: F401  (Bhadra 2083: a locked regular run and a locked bonus run)

RANGE = {'from': '2083-04', 'to': '2083-05'}


def deposit(hr, sheet, **extra):
    r = get(hr, '/reports/tax-deposit', {'bsYear': 2083, 'bsMonth': 5, 'sheet': sheet, **extra})
    assert r.status == 200, r
    return D(r.body['grandTotal']['tdsAmount'])


def test_tds_tab_shows_the_bonus_run_separately_and_agrees_with_the_deposit_sheets(taxed):  # noqa: F811
    hr, run, bonus = taxed['hr'], taxed['run'], taxed['bonus']
    r = get(hr, '/reports/tax-summary', RANGE)
    assert r.status == 200, r
    s = r.body
    assert s['title'] == 'Consolidated Tax Summary (TDS)' and s['subtitle'] == 'Shrawan 2083 - Bhadra 2083'
    assert [c['header'] for c in s['columns']] == ['Employee Name', 'EID', 'Bhadra - 83', 'Bonus (Bhadra - 83)', 'Total Tax']
    g = s['footer'][0]
    assert g['name'] == 'Grand Total'
    assert D(g['m:2083-05']) == deposit(hr, 'tds', runId=run)
    assert D(g[f'r:{bonus}']) == deposit(hr, 'tds', runId=bonus)
    assert D(g['total']) == deposit(hr, 'tds')
    for row in s['rows']:
        assert D(row['total']) == D(row['m:2083-05']) + D(row[f'r:{bonus}'])
    csv = get(hr, '/reports/tax-summary', {**RANGE, 'format': 'csv'})
    assert 'tax-summary-tds-2083-04-to-2083-05.csv' in csv.headers['Content-Disposition']
    lines = csv.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0] == 'Employee Name,EID,Bhadra - 83,Bonus (Bhadra - 83),Total Tax' and lines[-1].startswith('Grand Total,')


def test_combined_add_on_tax_and_the_sst_tab(taxed):  # noqa: F811
    hr = taxed['hr']
    c = get(hr, '/reports/tax-summary', {**RANGE, 'addOn': 'combined'}).body
    assert [x['header'] for x in c['columns']] == ['Employee Name', 'EID', 'Bhadra-2083', 'Total Tax']
    assert D(c['footer'][0]['m:2083-05']) == deposit(hr, 'tds')
    sst = get(hr, '/reports/tax-summary', {**RANGE, 'tax': 'sst', 'addOn': 'combined'}).body
    assert sst['title'] == 'Consolidated Tax Summary (SST)'
    assert D(sst['footer'][0]['m:2083-05']) == deposit(hr, 'sst')
    assert get(hr, '/reports/tax-summary', {'from': '2083-04'}).status == 400
    assert get(hr, '/reports/tax-summary', {**RANGE, 'tax': 'vat'}).status == 400


def test_retirement_fund_statement(taxed):  # noqa: F811
    demo, hr = taxed['demo'], taxed['hr']
    q = {**RANGE, 'employeeId': demo['sita']}
    r = get(hr, '/reports/retirement-statement', q)
    assert r.status == 200, r
    s = r.body
    assert s['heading'].endswith(' - EID ' + next(x['empCode'] for x in get(hr, f"/runs/{taxed['run']}/salary-sheet").body['rows']
                                                  if x['employeeId'] == demo['sita']))
    keys = [c['key'] for c in s['columns']]
    assert keys[:2] == ['year', 'month'] and keys[-1] == 'total' and 'h:CIT' in keys
    assert [x['code'] for x in s['funds']] == [k[2:] for k in keys[2:-1]]
    assert [(x['year'], x['month']) for x in s['rows']] == [(2083, 'Bhadra')]
    for row in s['rows']:
        assert D(row['total']) == sum((D(row[k]) for k in keys[2:-1]), D(0))
    sheet = get(hr, '/reports/salary-sheet', {'bsYear': 2083, 'bsMonth': 5, 'employeeId': demo['sita']}).body
    assert D(s['rows'][0]['h:CIT']) == D(sheet['rows'][0]['deductions']['CIT'])
    only = get(hr, '/reports/retirement-statement', {**q, 'funds': 'CIT'}).body
    assert [c['key'] for c in only['columns']] == ['year', 'month', 'h:CIT', 'total']
    assert get(hr, '/reports/retirement-statement', RANGE).status == 400
    assert get(hr, '/reports/retirement-statement', {**q, 'funds': 'BASIC'}).status == 400
    assert get(hr, '/reports/retirement-statement', {**q, 'employeeId': '00000000-0000-7000-8000-00000000ffff'}).status == 404
