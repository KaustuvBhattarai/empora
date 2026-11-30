"""PS-2: proration for days employed apart from the unpaid-leave deduction (Rigo's "Do not deduct salary for Unpaid
Leaves"), on a 30-day month."""
from __future__ import annotations

import json
from pathlib import Path

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from engines.payroll.compute import ONE_OFF
from tests.engines.payroll.test_parity import recorded_rules  # the remote-area amounts the cases were recorded with

FIXTURES = Path(__file__).parent.parent.parent / 'parity' / 'fixtures'

COMM = {'code': 'COMM', 'type': 'earning', 'nameEn': 'Communication', 'nameNe': None, 'formula': None, 'condition': None,
        'taxable': True, 'statutory': False, 'rounding': 'paisa', 'sortOrder': 20}


def heads(comm_service, comm_leave):
    out = [{**c, 'prorateService': c['dependsOnPaymentDays']} for c in DEFAULT_COMPONENTS]
    return [*out, {**COMM, 'prorateService': comm_service, 'dependsOnPaymentDays': comm_leave}]


def slip(components, *, employed, paid, basis='bs_calendar_days'):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 8, 'daysInMonth': 30, 'fiscalYearStart': 2083, 'monthIndexInFy': 5},
        'components': components, 'baseAmounts': {'BASIC': '30000', 'COMM': '3000'}, 'inputs': [],
        'attendance': {'paidDays': str(paid), 'lopDays': str(employed - paid), 'otHours': '0', 'employedDays': str(employed)},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': True},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': basis, 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def amount(r, code):
    return next(ln['amount'] for ln in r['lines'] if ln['code'] == code)


def text(r, code):
    return next(e['text'] for e in r['explain'] if e['code'] == code)


def test_a_head_prorated_for_days_employed_only():
    comm = heads(comm_service=True, comm_leave=False)
    joiner = slip(comm, employed=15, paid=15)  # joined on day 16
    assert amount(joiner, 'COMM') == '1500.00'
    assert text(joiner, 'COMM') == '3000.00 for 15.00 of 30 days employed (unpaid leave not deducted) = 1500.00'
    full_month = slip(comm, employed=30, paid=28)  # two days of unpaid leave
    assert amount(full_month, 'COMM') == '3000.00'


def test_both_switches_pay_the_days_paid():
    r = slip(heads(True, False), employed=15, paid=13)  # joined on day 16, two days unpaid
    assert amount(r, 'BASIC') == '13000.00'  # 30,000 x 13/30
    assert text(r, 'BASIC') == '30000.00 × 13.00/30 paid days = 13000.00'
    assert amount(r, 'COMM') == '1500.00'


def test_a_head_that_deducts_unpaid_leave_only():
    r = slip(heads(comm_service=False, comm_leave=True), employed=15, paid=13)
    assert amount(r, 'COMM') == '2800.00'  # 3,000 x (30 - 2)/30, the joining not prorated
    assert 'not prorated for days employed' in text(r, 'COMM')


def test_the_26_day_basis_is_kept_for_days_employed():
    r = slip(heads(True, False), employed=15, paid=13, basis='26_day')
    # Days outside employment are calendar days (15/30); unpaid days inside employment are 1/26 each.
    assert amount(r, 'COMM') == '1500.00'
    assert amount(r, 'BASIC') == f"{30000 * (15 / 30 - 2 / 26):.2f}"


def test_the_migrated_switches_recalculate_every_recorded_payslip_to_the_same_result():
    cases = json.loads((FIXTURES / 'payroll_payslips.json').read_text(encoding='utf-8'))
    checked = 0
    for case in cases:
        want = case['result'].get('ok') if isinstance(case['result'], dict) else None
        if not want:
            continue
        inp = dict(case['input'])
        if inp['components'] == 'DEFAULT':
            inp['components'] = DEFAULT_COMPONENTS
        if isinstance(inp['rules'], dict) and '$rulesForFy' in inp['rules']:
            inp['rules'] = recorded_rules(inp['rules']['$rulesForFy'])
        inp['components'] = [{**c, 'prorateService': c['dependsOnPaymentDays'],
                              'taxTreatment': 'one_time' if c['code'] in ONE_OFF else 'regular', 'taxOnPayment': False}
                             for c in inp['components']]
        got = compute_payslip(inp)
        assert [(ln['code'], ln['amount']) for ln in got['lines']] == [(ln['code'], ln['amount']) for ln in want['lines']]
        assert [e['text'] for e in got['explain']] == [e['text'] for e in want['explain']], case.get('name')
        checked += 1
    assert checked > 400
