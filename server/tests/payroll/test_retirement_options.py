"""PS-17: Rigo's Retirement Fund (Pay SSF to Employee, Other Fund, External CIT) and PF Deduction Options (Default PF,
Fixed amount, Fixed percentage of chosen heads, beside the SSF)."""
from __future__ import annotations

import json
from decimal import Decimal

from django.test import Client

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from empora.db.models import Employee, TaxDeclaration
from tests.support.sql import one
from tests.web.factories import set_safeguards

from .helpers import execute, post, put
from .test_payroll_exceptions import P5, regular, slip, w  # noqa: F401  (w is the fixture)

RF = {'code': 'RF', 'type': 'deduction', 'nameEn': 'Retirement fund', 'nameNe': None, 'dependsOnPaymentDays': False,
      'taxable': False, 'rounding': 'paisa', 'sortOrder': 245}


def _engine(regime='ssf', components=DEFAULT_COMPONENTS, base=None, **employee):
    emp = {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
           'regime': regime, 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None, **employee}
    return compute_payslip({
        'employee': emp, 'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 2},
        'components': components, 'baseAmounts': base or {'BASIC': '60000', 'DA': '10000'}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'sstPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': False},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def _lines(r) -> dict:
    return {ln['code']: ln for ln in r['lines']}


def test_pay_ssf_to_employee_pays_the_20_percent_as_taxable_pay_and_deducts_nothing():
    usual = _engine('ssf')
    paid = _engine('none', ssfPayToEmployee=True)
    lines = _lines(paid)
    assert lines['SSF_PAID']['type'] == 'earning' and lines['SSF_PAID']['taxable'] and lines['SSF_PAID']['amount'] == '12000.00'
    assert not {'SSF_EE', 'SSF_ER'} & set(lines)
    assert paid['employerStatutory'] == '0.00'
    assert Decimal(paid['gross']) == Decimal(usual['gross']) + 12000
    # The same 72,000 + 10,000 taxable pay as the usual SSF case (where the employer share counts as income).
    assert paid['taxable'] == usual['taxable']
    assert any(e['code'] == 'SSF_PAID' and 'Pay SSF to employee' in e['text'] for e in paid['explain'])


def test_a_custom_retirement_fund_head_lowers_taxable_income_within_the_cap():
    plain = _engine('none', [*DEFAULT_COMPONENTS, RF], base={'BASIC': '60000', 'RF': '5000'})
    fund = _engine('none', [*DEFAULT_COMPONENTS, {**RF, 'retirementFund': True}], base={'BASIC': '60000', 'RF': '5000'})
    assert _lines(fund)['RF']['basis']['retirementFund'] is True
    t0, t1 = plain['tax'], fund['tax']
    # 5,000 a month for the 11 months left (this one included): 55,000 off the year's taxable income (cap 5,00,000).
    assert Decimal(t0['taxableAfterDeductions']) - Decimal(t1['taxableAfterDeductions']) == Decimal('55000.00')
    assert Decimal(fund['tds']) < Decimal(plain['tds'])
    huge = _engine('none', [*DEFAULT_COMPONENTS, {**RF, 'retirementFund': True}], base={'BASIC': '60000', 'RF': '59000'})
    assert Decimal(huge['tax']['retirementDeduction']) <= Decimal(huge['tax']['retirementLimit'])


def test_a_pf_of_a_fixed_amount_or_percentage_runs_beside_the_ssf():
    fixed = _lines(_engine('ssf', pfMethod='fixed', pfValue='1500', pfBaseCodes=['BASIC']))
    assert fixed['PF_EE']['amount'] == '1500.00' and fixed['SSF_EE']['amount'] == '6600.00'
    pct = _engine('ssf', pfMethod='percent', pfValue='10', pfBaseCodes=['BASIC', 'DA'])
    assert _lines(pct)['PF_EE']['amount'] == '7000.00'
    assert any(e['code'] == 'PF_EE' and e['text'] == 'provident fund, 10% of BASIC + DA 70000.00' for e in pct['explain'])
    assert 'PF_ER' not in _lines(pct)


def _call(tok, method, path, body=None):
    c = getattr(Client(), method)
    res = c(path, json.dumps(body) if body is not None else None, content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')
    return res.status_code, (res.json() if res.content else None)


def test_hr_sets_the_options_on_the_record_and_the_run_uses_them(w):
    demo = w['demo']
    sita, ram = demo['sita'], demo['ram']
    set_safeguards(demo['company_id'], maker_checker=False)
    url = f"/api/v1/people/{ram}/profile/retirement"
    assert _call(w['hr'], 'put', url, {'pfMethod': 'fixed'})[0] == 400
    assert _call(w['hr'], 'put', url, {'pfMethod': 'percent', 'pfValue': '101'})[0] == 400
    status, body = _call(w['hr'], 'put', url, {'ssfPayToEmployee': False, 'pfMethod': 'fixed', 'pfValue': '1500'})
    assert status == 200, body
    status, body = _call(w['hr'], 'put', f"/api/v1/people/{sita}/profile/retirement", {'ssfPayToEmployee': True})
    assert status == 200, body
    status, prof = _call(w['hr'], 'get', f"/api/v1/people/{ram}/profile")
    assert prof['profile']['retirement'] == {'ssfPayToEmployee': False, 'pfMethod': 'fixed', 'pfValue': '1500.0000', 'pfBaseCodes': ['BASIC']}
    assert prof['retirementStatus']['regime'] in ('ssf', 'pf', 'none')
    execute("UPDATE employee SET regime = 'ssf' WHERE id IN (%s, %s)", [sita, ram])
    # External CIT on the declaration (HR) counts toward the retirement deduction.
    assert put(w['hr'], '/declarations', {'employeeId': ram, 'fiscalYearStart': 2083, 'externalCit': '24000'}).status == 200
    assert TaxDeclaration.objects.filter(employee_id=ram, external_cit=Decimal('24000')).exists()
    # A deduction head may count as an other fund; an earning may not.
    assert post(w['hr'], '/components', {'code': 'XRF', 'nameEn': 'Other fund', 'type': 'deduction', 'retirementFund': True}).status == 201
    assert post(w['hr'], '/components', {'code': 'XRE', 'nameEn': 'Bad', 'type': 'earning', 'retirementFund': True}).status == 400
    run = regular(w, P5)
    s_ram, s_sita = slip(w, run, ram), slip(w, run, sita)
    ram_lines = {ln['code']: ln for ln in s_ram['lines']}
    assert ram_lines['PF_EE']['amount'] == '1500.00' and 'SSF_EE' in ram_lines
    sita_lines = {ln['code']: ln for ln in s_sita['lines']}
    assert sita_lines['SSF_PAID']['amount'] == '8000.00' and 'SSF_EE' not in sita_lines and 'SSF_ER' not in sita_lines
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, ram])['inputs_snapshot']
    assert snap['input']['declaration']['otherRetirementAnnual'] == '24000.00'
    assert Employee.objects.filter(pk=sita, ssf_pay_to_employee=True).exists()
