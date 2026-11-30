"""Three of Rigo's company settings HKU has on that Empora lacked, as company settings that are off by default so other
companies keep their numbers: "Female rebate for all female employees", "Allow negative net salary" (Pay Calculation
Options) and "Allowance and overtime can be requested for the last N days" (Allowance & Overtime) for allowances."""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

from django.test import Client

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from empora.core.clock import npt_today
from empora.payroll.runs import payroll_policy

from .helpers import attendance_for, execute, one, post, set_policy
from .test_allowance_requests import setup_types
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)


def _engine(*, basic='30000.00', gender='male', marital='single', loans=(), ytd_taxable='0', month_index=2, policy=None,
            extras=None, regime='none'):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': gender, 'maritalStatus': marital, 'isResident': True,
                     'regime': regime, 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': month_index},
        'components': DEFAULT_COMPONENTS, 'baseAmounts': {'BASIC': basic}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': ytd_taxable, 'tdsPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': True},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': list(loans), 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'paisa',
                   'includeEmployerContributionInIncome': True, 'fullTime': True, **(policy or {})},
        'extras': extras or {},
    })


def _line(r, code) -> Decimal | None:
    return next((Decimal(ln['amount']) for ln in r['lines'] if ln['code'] == code), None)


# ---------------------------------------------------------------- allow negative net salary

def test_negative_net_off_cuts_a_loan_instalment_to_the_pay_left_and_on_takes_it_in_full():
    loan = [{'id': 'l1', 'code': 'LOAN', 'emi': '45000.00', 'remaining': '90000.00'}]
    off = _engine(loans=loan)
    assert 'LoanCapped' in off['flags'] and Decimal(off['net']) == 0
    assert _line(off, 'LOAN') == Decimal(off['gross']) - _line(off, 'TDS')
    on = _engine(loans=loan, policy={'allowNegativeNet': True})
    assert 'LoanCapped' not in on['flags'] and 'NegativeNet' in on['flags']
    assert _line(on, 'LOAN') == Decimal('45000.00')
    # To the paisa: net = gross - TDS - the whole instalment.
    assert Decimal(on['net']) == Decimal(on['gross']) - _line(on, 'TDS') - Decimal('45000.00') < 0
    assert on['loanInstallments'] == [{'loanId': 'l1', 'amount': '45000.00'}]
    # The tax is the same either way here: only the instalment moves.
    assert on['tds'] == off['tds']


def test_negative_net_withholds_the_whole_tax_due_and_off_withholds_what_the_pay_allows():
    # Ashadh, with a year's income on which no tax was withheld: the month must take more tax than the pay.
    kw = dict(basic='30000.00', ytd_taxable='3000000.00', month_index=12)
    off = _engine(**kw)
    on = _engine(**kw, policy={'allowNegativeNet': True})
    assert 'TdsCapped' in off['flags'] and Decimal(off['net']) == 0 and Decimal(off['tds']) == Decimal(off['gross'])
    assert 'TdsCapped' not in on['flags'] and 'NegativeNet' in on['flags']
    assert Decimal(on['tds']) > Decimal(off['tds'])
    assert Decimal(on['net']) == Decimal(on['gross']) - Decimal(on['tds'])
    # The projected tax is the same; only what is withheld this month differs.
    assert on['tax']['annualTax'] == off['tax']['annualTax']


# ---------------------------------------------------------------- female rebate for all female employees

def test_a_woman_filing_as_a_couple_gets_the_rebate_only_with_the_setting():
    single = _engine(basic='150000.00', gender='female')
    couple = _engine(basic='150000.00', gender='female', marital='couple')
    everyone = _engine(basic='150000.00', gender='female', marital='couple', extras={'femaleRebateAllFemale': True})
    assert Decimal(single['tax']['femaleRebate']) > 0
    assert couple['tax']['femaleRebate'] == '0.00'
    rebate = Decimal(everyone['tax']['femaleRebate'])
    # 10% of the tax before the rebate, to the paisa.
    assert rebate == (Decimal(everyone['tax']['grossTax']) * Decimal('0.10')).quantize(Decimal('0.01'))
    assert Decimal(everyone['tax']['annualTax']) == Decimal(couple['tax']['annualTax']) - rebate
    assert Decimal(everyone['tds']) < Decimal(couple['tds'])
    # A man filing as a couple is not touched by it.
    man = _engine(basic='150000.00', marital='couple')
    assert _engine(basic='150000.00', marital='couple', extras={'femaleRebateAllFemale': True})['tds'] == man['tds']


# ---------------------------------------------------------------- the settings, through the API and pay runs

def _settings(tok) -> dict:
    stored = Client().get('/api/v1/settings', HTTP_AUTHORIZATION=f'Bearer {tok}').json()['settings']
    return {s['key']: s['value'] for s in stored}


def _put(tok, key, value):
    return Client().put(f'/api/v1/settings/{key}', json.dumps(value), content_type='application/json',
                        HTTP_AUTHORIZATION=f'Bearer {tok}')


def test_the_settings_are_off_until_saved_and_take_rigos_values(w):
    cid = w['demo']['company_id']
    p = payroll_policy(cid)
    assert (p['femaleRebateAll'], p['allowNegativeNet']) == (False, False)
    stored = _settings(w['hr'])
    assert _put(w['hr'], 'payroll.policy', {**stored['payroll.policy'], 'allowNegativeNet': 'yes'}).status_code == 400
    r = _put(w['hr'], 'payroll.policy', {**stored['payroll.policy'], 'femaleRebateAll': True, 'allowNegativeNet': True})
    assert r.status_code == 200, r.content
    p = payroll_policy(cid)
    assert (p['femaleRebateAll'], p['allowNegativeNet']) == (True, True)
    att = stored['attendance.policy']
    assert _put(w['hr'], 'attendance.policy', {**att, 'allowancePastDatedDays': 91}).status_code == 400
    r = _put(w['hr'], 'attendance.policy', {**att, 'allowancePastDatedDays': 7})
    assert r.status_code == 200, r.content
    assert _settings(w['hr'])['attendance.policy']['allowancePastDatedDays'] == 7
    # Clearing it is "no limit" again.
    assert _put(w['hr'], 'attendance.policy', {**att, 'allowancePastDatedDays': None}).status_code == 200


