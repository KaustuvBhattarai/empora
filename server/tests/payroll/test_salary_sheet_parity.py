"""PR-13 (docs/rigo-parity/09-payroll-reports.md): the salary sheet carries Rigo's identifiers (EIN, PAN, SSF and CIT
numbers, bank), a month view adds up every locked run of a BS month in Rigo's columns, and the footer lines come from
Settings › Payroll."""
from __future__ import annotations

import json

from django.test import Client

from engines.payroll.numeric import D

from .helpers import execute, get, one
from .test_deposit_sheets import taxed  # noqa: F401  (Bhadra 2083: a locked regular run and a locked bonus run)
from .test_report_placement import ACCOUNTS, PLANT

MONTH = {'bsYear': 2083, 'bsMonth': 5}


def test_the_run_sheet_shows_the_identifiers_masked_and_the_file_has_them_in_full(taxed):  # noqa: F811
    demo, hr = taxed['demo'], taxed['hr']
    execute("UPDATE employee SET alt_code = 'EIN-7' WHERE id = %s", [demo['sita']])
    sheet = get(hr, f"/runs/{taxed['run']}/salary-sheet").body
    sita = next(r for r in sheet['rows'] if r['employeeId'] == demo['sita'])
    assert sita['ein'] == 'EIN-7' and sita['pan'] == '*****6789' and sita['ssfId'] == '10000000001' and sita['citId'] == 'CIT-77'
    assert sita['bankName'] == 'NMB' and sita['bankAccount'] == '****0012'
    csv = get(hr, f"/runs/{taxed['run']}/salary-sheet", {'format': 'csv'}).text
    header = csv.lstrip('﻿').split('\r\n')[1]
    assert header.endswith(',Cost to company,EIN,PAN,SSF number,CIT number,Bank,Account')
    assert ',EIN-7,123456789,10000000001,CIT-77,' in csv and '00123456000112' in csv


def test_the_month_view_adds_up_every_locked_run_of_the_month(taxed):  # noqa: F811
    demo, hr = taxed['demo'], taxed['hr']
    month = get(hr, '/reports/salary-sheet', MONTH)
    assert month.status == 200, month
    m = month.body
    assert m['run']['type'] == 'month' and [r['type'] for r in m['runs']] == ['regular', 'bonus']
    runs = [get(hr, f"/runs/{rid}/salary-sheet").body for rid in (taxed['run'], taxed['bonus'])]
    for k in ('gross', 'totalDeductions', 'net', 'employerTotal'):
        assert D(m['totals'][k]) == sum((D(r['totals'][k]) for r in runs), D(0)), k
    for kind in ('earnings', 'deductions'):
        for code, v in m['totals'][kind].items():
            assert D(v) == sum((D(r['totals'][kind].get(code, 0)) for r in runs), D(0)), code
    assert [r['employeeId'] for r in m['rows']] == [demo['sita'], demo['ram']]
    one_run = get(hr, '/reports/salary-sheet', {**MONTH, 'runId': taxed['bonus']}).body
    assert one_run['run']['type'] == 'bonus' and one_run['totals']['net'] == runs[1]['totals']['net']
    # The shared filters use the placement saved with each payslip.
    assert get(hr, '/reports/salary-sheet', {**MONTH, 'orgUnitId': PLANT}).body['rows'] == []
    assert len(get(hr, '/reports/salary-sheet', {**MONTH, 'orgUnitId': ACCOUNTS}).body['rows']) == 2
    assert [r['employeeId'] for r in get(hr, '/reports/salary-sheet', {**MONTH, 'employeeId': demo['ram']}).body['rows']] == [demo['ram']]


def test_the_month_file_has_rigos_columns_and_a_grand_total(taxed):  # noqa: F811
    hr = taxed['hr']
    r = get(hr, '/reports/salary-sheet', {**MONTH, 'format': 'csv'})
    assert r.status == 200 and 'salary-sheet-2083-05.csv' in r.headers['Content-Disposition']
    lines = r.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0].startswith('Employee Name,EID,EIN,Pay days,')
    assert ',Gross Income,' in lines[0] and lines[0].endswith(',Total Deduction,Net Salary,PAN,SSF Number,CIT Number,Bank,A/C')
    assert lines[-1].startswith('Grand Total,')
    assert '123456789' in r.text and '00123456000112' in r.text
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'salary_sheet' AND table_name = 'payroll_period'")['n'] == 1
    bonus = get(hr, '/reports/salary-sheet', {**MONTH, 'runId': taxed['bonus'], 'format': 'csv'})
    assert 'salary-sheet-2083-05-bonus.csv' in bonus.headers['Content-Disposition']


def test_only_payroll_staff_see_the_month_sheet(taxed, login_as):  # noqa: F811
    assert get(None, '/reports/salary-sheet', MONTH).status == 401
    sita = login_as(['employee'], taxed['demo']['sita']).token
    assert get(sita, '/reports/salary-sheet', MONTH).status == 403


def test_the_footer_lines_come_from_settings_in_their_layout(taxed, login_as):  # noqa: F811
    hr = taxed['hr']
    page = get(hr, '/reports/salary-sheet', {**MONTH, 'format': 'html'}).text
    assert 'Prepared by' in page and 'Approved by' in page and 'signs row' in page
    admin = login_as(['admin', 'hr']).token

    def put(body):
        return Client().put('/api/v1/settings/payroll.policy', json.dumps(body), content_type='application/json',
                            HTTP_AUTHORIZATION=f'Bearer {admin}')
    assert put({'sheetFooter': ['x' * 81]}).status_code == 400
    assert put({'sheetFooterLayout': 'diagonal'}).status_code == 400
    assert put({'sheetFooter': ['Prepared by (HR)', '', 'Verified by (Finance)', 'Received by'], 'sheetFooterLayout': 'column'}).status_code == 200
    stored = one("SELECT value FROM company_setting WHERE company_id = %s AND key = 'payroll.policy'", [taxed['demo']['company_id']])['value']
    assert stored['sheetFooter'] == ['Prepared by (HR)', 'Verified by (Finance)', 'Received by']
    page = get(hr, f"/runs/{taxed['run']}/salary-sheet", {'format': 'html'}).text
    assert 'signs column' in page and 'Verified by (Finance)' in page and 'Received by' in page and 'Checked by' not in page
    month = get(hr, '/reports/salary-sheet', MONTH).body
    assert month['footer'] == {'lines': ['Prepared by (HR)', 'Verified by (Finance)', 'Received by'], 'layout': 'column'}
