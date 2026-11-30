"""PP-20: Rigo's Charity and Donation. A donation to a tax-exempt organisation is deducted up to the lower of the amount,
5% of the adjusted income and the cap in force; one to the PM Disaster Relief Fund in full; the approved total in the
list is the donation the tax uses; the hints read the cap from the rule."""
from __future__ import annotations

import json
from decimal import Decimal

from django.test import Client

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from .helpers import execute, get, patch, post
from .test_payroll_exceptions import P5, regular, slip, w  # noqa: F401  (w is the fixture)


def _engine(donation='0', uncapped=None, basic='150000'):
    declaration = {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0',
                   'donation': donation}
    if uncapped is not None:
        declaration['donationUncapped'] = uncapped
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 2},
        'components': DEFAULT_COMPONENTS, 'baseAmounts': {'BASIC': basic}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'sstPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': False},
        'declaration': declaration, 'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def test_exempt_donations_are_capped_and_the_pm_fund_is_deducted_in_full():
    d = rules_for_fy(2083)['tax.deductions']
    cap, frac = Decimal(d['donationCap']), Decimal(d['donationFraction'])
    base = _engine()['tax']
    adjusted = Decimal(base['taxableAfterDeductions'])
    t = _engine('500000')['tax']
    assert Decimal(t['donationDeduction']) == min(Decimal('500000'), cap, adjusted * frac).quantize(Decimal('0.01'))
    pm = _engine('0', uncapped='250000')['tax']
    assert pm['pmReliefFundDeduction'] == '250000.00'
    assert Decimal(pm['taxableAfterDeductions']) == adjusted - 250000
    assert 'pmReliefFundDeduction' not in base


def test_approved_donations_feed_the_tax_and_the_hints_read_the_rule(w, login_as):
    demo = w['demo']
    ram, sita = demo['ram'], demo['sita']
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [ram])
    execute("""UPDATE salary_assignment SET base_amounts = '{"BASIC": "150000.00"}'::jsonb WHERE employee_id = %s""", [ram])
    r = post(w['hr'], '/donations', {'employeeId': ram, 'date': '2026-08-20', 'kind': 'exempt_entity', 'institution': 'School trust',
                                     'amount': '40000'})
    assert r.status == 201, r
    assert r.body['status'] == 'approved' and r.body['fiscalYearStart'] == 2083
    assert post(w['hr'], '/donations', {'employeeId': ram, 'date': '2026-08-21', 'kind': 'pm_relief_fund',
                                        'institution': "Prime Minister's Disaster Relief Fund", 'amount': '25000'}).status == 201
    assert post(w['hr'], '/donations', {'employeeId': ram, 'date': '2026-08-21', 'kind': 'gift', 'institution': 'X',
                                        'amount': '1'}).status == 400
    # A donation waiting for HR does not count, and a rejection says why.
    me = post(w['hr'], '/donations', {'employeeId': sita, 'date': '2026-08-22', 'kind': 'exempt_entity', 'institution': 'Temple',
                                      'amount': '5000'})
    assert me.status == 201
    execute("UPDATE donation_entry SET status = 'pending', reviewed_by = NULL WHERE id = %s", [me.body['id']])
    assert patch(w['hr'], f"/donations/{me.body['id']}", {'status': 'rejected'}).status == 400  # a rejection says why
    lst = get(w['hr'], '/donations', {'fy': 2083})
    assert lst.status == 200, lst
    assert lst.body['approvedExempt'] == '40000.00' and lst.body['approvedPmFund'] == '25000.00'
    cap = Decimal(lst.body['limits']['donationCap'])
    assert cap in (Decimal('100000.00'), Decimal('300000.00'))  # the 2083/84 version once approved
    decl = get(w['hr'], '/declarations', {'fiscalYearStart': 2083, 'employeeId': ram})
    assert decl.body['limits']['donationCap'] == lst.body['limits']['donationCap']
    run = regular(w, P5)
    t = slip(w, run, ram)['tax']
    # 40,000 is under the cap and 5% of the adjusted income; the PM fund donation is deducted in full.
    assert t['donationDeduction'] == '40000.00' and t['pmReliefFundDeduction'] == '25000.00'
    assert 'pmReliefFundDeduction' not in slip(w, run, sita)['tax']
    # An employee records their own donation; it waits for HR.
    tok = login_as(['employee'], sita).token
    res = Client().post('/api/v1/me/donations', json.dumps({'date': '2026-09-01', 'kind': 'exempt_entity', 'institution': 'Library',
                                                            'amount': '1200'}),
                        content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')
    assert res.status_code == 201 and res.json()['status'] == 'pending'
    mine = Client().get('/api/v1/me/donations', {'fy': 2083}, HTTP_AUTHORIZATION=f'Bearer {tok}').json()
    assert [d['institution'] for d in mine['donations']] == ['Temple', 'Library']
