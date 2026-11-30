"""Late penalty days HR sent to payroll (AT-3): as in Rigo's pay calculation, each income head paid from the salary
loses penalty days / basis days of its monthly amount; without the input nothing changes."""
from engines.payroll import compute_payslip
from engines.payroll.fixtures import base_input


def lines(r):
    return {ln['code']: ln['amount'] for ln in r['lines']}


def test_penalty_days_reduce_every_salary_head_pro_rata():
    base = {'BASIC': '31000', 'ALLOWANCE': '15500'}
    plain = compute_payslip(base_input(base=base))
    r = compute_payslip(base_input(base=base, attendance={'penaltyDays': '0.5'}))
    assert (lines(plain)['BASIC'], lines(plain)['ALLOWANCE']) == ('31000.00', '15500.00')
    assert (lines(r)['BASIC'], lines(r)['ALLOWANCE']) == ('30500.00', '15250.00')        # 0.5 / 31 of each
    assert r['penaltyDays'] == '0.50' and 'penaltyDays' not in plain
    basic = next(ln for ln in r['lines'] if ln['code'] == 'BASIC')
    assert basic['basis']['penalty'] == {'days': '0.50', 'basisDays': 31, 'amount': '500.00'}
    text = next(e['text'] for e in r['explain'] if e['code'] == 'BASIC')
    assert text.endswith('; less 0.50 penalty day(s) = 30500.00')
    # The employer's SSF follows the reduced basic salary.
    assert float(r['gross']) == float(plain['gross']) - 750


def test_penalty_days_follow_the_proration_basis_and_unpaid_days():
    base = {'BASIC': '30000', 'ALLOWANCE': '0'}
    r = compute_payslip(base_input(base=base, attendance={'penaltyDays': '1'}, policy={'prorationBasis': 'fixed_30'}))
    assert lines(r)['BASIC'] == '29000.00'
    r = compute_payslip(base_input(base=base, attendance={'penaltyDays': '1'}, policy={'prorationBasis': '26_day'}))
    assert lines(r)['BASIC'] == '28846.15'
    # With 2 unpaid days as well: 30000 × 29/31 less 1/31 of 30000.
    r = compute_payslip(base_input(base=base, attendance={'paidDays': '29', 'lopDays': '2', 'penaltyDays': '1'}))
    assert lines(r)['BASIC'] == '27096.77'


def test_never_below_zero():
    r = compute_payslip(base_input(base={'BASIC': '31000', 'ALLOWANCE': '0'},
                                   attendance={'paidDays': '1', 'lopDays': '30', 'penaltyDays': '5'}))
    assert lines(r).get('BASIC') in (None, '0.00') and not any(ln['amount'].startswith('-') for ln in r['lines'])
