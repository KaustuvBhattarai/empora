"""Housing insurance (PP-19 with PR-9): the year's premium is deducted only once tax.deductions has a
housingInsuranceCap; no shipped rule has one (migration 0102 proposes it), so today it changes nothing."""
from engines.payroll import compute_payslip
from engines.payroll.defaults import rules_for_fy
from engines.payroll.fixtures import base_input

DECL = {'lifePremium': '30000', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'}


def insurance(**kw) -> str:
    return compute_payslip(base_input(fy=2083, **kw))['tax']['insuranceDeduction']


def housing(**kw) -> str | None:
    return compute_payslip(base_input(fy=2083, **kw))['tax'].get('housingInsuranceDeduction')


def test_housing_counts_only_with_a_housing_cap_rule():
    assert 'housingInsuranceCap' not in rules_for_fy(2083)['tax.deductions']
    assert insurance(declaration=DECL) == insurance(declaration={**DECL, 'housingPremium': '25000'}) == '30000.00'
    assert housing(declaration={**DECL, 'housingPremium': '25000'}) is None
    rules = rules_for_fy(2083)
    rules = {**rules, 'tax.deductions': {**rules['tax.deductions'], 'housingInsuranceCap': '5000'}}
    # Its own deduction beside life and health insurance, within its cap.
    assert insurance(declaration={**DECL, 'housingPremium': '25000'}, rules=rules) == '30000.00'
    assert housing(declaration={**DECL, 'housingPremium': '25000'}, rules=rules) == '5000.00'
    assert housing(declaration=DECL, rules=rules) == '0.00'
