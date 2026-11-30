"""PR-7 (docs/rigo-parity/09-payroll-reports.md): Rigo's Annual Tax Calculation, read from the stored tax working of
each person's latest locked payslip and the year's payslip lines."""
from __future__ import annotations

from engines.payroll.numeric import D

from empora.payroll.annual_report import band_columns

from .helpers import execute, get, one, rows
from .test_deposit_sheets import taxed  # noqa: F401  (the fixture: Bhadra 2083, a locked regular and a locked bonus run)

FY = {'fiscalYearStart': 2083}
TAIL = ['Total Annual Tax', 'Female Rebate', 'Medical Tax Credit', 'Add on SST', 'Add on TDS', 'SST/TDS Payable', 'SST Paid',
        'TDS Paid', 'Excess TDS']


def headers(body):
    return [c['header'] for c in body['columns']]


def test_rigos_columns_in_rigos_order_with_the_years_bands(taxed):  # noqa: F811
    r = get(taxed['hr'], '/reports/annual-tax', FY)
    assert r.status == 200, r
    h = headers(r.body)
    assert h[:5] == ['Name', 'EID', 'Gender', 'T Status', 'Ref Month']
    assert h[-9:] == TAIL
    bands = h[h.index('Taxable Income') + 1:h.index('Total Annual Tax')]
    assert bands == ['1% Amount', '1% Tax', '10% Amount', '10% Tax', '20% Amount', '20% Tax', '27% Amount', '27% Tax', '29% Amount', '29% Tax']
    assert 'Basic salary' in h[5:h.index('Other Assessable Income')] or any(x.lower().startswith('basic') for x in h[5:])
    assert [c['header'] for c in band_columns(2082)][::2] == ['1% Amount', '10% Amount', '20% Amount', '30% Amount', '36% Amount', '39% Amount']


def test_each_row_adds_up_to_the_liability_on_the_latest_payslip(taxed):  # noqa: F811
    demo = taxed['demo']
    body = get(taxed['hr'], '/reports/annual-tax', FY).body
    h = {c['header']: c['key'] for c in body['columns']}
    heads = [c['key'] for c in body['columns'] if c['key'].startswith('head:')]
    for row in body['rows']:
        latest = one("""SELECT p.inputs_snapshot #> '{result,tax}' AS t FROM payslip p JOIN payroll_run r ON r.id = p.run_id
                        WHERE p.employee_id = %s AND r.locked_at IS NOT NULL ORDER BY r.locked_at DESC LIMIT 1""", [row['employeeId']])['t']
        band_tax = sum((D(row[h[f'{p}% Tax']]) for p in ('1', '10', '20', '27', '29')), D(0))
        assert band_tax == D(row['totalAnnualTax']) == D(latest['grossTax'])
        assert D(row['totalAnnualTax']) - D(row['femaleRebate']) - D(row['medicalCredit']) == D(row['payable']) == D(latest['annualTax'])
        assert sum((D(row[k]) for k in heads), D(0)) + D(row['otherIncome']) + D(row['openingIncome']) == D(row['annualGross'])
        assert D(row['annualGross']) == D(latest['projectedAnnualTaxable'])
        assert D(row['taxableIncome']) == D(latest['taxableAfterDeductions'])
        assert D(row['rfEligible']) == D(latest['retirementDeduction'])
        paid = one('SELECT sum(tds)::text AS t FROM payslip p JOIN payroll_run r ON r.id = p.run_id WHERE p.employee_id = %s AND r.locked_at IS NOT NULL',
                   [row['employeeId']])['t']
        assert D(row['sstPaid']) + D(row['tdsPaid']) == D(paid)
        assert D(row['excessTds']) == max(D(0), D(paid) - D(row['payable']))
        assert row['refMonth'] == 'Bhadra - 2083'
    sita = next(r for r in body['rows'] if r['employeeId'] == demo['sita'])
    bonus_tds = one('SELECT tds::text AS t FROM payslip WHERE run_id = %s AND employee_id = %s', [taxed['bonus'], demo['sita']])['t']
    assert D(sita['addOnTds']) + D(sita['addOnSst']) == D(bonus_tds) > 0
    assert D(sita['rfCit']) > 0 and D(sita['rfSsf']) > 0
    # Bhadra is the 2nd month of the year: Sita's CIT is what was paid plus 5,000 for each of the ten months to come.
    cit_paid = one("""SELECT sum(l.amount)::text AS t FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                      WHERE p.employee_id = %s AND l.component_code = 'CIT'""", [demo['sita']])['t']
    assert D(sita['rfCit']) == D(cit_paid) + D('5000') * 10
    assert body['grandTotal']['payable'] == f"{sum((D(r['payable']) for r in body['rows']), D(0)):.2f}"


