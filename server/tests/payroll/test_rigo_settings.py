"""Rigo's payroll settings as company settings: the overtime hour divisor (208 by default, Rigo's 504 at HKU) and the
round-off of salary to whole numbers (on by default, off at HKU). Other companies keep their numbers."""
from __future__ import annotations

import json
from decimal import Decimal

from django.test import Client

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from empora.payroll.runs import payroll_policy


def _engine(divisor=208, rounding='half_up_rupee', basic='30000.37', ot_hours='10'):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 2},
        'components': DEFAULT_COMPONENTS, 'baseAmounts': {'BASIC': basic}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': ot_hours},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': True},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': divisor, 'rounding': rounding,
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def _ot(r) -> Decimal:
    return Decimal(next(ln['amount'] for ln in r['lines'] if ln['code'] == 'OT'))


def test_the_overtime_rate_is_basic_over_the_companys_divisor():
    mult = Decimal(rules_for_fy(2083)['ot.multiplier']['working'])
    for divisor in (208, 504):
        exact = Decimal(10) * Decimal('30000.37') / divisor * mult
        assert abs(_ot(_engine(divisor)) - exact) <= Decimal('0.5')
    assert _ot(_engine(504)) < _ot(_engine(208))


def test_round_off_off_keeps_the_paisa():
    on, off = _engine(rounding='half_up_rupee'), _engine(rounding='paisa')
    assert Decimal(on['net']) == Decimal(on['net']).to_integral_value()
    assert Decimal(off['net']) != Decimal(off['net']).to_integral_value()
    assert not any(ln['code'] == 'ROUNDING' for ln in off['lines'])


def test_the_settings_take_rigos_values_and_others_keep_the_defaults(demo, login_as):
    hr = login_as(['hr'])
    kw = {'HTTP_AUTHORIZATION': f'Bearer {hr.token}'}
    stored = Client().get('/api/v1/settings', **kw).json()['settings']
    policy = next(s['value'] for s in stored if s['key'] == 'payroll.policy')
    assert (payroll_policy(demo['company_id'])['hourlyDivisor'], payroll_policy(demo['company_id'])['rounding']) == (208, 'half_up_rupee')

    def put(**v):
        return Client().put('/api/v1/settings/payroll.policy', json.dumps({**policy, **v}), content_type='application/json', **kw)

    assert put(hourlyDivisor=505).status_code == 400
    assert put(hourlyDivisor=100).status_code == 400
    assert put(hourlyDivisor=504, rounding='paisa').status_code == 200
    p = payroll_policy(demo['company_id'])
    assert (p['hourlyDivisor'], p['rounding']) == (504, 'paisa')
