"""AT-19: the remote area deduction for all five Income Tax Rules classes (A to E, RigoHR's Ka to Nga), pro-rated by
the days of the fiscal year spent at a classed work site."""
from engines.payroll import compute_payslip
from engines.payroll.fixtures import base_input, rules_for_fy


def _tax(rules=None, **employee):
    return compute_payslip(base_input(base={'BASIC': '100000', 'ALLOWANCE': '60000'}, employee=employee,
                                      **({'rules': rules} if rules else {})))['tax']


def test_all_five_classes_have_their_income_tax_rules_amount():
    assert {c: _tax(remoteAreaClass=c)['remoteAreaDeduction'] for c in 'ABCDE'} == {
        'A': '50000.00', 'B': '40000.00', 'C': '30000.00', 'D': '20000.00', 'E': '10000.00'}
    assert _tax(remoteAreaClass=None)['remoteAreaDeduction'] == '0.00'


def test_days_at_classed_sites_pro_rate_the_amount():
    # Four months of a 366-day fiscal year at a Ka site: a third of Rs 50,000.
    assert _tax(remoteAreaDays={'days': {'A': 122}, 'fyDays': 366})['remoteAreaDeduction'] == '16666.67'
    # Half the year at Ka and half at Ga; the days replace the class on the record.
    assert _tax(remoteAreaClass='E', remoteAreaDays={'days': {'A': 183, 'C': 183}, 'fyDays': 366})['remoteAreaDeduction'] == '40000.00'
    assert _tax(remoteAreaClass='B', remoteAreaDays=None)['remoteAreaDeduction'] == '40000.00'


def test_a_class_the_rule_version_has_no_amount_for_deducts_nothing():
    rules = rules_for_fy(2083)
    old = {**rules, 'tax.deductions': {**rules['tax.deductions'], 'remoteArea': {'A': '50000', 'B': '40000', 'C': '30000', 'D': '10000'}}}
    assert _tax(rules=old, remoteAreaClass='E')['remoteAreaDeduction'] == '0.00'
    assert _tax(rules=old, remoteAreaClass='D')['remoteAreaDeduction'] == '10000.00'
