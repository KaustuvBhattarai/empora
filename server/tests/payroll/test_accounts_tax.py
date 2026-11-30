"""Accounts & Tax fields as Rigo holds them (docs/rigo-parity/08-payroll-setup.md PS-13; empora/payroll/pay_profile.py)."""
from __future__ import annotations

import json

import pytest
from django.test import Client

from .helpers import attendance_for, execute, get, master_data, one, post

BHADRA = ('2026-08-17', '2026-09-16')


def call(method, token, path, body=None):
    kw = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if method == 'get':
        return Client().get(path, **kw)
    return Client().put(path, json.dumps(body or {}), content_type='application/json', **kw)


@pytest.fixture
def hr(demo, login_as):
    return login_as(['hr']).token


def test_every_rigo_field_is_kept_as_rigo_shows_it(demo, hr):
    path = f"/api/v1/payroll/employees/{demo['sita']}/accounts-tax"
    blank = call('get', hr, path).json()
    # Never set: every flag blank, not No.
    for k in ('localEmployee', 'doNotCalculateTax', 'doNotCalculateSalary', 'citEnabled', 'taxPaidAs', 'payThrough'):
        assert blank[k] is None
    saved = call('put', hr, path, {'taxPaidAs': 'couple', 'payThrough': 'bank', 'citEnabled': True, 'ssfEnabled': True,
                                   'localEmployee': None, 'doNotCalculateTax': False, 'gratuityNo': 'G-17',
                                   'additionalBank': 'Himalayan Bank Limited', 'additionalAccount': '01234567890123'})
    assert saved.status_code == 200, saved.content
    v = saved.json()
    # CIT "Enabled" is kept even though Sita has no CIT declaration; a blank flag stays blank. Do not calculate tax is the
    # tax mode (PS-6): No leaves her on the slabs, which Rigo shows blank.
    assert v['citEnabled'] is True and v['localEmployee'] is None and v['doNotCalculateTax'] is None
    assert v['taxMode'] == 'slab' and v['fixedTaxRate'] is None
    assert v['taxPaidAs'] == 'couple' and v['taxPaidAsEffective'] == 'couple' and v['gratuityNo'] == 'G-17'
    assert v['additionalBank'] == 'Himalayan Bank Limited' and v['additionalAccount'] == '****0123'
    stored = one('SELECT bank2_account_enc, bank2_account_last4 FROM employee_pay_profile WHERE employee_id = %s', [demo['sita']])
    assert stored['bank2_account_last4'] == '0123' and b'01234567890123' not in bytes(stored['bank2_account_enc'])
    # A field left out keeps its value; null clears it.
    again = call('put', hr, path, {'taxPaidAs': None}).json()
    assert again['taxPaidAs'] is None and again['citEnabled'] is True
    assert call('put', hr, path, {'taxPaidAs': 'widowed'}).status_code == 400


def test_tax_fields_are_the_employee_tax_mode(demo, hr, login_as):
    from tests.web.factories import set_safeguards
    path = f"/api/v1/payroll/employees/{demo['sita']}/accounts-tax"

    def mode():
        return one('SELECT tax_mode, flat_tax_rate FROM employee WHERE id = %s', [demo['sita']])
    v = call('put', hr, path, {'fixedTaxRate': '15'}).json()
    assert v['taxMode'] == 'flat' and v['fixedTaxRate'] == '15.00' and v['doNotCalculateTax'] is None
    assert mode()['tax_mode'] == 'flat' and str(mode()['flat_tax_rate']) == '0.1500'
    v = call('put', hr, path, {'doNotCalculateTax': True, 'fixedTaxRate': None}).json()
    assert v['taxMode'] == 'none' and v['doNotCalculateTax'] is True and v['fixedTaxRate'] is None
    assert call('put', hr, path, {'doNotCalculateTax': True, 'fixedTaxRate': '10'}).status_code == 400
    v = call('put', hr, path, {'doNotCalculateTax': None}).json()
    assert v['taxMode'] == 'slab' and mode()['flat_tax_rate'] is None
    # With HR maker-checker on, the change waits for a second HR user, as the profile's Income tax section does.
    login_as(['hr'])   # the second HR user who can approve it
    set_safeguards(demo['company_id'], maker_checker=True, separate_approver=False)
    r = call('put', hr, path, {'fixedTaxRate': '20'})
    assert r.status_code == 200, r.content
    v = r.json()
    assert v['taxMode'] == 'slab' and v['taxModePending'] is True


def test_pay_follows_the_fields(demo, hr):
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
        attendance_for(emp, *BHADRA)
    execute("UPDATE employee SET marital_status = 'single' WHERE id = %s", [demo['sita']])
    # Sita pays tax as a couple; Ram is paid in cash with no bank account and then marked Do not calculate salary.
    call('put', hr, f"/api/v1/payroll/employees/{demo['sita']}/accounts-tax", {'taxPaidAs': 'couple'})
    call('put', hr, f"/api/v1/payroll/employees/{demo['ram']}/accounts-tax", {'payThrough': 'cash'})
    execute('UPDATE employee SET bank_account_enc = NULL, bank_account_last4 = NULL WHERE id = %s', [demo['ram']])
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period}).body['id']
    pf = post(hr, f'/runs/{run}/preflight').body
    missing = next((b for b in pf['blockers'] if b['code'] == 'missing_master_data'), None)
    assert missing is None or not any(e.startswith('E002') for e in missing['employees'])
    assert post(hr, f'/runs/{run}/compute').status == 200
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, demo['sita']])['inputs_snapshot']
    assert snap['input']['employee']['maritalStatus'] == 'couple'

    call('put', hr, f"/api/v1/payroll/employees/{demo['ram']}/accounts-tax", {'doNotCalculateSalary': True})
    period6 = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 6}).body['period']['id']
    execute("UPDATE payroll_run SET status = 'locked', locked_at = now() WHERE id = %s", [run])
    run6 = post(hr, '/runs', {'periodId': period6}).body['id']
    pf6 = post(hr, f'/runs/{run6}/preflight').body
    left = next(w for w in pf6['warnings'] if w['code'] == 'not_paid_through_payroll')
    assert any(e.startswith('E002') and 'Do not calculate salary' in e for e in left['employees'])
    assert pf6['info']['employees'] == 1
