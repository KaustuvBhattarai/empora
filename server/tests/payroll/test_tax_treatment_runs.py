"""PS-1 through the API: a head's Treatment and Tax payment, and an add-on run that withholds only the tax its own pay
causes, distributed now and over the remaining months (Rigo's default, HKU's setting) or recovered in full."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .helpers import attendance_for, get, patch, post
from .test_payroll_exceptions import P5, P6, period, regular, slip, w  # noqa: F401  (w is the fixture)


def _components(w):
    return {c['code']: c for c in get(w['hr'], '/components').body['components']}


def test_a_head_carries_its_treatment_and_tax_payment(w):
    c = _components(w)
    assert (c['OT']['tax_treatment'], c['FESTIVAL']['tax_treatment'], c['BASIC']['tax_treatment']) == ('one_time', 'one_time', 'regular')
    assert c['OT']['tax_on_payment'] is False
    assert patch(w['hr'], '/components/OT', {'taxOnPayment': True}).status == 200
    c = _components(w)
    # Left out of the edit, the treatment keeps its value.
    assert (c['OT']['tax_on_payment'], c['OT']['tax_treatment']) == (True, 'one_time')
    created = post(w['hr'], '/components', {'code': 'GRADE', 'nameEn': 'Grade', 'type': 'earning', 'taxTreatment': 'one_time'})
    assert created.status == 201, created
    assert _components(w)['GRADE']['tax_treatment'] == 'one_time'
    # Only a taxable earning has a tax timing.
    assert post(w['hr'], '/components', {'code': 'MESS', 'nameEn': 'Mess', 'type': 'deduction', 'taxOnPayment': True}).status == 400
    assert post(w['hr'], '/components', {'code': 'MESS', 'nameEn': 'Mess', 'type': 'deduction'}).status == 201
    assert patch(w['hr'], '/components/MESS', {'taxTreatment': 'one_time'}).status == 400
    assert patch(w['hr'], '/components/OT', {'taxTreatment': 'weekly'}).status == 400


def _add_on(w, p, amount='600000.00', **params):
    demo = w['demo']
    r = post(w['hr'], '/runs', {'periodId': period(w, p), 'runType': 'off_cycle', 'employeeIds': [demo['sita']], **params})
    assert r.status == 201, r
    assert post(w['hr'], f"/runs/{r.body['id']}/inputs", {'inputs': [
        {'employeeId': demo['sita'], 'componentCode': 'FESTIVAL', 'amount': amount}]}).status == 201
    assert post(w['hr'], f"/runs/{r.body['id']}/compute").status == 200
    return slip(w, r.body['id'], demo['sita'])


def test_an_add_on_run_distributes_the_tax_it_causes_by_default(w):
    regular(w, P5)
    s = _add_on(w, P5)
    tax = s['tax']
    assert tax['regularShare'] is False and tax['onPaymentRecovery'] == 'distribute'
    caused = Decimal(tax['annualTax']) - Decimal(tax['annualTaxWithout'])
    assert caused > 0 and Decimal(tax['onPaymentTax']) == caused
    share = (caused / tax['remainingMonths']).quantize(Decimal('1'), ROUND_HALF_UP)
    assert Decimal(s['payslip']['tds']) == share
    assert Decimal(next(ln for ln in s['lines'] if ln['code'] == 'TDS')['amount']) == share


def test_an_add_on_run_can_recover_its_tax_in_full_and_projects_an_unpaid_salary(w):
    # Paid before Ashwin's salary: the projection still counts Ashwin's salary. (An allowance of 6,00,000 takes an SSF
    # contributor past the 1% band, which they do not pay.)
    sal = Decimal(slip(w, regular(w, P5), w['demo']['sita'])['payslip']['taxable'])
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    s = _add_on(w, P6, taxRecovery='full')
    tax = s['tax']
    assert tax['onPaymentRecovery'] == 'full'
    assert Decimal(s['payslip']['tds']) == Decimal(tax['onPaymentTax']).quantize(Decimal('1'), ROUND_HALF_UP) > 0
    # The year's projected pay: the year-to-date (Bhadra) + the allowance + Ashwin and the 9 months after it.
    assert Decimal(tax['projectedAnnualTaxable']) == sal + Decimal('600000') + Decimal(tax['recurringTaxable']) * 10


def test_the_policy_sets_the_default_recovery(w):
    from empora.core.settings_store import put_setting
    put_setting(w['demo']['company_id'], 'payroll.policy', {'addOnTaxRecovery': 'full'})
    regular(w, P5)
    assert _add_on(w, P5)['tax']['onPaymentRecovery'] == 'full'
