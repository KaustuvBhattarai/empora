"""Each loan or advance head is its own payslip line (docs/rigo-parity/08-payroll-setup.md PS-10)."""
from engines.payroll import DEFAULT_COMPONENTS, D, compute_payslip
from engines.payroll.fixtures import base_input


def head(code, name, order):
    loan = next(c for c in DEFAULT_COMPONENTS if c['code'] == 'LOAN')
    return {**loan, 'code': code, 'nameEn': name, 'sortOrder': order}


COMPS = [*DEFAULT_COMPONENTS, head('SALA', 'Salary Advance Deduction', 281), head('OYVS', 'Own Your Vehicle Scheme', 282)]


def line(r, code):
    return next((x['amount'] for x in r['lines'] if x['code'] == code), None)


def test_two_heads_make_two_lines_and_a_loan_without_one_stays_on_loan():
    r = compute_payslip(base_input(components=COMPS, loans=[
        {'id': 'A', 'emi': '5000', 'remaining': '15000', 'code': 'SALA'},
        {'id': 'B', 'emi': '3000', 'remaining': '2000', 'code': 'OYVS'},
        {'id': 'C', 'emi': '1000', 'remaining': '9000'}]))
    assert (line(r, 'SALA'), line(r, 'OYVS'), line(r, 'LOAN')) == ('5000.00', '2000.00', '1000.00')
    assert sorted(r['loanInstallments'], key=lambda x: x['loanId']) == [
        {'loanId': 'A', 'amount': '5000.00'}, {'loanId': 'B', 'amount': '2000.00'}, {'loanId': 'C', 'amount': '1000.00'}]
    # They are deductions: net pay falls by the 8,000 recovered.
    plain = compute_payslip(base_input(components=COMPS))
    assert D(plain['net']) - D(r['net']) == D('8000')


def test_a_head_missing_from_the_components_is_not_a_loan_line():
    r = compute_payslip(base_input(loans=[{'id': 'A', 'emi': '5000', 'remaining': '15000', 'code': 'SALA'}]))
    assert line(r, 'SALA') is None and r['loanInstallments'] == []


def test_a_final_settlement_recovers_each_head_in_full():
    r = compute_payslip(base_input(components=COMPS, extras={'isFinalSettlement': True, 'recoverLoansInFull': True}, loans=[
        {'id': 'A', 'emi': '5000', 'remaining': '15000', 'code': 'SALA'}, {'id': 'B', 'emi': '3000', 'remaining': '7000', 'code': 'OYVS'}]))
    assert (line(r, 'SALA'), line(r, 'OYVS')) == ('15000.00', '7000.00')