def _couple_woman(w, basic='150000.00'):
    sita = w['demo']['sita']
    execute("UPDATE employee SET gender = 'female' WHERE id = %s", [sita])
    assert Client().put(f'/api/v1/payroll/employees/{sita}/accounts-tax', json.dumps({'taxPaidAs': 'couple'}),
                        content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr']}").status_code == 200
    execute("UPDATE salary_assignment SET base_amounts = %s WHERE employee_id = %s",
            [json.dumps({'BASIC': basic, 'ALLOWANCE': '0.00'}), sita])


def test_the_female_rebate_setting_lowers_a_couple_filing_womans_tax_in_a_run(w):
    _couple_woman(w)
    attendance_for(w['demo']['sita'], P5[2], P5[3])
    attendance_for(w['demo']['ram'], P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    before = slip(w, run, w['demo']['sita'])
    ram_before = slip(w, run, w['demo']['ram'])['payslip']
    assert before['tax']['femaleRebate'] == '0.00'
    set_policy(w['demo']['company_id'], femaleRebateAll=True)
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    after = slip(w, run, w['demo']['sita'])
    rebate = Decimal(after['tax']['femaleRebate'])
    assert rebate > 0 and Decimal(after['tax']['annualTax']) == Decimal(before['tax']['annualTax']) - rebate
    assert Decimal(after['payslip']['tds']) < Decimal(before['payslip']['tds'])
    assert Decimal(after['payslip']['net']) - Decimal(before['payslip']['net']) == \
        Decimal(before['payslip']['tds']) - Decimal(after['payslip']['tds'])
    snap = one('SELECT inputs_snapshot FROM payslip WHERE id = %s', [after['payslip']['id']])['inputs_snapshot']
    assert snap['input']['extras']['femaleRebateAllFemale'] is True
    # Ram (a man) keeps his numbers.
    ram_after = slip(w, run, w['demo']['ram'])['payslip']
    assert (ram_after['net'], ram_after['tds']) == (ram_before['net'], ram_before['tds'])


def test_negative_net_in_a_run_is_off_until_the_company_turns_it_on(w):
    ram = w['demo']['ram']
    # A one-month advance bigger than the pay: cut to the pay left by default, taken in full with the setting.
    r = post(w['hr'], '/loans', {'employeeId': ram, 'principal': '80000.00', 'emi': '80000.00', 'startBsYear': P5[0],
                                  'startBsMonth': P5[1]})
    assert r.status == 201, r
    attendance_for(w['demo']['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    off = slip(w, run, ram)['payslip']
    assert Decimal(off['net']) == 0 and 'LoanCapped' in off['flags']
    set_policy(w['demo']['company_id'], allowNegativeNet=True)
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    on = slip(w, run, ram)['payslip']
    assert Decimal(on['net']) < 0 and 'NegativeNet' in on['flags'] and 'LoanCapped' not in on['flags']
    assert Decimal(on['net']) == Decimal(on['gross']) - Decimal(on['total_deductions'])
    assert on['tds'] == off['tds']


# ---------------------------------------------------------------- allowances requested for the last N days

def test_allowances_can_be_requested_only_for_the_last_n_days_once_the_company_sets_it(w, login_as):
    tid = setup_types(w)
    ram_t = login_as(['employee'], w['demo']['ram']).token
    today = npt_today()
    old = (today - timedelta(days=8)).isoformat()
    body = {'allowanceTypeId': tid, 'fromDate': old, 'toDate': old, 'units': 1, 'reason': 'site visit'}
    # No limit until the company sets one (as before the setting existed).
    assert _api('get', ram_t, '/me/allowance-requests').json()['pastDatedDays'] is None
    r = _api('post', ram_t, '/me/allowance-requests', body)
    assert r.status_code == 201, r.content
    att = _settings(w['hr'])['attendance.policy']
    assert _put(w['hr'], 'attendance.policy', {**att, 'allowancePastDatedDays': 7}).status_code == 200
    second = {**body, 'fromDate': (today - timedelta(days=9)).isoformat(), 'toDate': (today - timedelta(days=9)).isoformat()}
    r = _api('post', ram_t, '/me/allowance-requests', second)
    assert r.status_code == 400 and 'last 7 days' in r.json()['error']
    seven = (today - timedelta(days=7)).isoformat()
    assert _api('post', ram_t, '/me/allowance-requests', {**body, 'fromDate': seven, 'toDate': seven}).status_code == 201
    assert _api('get', ram_t, '/me/allowance-requests').json()['pastDatedDays'] == 7
    # Payroll staff can still enter older days for someone (Rigo's Assign request).
    r = _api('post', w['hr'], '/workforce/allowance-requests', {**second, 'employeeId': w['demo']['ram']})
    assert r.status_code == 201, r.content


def _api(method, tok, path, body=None):
    c = Client()
    if method == 'get':
        return c.get('/api/v1' + path, HTTP_AUTHORIZATION=f'Bearer {tok}')
    return c.post('/api/v1' + path, json.dumps(body or {}), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')
