"""Children's education fees and housing insurance for tax (docs/rigo-parity PP-4 and PR-9; empora/payroll/education_fee.py,
engines/payroll/tax.py, migration 0102)."""
from __future__ import annotations

import base64
import importlib
import json
from decimal import Decimal as D

import pytest
from django.test import Client

from engines.payroll.tax import compute_tds
from empora.payroll import education_fee

from .helpers import attendance_for, execute, get, master_data, one, post

BHADRA = ('2026-08-17', '2026-09-16')
PDF = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-1.4\n%%EOF').decode()
SCHEDULE = {'fiscalYearStart': 2083, 'nonResidentRate': '0.25', 'bands': {'all': [{'upTo': '1000000', 'rate': '0.01', 'sst': True},
                                                                                   {'upTo': None, 'rate': '0.10'}]}}
DEDUCTIONS = {'retirementCap': '500000', 'retirementFraction': '0.333333', 'retirementDivisor': '3', 'lifePremiumCap': '40000',
              'healthPremiumCap': '20000', 'remoteArea': {'A': '50000'}, 'disabilityExtraFraction': '0.5', 'medicalCreditRate': '0.15',
              'medicalCreditCap': '1500', 'femaleRebate': '0.1'}


def _tax(deductions, **extra):
    z = D(0)
    return compute_tds({'schedule': SCHEDULE, 'deductions': deductions, 'regime': 'none', 'isResident': True, 'gender': 'male',
                        'maritalStatus': 'single', 'remunerationOnlyIncome': True, 'remoteAreaClass': None, 'disability': False,
                        'monthTaxable': D('150000'), 'recurringTaxable': D('150000'), 'futureOneOffs': z, 'ytdTaxable': z,
                        'ytdTdsPaid': z, 'monthRetirement': z, 'recurringRetirement': z, 'ytdRetirement': z,
                        'otherRetirementAnnual': z, 'lifePremium': z, 'healthPremium': z, 'medicalCost': z, 'monthIndexInFy': 1,
                        'deductFullTaxNow': False, 'isFinalSettlement': False, **extra})


def test_the_engine_deducts_both_only_under_a_rule_that_has_them():
    paid = {'housingPremium': D('15000'), 'educationFee': D('120000')}
    without = _tax(DEDUCTIONS, **paid)
    assert 'housingInsuranceDeduction' not in without and 'educationFeeDeduction' not in without
    assert without['taxableAfterDeductions'] == '1800000.00'
    rule = {**DEDUCTIONS, 'housingInsuranceCap': '10000', 'educationFee': {'rate': '0.25', 'cap': '25000'}}
    t = _tax(rule, **paid)
    # Housing: up to the cap; education: 25% of 1,20,000 is 30,000, capped at 25,000.
    assert t['housingInsuranceDeduction'] == '10000.00' and t['educationFeeDeduction'] == '25000.00'
    assert t['taxableAfterDeductions'] == '1765000.00'
    assert D(t['annualTax']) == D(without['annualTax']) - D('3500')
    small = _tax(rule, housingPremium=D('4000'), educationFee=D('40000'))
    assert small['housingInsuranceDeduction'] == '4000.00' and small['educationFeeDeduction'] == '10000.00'


def call(method, token, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if method == 'get':
        return c.get(path, body or {}, **kw)
    return getattr(c, method)(path, json.dumps(body or {}), content_type='application/json', **kw)


def _approve_proposal():
    """Run migration 0102's proposal on this database and approve it, as a platform administrator would."""
    from django.apps import apps

    from empora.db.models import RuleVersion
    from empora.payroll.services import approve_rule_version
    importlib.import_module('empora.db.migrations.0102_education_fee').forward(apps, None)
    pending = RuleVersion.objects.filter(rule_key='tax.deductions', approved_at__isnull=True, valid_from_ad='2026-07-17').get()
    assert pending.value['educationFee'] == {'rate': '0.25', 'cap': '25000'} and pending.value['housingInsuranceCap'] == '10000'
    assert education_fee.fee_rule(2083) is None  # pending: not used
    # A test runs in one transaction, so the seeded version and this one share created_at; in an upgrade the proposal
    # is newer, and the newer of two versions starting the same day is the one in force.
    execute("UPDATE rule_version SET created_at = created_at + interval '1 minute' WHERE id = %s", [pending.pk])
    approve_rule_version(str(pending.pk), actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    return pending.pk


@pytest.fixture
def setup(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                     'baseAmounts': {'BASIC': '150000.00'}}).status == 201
    attendance_for(demo['sita'], *BHADRA)
    kid = one("INSERT INTO employee_family (employee_id, name, relation) VALUES (%s, 'Asha', 'daughter') RETURNING id", [demo['sita']])['id']
    wife = one("INSERT INTO employee_family (employee_id, name, relation) VALUES (%s, 'Gita', 'spouse') RETURNING id", [demo['sita']])['id']
    return {'hr': hr, 'demo': demo, 'kid': str(kid), 'wife': str(wife)}


def _proof(login):
    from empora.files.service import upload
    return upload(login.user, {'purpose': 'tax_proof', 'filename': 'school-fee.pdf', 'dataUrl': PDF})['id']


def _bhadra(hr, sita):
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period, 'employeeIds': [sita]}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    ps = one('SELECT id FROM payslip WHERE run_id = %s', [run])['id']
    return run, get(hr, f'/payslips/{ps}').body