def test_the_state_filter_follows_the_exit_date(taxed):  # noqa: F811
    demo, hr = taxed['demo'], taxed['hr']
    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [demo['ram']])
    active = get(hr, '/reports/annual-tax', FY).body['rows']
    retired = get(hr, '/reports/annual-tax', {**FY, 'state': 'retired'}).body['rows']
    everyone = get(hr, '/reports/annual-tax', {**FY, 'state': 'all'}).body['rows']
    assert [r['employeeId'] for r in active] == [demo['sita']]
    assert [r['employeeId'] for r in retired] == [demo['ram']]
    assert len(everyone) == 2


def test_the_additional_view_adds_ein_pan_and_the_monthly_tds(taxed):  # noqa: F811
    demo, hr = taxed['demo'], taxed['hr']
    execute("UPDATE employee SET alt_code = 'EIN-1' WHERE id = %s", [demo['sita']])
    body = get(hr, '/reports/annual-tax', {**FY, 'view': 'additional'}).body
    h = headers(body)
    assert h[:6] == ['Name', 'EID', 'EIN', 'PAN', 'Marital Status', 'Gender']
    assert h[-12:][0] == 'TDS Shrawan' and h[-1] == 'TDS Ashadh'
    sita = next(r for r in body['rows'] if r['employeeId'] == demo['sita'])
    assert sita['ein'] == 'EIN-1' and sita['pan'].startswith('*****')
    month = one('SELECT sum(tds)::text AS t FROM payslip WHERE employee_id = %s AND run_id IN (%s, %s)',
                [demo['sita'], taxed['run'], taxed['bonus']])['t']
    assert D(sita['tds5']) == D(month) and D(sita['tds4']) == 0
    csv = get(hr, '/reports/annual-tax', {**FY, 'view': 'additional', 'format': 'csv'})
    assert '123456789' in csv.text and csv.text.lstrip('﻿').startswith('Name,EID,EIN,PAN,')
    assert [a['action'] for a in rows("SELECT action FROM audit_log WHERE table_name = 'payroll_annual_tax'")] == ['export']


def test_additional_ssf_and_the_education_fee_have_their_own_columns(taxed):  # noqa: F811
    # Cluster 10's Additional SSF (PP-3, a retirement contribution) and children's education fee (PP-4, a deduction).
    body = get(taxed['hr'], '/reports/annual-tax', FY).body
    h = headers(body)
    assert h.index('CIT') < h.index('Additional SSF') < h.index('Other Fund') < h.index('Total RF')
    assert h.index('Insurance') < h.index('Education Fee') < h.index('Donation') < h.index('Taxable Income')
    for row in body['rows']:
        latest = one("""SELECT p.inputs_snapshot #> '{result,tax}' AS t FROM payslip p JOIN payroll_run r ON r.id = p.run_id
                        WHERE p.employee_id = %s AND r.locked_at IS NOT NULL ORDER BY r.locked_at DESC LIMIT 1""", [row['employeeId']])['t']
        assert D(row['educationFee']) == D(latest.get('educationFeeDeduction') or 0)
        assert D(row['rfTotal']) == sum((D(row[k]) for k in ('rfSsf', 'rfPf', 'rfCit', 'rfSsfAdditional', 'rfOther', 'rfOpening')), D(0))
    assert 'rfSsfAdditional' in body['grandTotal'] and 'educationFee' in body['grandTotal']
