"""Housing insurance (PP-19): its premium counts toward the insurance deduction only once tax.deductions has a
housingPremiumCap; no shipped rule has one, so today it changes nothing."""
from engines.payroll import compute_payslip
from engines.payroll.defaults import rules_for_fy
from engines.payroll.fixtures import base_input

DECL = {'lifePremium': '30000', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'}


def insurance(**kw) -> str:
    return compute_payslip(base_input(fy=2083, **kw))['tax']['insuranceDeduction']


def test_housing_counts_only_with_a_housing_cap_rule():
    assert 'housingPremiumCap' not in rules_for_fy(2083)['tax.deductions']
    assert insurance(declaration=DECL) == insurance(declaration={**DECL, 'housingPremium': '25000'}) == '30000.00'
    rules = rules_for_fy(2083)
    rules = {**rules, 'tax.deductions': {**rules['tax.deductions'], 'housingPremiumCap': '5000'}}
    assert insurance(declaration={**DECL, 'housingPremium': '25000'}, rules=rules) == '35000.00'
    assert insurance(declaration=DECL, rules=rules) == '30000.00'