def test_an_employee_claims_a_fee_and_tax_follows_the_approved_rule(setup, login_as):
    hr, demo = setup['hr'], setup['demo']
    me = login_as(['employee'], demo['sita'])
    mine = call('get', me.token, '/api/v1/me/education-fees').json()
    assert [c['name'] for c in mine['children']] == ['Asha']
    entry = {'familyId': setup['kid'], 'fiscalYearStart': 2083, 'payments': [{'paidOn': '2026-08-01', 'amount': '70000.00'},
                                                                              {'paidOn': '2026-10-01', 'amount': '50000.00'}]}
    # Proof is required, and only a son or daughter from the family record can be chosen.
    assert call('post', me.token, '/api/v1/me/education-fees', entry).status_code == 400
    proof = _proof(me)
    assert call('post', me.token, '/api/v1/me/education-fees', {**entry, 'familyId': setup['wife'], 'proofFileIds': [proof]}).status_code == 400
    sent = call('post', me.token, '/api/v1/me/education-fees', {**entry, 'proofFileIds': [proof], 'note': 'school fees'})
    assert sent.status_code == 201, sent.content
    assert sent.json()['state'] == 'request' and sent.json()['paid'] == '120000.00'

    # A pending entry does not change tax.
    _approve_proposal()
    run, before = _bhadra(hr, demo['sita'])
    assert D(before['tax'].get('educationFeeDeduction') or 0) == 0

    # HR approves it in the approvals inbox; the year's deduction is min(25% x 1,20,000, 25,000) and TDS falls.
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'education_fee' AND object_id = %s", [sent.json()['id']])
    from empora.core.auth import resolve_session
    from empora.workflow.service import act
    act(instance_id=str(inst['id']), user=resolve_session(hr), decision='approve', reason=None)
    assert post(hr, f'/runs/{run}/compute').status == 200
    ps = one('SELECT id FROM payslip WHERE run_id = %s', [run])['id']
    after = get(hr, f'/payslips/{ps}').body
    assert after['tax']['educationFeeDeduction'] == '25000.00'
    tds = lambda body: D(next(ln['amount'] for ln in body['lines'] if ln['code'] == 'TDS'))  # noqa: E731
    assert tds(after) < tds(before)
    assert any('education fee deduction of 25000.00' in str(x) for x in after['payslip'].get('explain') or after.get('explain') or [])

    # The summary's eligible amount is what the tax calculation used.
    summary = call('get', hr, '/api/v1/payroll/education-fees/summary', {'fy': 2083}).json()
    assert summary['rows'][0]['paid'] == '120000.00' and summary['rows'][0]['eligible'] == after['tax']['educationFeeDeduction']
    listed = call('get', hr, '/api/v1/payroll/education-fees', {'fy': 2083, 'state': 'approved'}).json()['rows']
    assert [x['child']['name'] for x in listed] == ['Asha'] and listed[0]['reviewedBy']


def test_hr_assigns_an_entry_and_housing_insurance_is_capped(setup, login_as):
    hr, demo = setup['hr'], setup['demo']
    hr_login = login_as(['hr'])
    proof = _proof(hr_login)
    made = call('post', hr_login.token, '/api/v1/payroll/education-fees',
                {'employeeId': demo['sita'], 'familyId': setup['kid'], 'fiscalYearStart': 2083, 'proofFileIds': [proof],
                 'payments': [{'paidOn': '2026-08-05', 'amount': '40000.00'}]})
    assert made.status_code == 201, made.content
    assert made.json()['state'] == 'assigned'
    fixed = call('patch', hr_login.token, f"/api/v1/payroll/education-fees/{made.json()['id']}",
                 {'payments': [{'paidOn': '2026-08-05', 'amount': '60000.00'}]})
    assert fixed.status_code == 200 and fixed.json()['paid'] == '60000.00'

    # HR declares a housing insurance premium of 15,000; the FY 2083/84 rule caps it at 10,000 once approved.
    assert call('put', hr, '/api/v1/payroll/declarations', {'employeeId': demo['sita'], 'fiscalYearStart': 2083,
                                                            'housingPremium': '15000.00', 'submit': True}).status_code == 200
    caps = call('get', hr, '/api/v1/payroll/declarations', {'employeeId': demo['sita'], 'fiscalYearStart': 2083}).json()
    assert caps['declaration']['housing_premium'] == '15000.00' and caps['caps']['housingInsuranceCap'] is None
    _approve_proposal()
    caps = call('get', hr, '/api/v1/payroll/declarations', {'employeeId': demo['sita'], 'fiscalYearStart': 2083}).json()['caps']
    assert caps['housingInsuranceCap'] == '10000' and caps['educationFee'] == {'rate': '0.25', 'cap': '25000'}
    assert caps['donationCap'] == '300000'
    _, slip = _bhadra(hr, demo['sita'])
    assert slip['tax']['housingInsuranceDeduction'] == '10000.00' and slip['tax']['educationFeeDeduction'] == '15000.00'

    # Cancelled entries stop counting.
    assert call('delete', hr_login.token, f"/api/v1/payroll/education-fees/{made.json()['id']}").status_code == 200
    assert education_fee.totals(demo['company_id'], [demo['sita']], 2083) == {}
