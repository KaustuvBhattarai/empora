"""PS-20: deemed (non-cash) income, as Rigo's Deemed income method has it: taxable, never paid. It raises taxable pay and
TDS but not gross or net pay, shows on the payslip as a non-cash benefit and on the tax certificate."""
from __future__ import annotations

from decimal import Decimal

from django.test import Client

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from empora.payroll.compliance import annual_summaries

from .helpers import execute, get, post
from .test_payroll_exceptions import P5, regular, slip, w  # noqa: F401  (w is the fixture)

CAR = {'code': 'CAR', 'type': 'deemed', 'nameEn': 'Company car', 'nameNe': None, 'dependsOnPaymentDays': False, 'taxable': True,
       'rounding': 'paisa', 'sortOrder': 99}


def _engine(components, base):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 2},
        'components': components, 'baseAmounts': base, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'sstPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': False},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def test_a_deemed_head_raises_taxable_pay_and_tds_but_not_gross_or_net():
    plain = _engine(DEFAULT_COMPONENTS, {'BASIC': '80000'})
    car = _engine([*DEFAULT_COMPONENTS, CAR], {'BASIC': '80000', 'CAR': '10000'})
    line = next(ln for ln in car['lines'] if ln['code'] == 'CAR')
    assert line['type'] == 'deemed' and line['amount'] == '10000.00'
    assert car['gross'] == plain['gross']
    assert Decimal(car['taxable']) == Decimal(plain['taxable']) + 10000
    assert Decimal(car['tds']) > Decimal(plain['tds'])
    # Net is lower only by the extra tax: the benefit itself is not paid.
    assert Decimal(car['net']) == Decimal(plain['net']) - (Decimal(car['tds']) - Decimal(plain['tds']))
    # Projected as recurring income for the year.
    assert Decimal(car['tax']['projectedAnnualTaxable']) - Decimal(plain['tax']['projectedAnnualTaxable']) == Decimal('110000.00')
    assert any(e['code'] == 'TAXABLE' and 'non-cash benefits 10000.00' in e['text'] for e in car['explain'])


def test_deemed_heads_through_the_api_the_payslip_and_the_certificate(w):
    ram = w['demo']['ram']
    r = post(w['hr'], '/components', {'code': 'CAR', 'nameEn': 'Company car', 'type': 'deemed', 'taxable': False})
    assert r.status == 201, r
    comps = {c['code']: c for c in get(w['hr'], '/components').body['components']}
    assert comps['CAR']['type'] == 'deemed' and comps['CAR']['taxable'] is True  # always taxable
    std = w['std']
    execute("""UPDATE salary_structure_version SET components = components || '[{"code": "CAR"}]'::jsonb WHERE id = %s""", [std])
    execute("""UPDATE salary_assignment SET base_amounts = base_amounts || '{"CAR": "5000.00"}'::jsonb WHERE employee_id = %s""", [ram])
    run = regular(w, P5)
    s = slip(w, run, ram)
    car = next(ln for ln in s['lines'] if ln['code'] == 'CAR')
    assert car['type'] == 'deemed' and car['amount'] == '5000.00'
    p = s['payslip']
    assert Decimal(p['gross']) == sum(Decimal(ln['amount']) for ln in s['lines'] if ln['type'] == 'earning')
    html = Client().get(f"/api/v1/payroll/payslips/{p['id']}/html", HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert html.status_code == 200 and 'Non-cash benefits' in html.content.decode()
    s_ = annual_summaries(w['demo']['company_id'], 2083, [ram])[0]
    heads = {h['code']: h for h in s_['incomeHeads']}
    assert heads['CAR']['name'] == 'Company car (non-cash)' and heads['CAR']['amount'] == '5000.00' and heads['CAR']['taxable']
    cert = Client().get(f"/api/v1/payroll/certificates/{ram}", {'kind': 'tax', 'fiscalYearStart': 2083},
                        HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert cert.status_code == 200 and 'Company car (non-cash)' in cert.content.decode()
