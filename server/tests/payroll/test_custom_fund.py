"""PR-22 (docs/rigo-parity/09-payroll-reports.md): Rigo's Custom Retirement Fund and the Other Fund sheet of Retirement
Fund Deposit, from the pay heads marked as a retirement fund."""
from __future__ import annotations

import pytest

from engines.payroll.numeric import D

from empora.db.models import Payslip, PayslipLine, SalaryComponent

from .helpers import attendance_for, get, master_data, patch, post
from .test_report_placement import lock


def _month(hr, demo, bs_month, start, end, nlf):
    """A locked regular run of the month, the fund withheld as given ({employee key: amount})."""
    for key in ('sita', 'ram'):
        attendance_for(demo[key], start, end)
    p = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': bs_month})
    run = post(hr, '/runs', {'periodId': p.body['period']['id']}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    for key, amount in nlf.items():
        slip = Payslip.objects.get(run_id=run, employee_id=demo[key])
        PayslipLine.objects.create(payslip=slip, component_code='NLF', type='deduction', name_en='Welfare fund', amount=amount,
                                   basis={}, sort_order=900)
    lock(hr, run)
    return run


@pytest.fixture
def funded(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    version = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for key, amount in (('sita', '60000.00'), ('ram', '30000.00')):
        post(hr, '/assignments', {'employeeId': demo[key], 'structureVersionId': version, 'from': '2026-01-01',
                                  'baseAmounts': {'BASIC': amount}})
    r = post(hr, '/components', {'code': 'NLF', 'nameEn': 'Welfare fund', 'type': 'deduction', 'retirementFund': True})
    assert r.status == 201, r
    _month(hr, demo, 5, '2026-08-17', '2026-09-16', {'sita': '1500.00'})
    _month(hr, demo, 6, '2026-09-17', '2026-10-17', {'sita': '1600.00', 'ram': '700.00'})
    return {'demo': demo, 'hr': hr}


def test_a_custom_fund_month_by_month_and_its_other_fund_sheet(funded):
    demo, hr = funded['demo'], funded['hr']
    assert get(hr, '/reports/custom-fund').body['funds'] == [{'code': 'NLF', 'name': 'Welfare fund'}]
    r = get(hr, '/reports/custom-fund', {'code': 'NLF', 'from': '2083-05', 'to': '2083-06'})
    assert r.status == 200, r
    a = r.body
    assert [c['header'] for c in a['columns']] == ['Employee Name', 'EID', 'Status', 'Bhadra - 2083', 'Ashwin - 2083', 'Total']
    rows = {x['employeeId']: x for x in a['rows']}
    assert (rows[demo['sita']]['m:2083-05'], rows[demo['sita']]['m:2083-06'], rows[demo['sita']]['total']) == ('1500.00', '1600.00', '3100.00')
    assert (rows[demo['ram']]['m:2083-05'], rows[demo['ram']]['total']) == ('0.00', '700.00')
    grand = a['footer'][0]
    assert (grand['name'], grand['m:2083-06'], grand['total']) == ('Grand Total', '2300.00', '3800.00')
    # The totals are the fund's payslip lines.
    assert D(grand['total']) == sum(D(x) for x in PayslipLine.objects.filter(component_code='NLF').values_list('amount', flat=True))
    # The Other Fund sheet of Ashwin: one row per person and fund, its total the report's Ashwin column.
    other = get(hr, '/reports/retirement-deposit', {'bsYear': 2083, 'bsMonth': 6, 'fund': 'other'}).body
    assert [(x['sn'], x['employeeId'], x['fund'], x['amount']) for x in other['rows']] == [
        (1, demo['sita'], 'Welfare fund', '1600.00'), (2, demo['ram'], 'Welfare fund', '700.00')]
    assert other['grandTotal'] == {'amount': grand['m:2083-06']}
    csv = get(hr, '/reports/custom-fund', {'code': 'NLF', 'from': '2083-05', 'to': '2083-06', 'format': 'csv'})
    assert 'custom-retirement-fund-nlf-2083-05-to-2083-06.csv' in csv.headers['Content-Disposition']
    assert csv.text.rstrip().splitlines()[-1].startswith('Grand Total')
    # Only heads marked as a retirement fund; SSF, PF and CIT keep their own sheets.
    assert get(hr, '/reports/custom-fund', {'code': 'BASIC', 'from': '2083-05', 'to': '2083-06'}).status == 400
    assert patch(hr, '/components/SSF_EE', {'retirementFund': True}).status in (400, 403)
    assert not SalaryComponent.objects.get(company_id=demo['company_id'], code='SSF_EE').retirement_fund
    assert get(hr, '/reports/custom-fund', {'code': 'NLF', 'from': '2083-05'}).status == 400
