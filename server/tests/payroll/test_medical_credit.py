"""PR-21: Rigo's Medical Tax Credit register. The expenses add up to the year's figure; the usable credit never exceeds
the cap or the tax; what is left carries forward and becomes the next year's opening balance."""
from __future__ import annotations

from decimal import Decimal

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from .helpers import delete, execute, get, put, post
from .test_payroll_exceptions import P5, regular, slip, w  # noqa: F401  (w is the fixture)


def _engine(medical_cost, opening=None, basic='60000'):
    declaration = {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': medical_cost, 'otherRetirementAnnual': '0'}
    if opening is not None:
        declaration['medicalCreditOpening'] = opening
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 2},
        'components': DEFAULT_COMPONENTS, 'baseAmounts': {'BASIC': basic}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': '0', 'tdsPaid': '0', 'sstPaid': '0', 'retirementEmployee': '0', 'retirementEmployer': '0', 'festivalPaid': False},
        'declaration': declaration, 'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def test_the_credit_adds_the_balance_brought_in_within_the_cap_and_the_tax():
    cap = Decimal(rules_for_fy(2083)['tax.deductions']['medicalCreditCap'])
    rate = Decimal(rules_for_fy(2083)['tax.deductions']['medicalCreditRate'])
    plain = _engine('2000')['tax']
    assert Decimal(plain['medicalCredit']) == Decimal('2000') * rate
    more = _engine('2000', opening='500')['tax']
    assert Decimal(more['medicalCredit']) == min(Decimal('2000') * rate + 500, cap)
    capped = _engine('2000', opening='100000')['tax']
    assert Decimal(capped['medicalCredit']) == cap
    # A low salary: the credit is never more than the year's tax.
    low = _engine('2000', opening='100000', basic='10000')['tax']
    assert Decimal(low['medicalCredit']) == Decimal(low['grossTax']) < cap and Decimal(low['annualTax']) == 0


def test_the_register_feeds_the_run_and_carries_the_unused_credit_forward(w):
    demo = w['demo']
    ram = demo['ram']
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [ram])
    # Two bills in FY 2083/84 (Bhadra), one in FY 2082/83.
    a = post(w['hr'], '/medical-expenses', {'employeeId': ram, 'date': '2026-08-20', 'amount': '4000', 'note': 'Hospital'})
    assert a.status == 201, a
    assert a.body['fiscalYearStart'] == 2083
    assert post(w['hr'], '/medical-expenses', {'employeeId': ram, 'date': '2026-09-01', 'amount': '6000'}).status == 201
    assert post(w['hr'], '/medical-expenses', {'employeeId': ram, 'date': '2026-05-01', 'amount': '30000'}).status == 201
    assert post(w['hr'], '/medical-expenses', {'employeeId': ram, 'date': '2026-09-01', 'amount': '0'}).status == 400
    r = get(w['hr'], '/medical-expenses', {'fy': 2083, 'employeeId': ram})
    assert r.status == 200, r
    assert r.body['total'] == '10000.00' and len(r.body['expenses']) == 2
    c = r.body['credit']
    # FY 2082/83 had no payslip: its credit (15% of 30,000 = 4,500) is usable up to the cap; the rest carries in.
    prev = get(w['hr'], '/medical-expenses', {'fy': 2082, 'employeeId': ram}).body['credit']
    assert Decimal(prev['usable']) == min(Decimal(prev['creditThisYear']), Decimal(prev['cap']))
    assert Decimal(prev['carryForward']) == Decimal(prev['available']) - Decimal(prev['usable'])
    assert c['opening'] == prev['carryForward'] and c['openingSource'] == 'carried'
    assert c['expenses'] == '10000.00'
    # HR records the opening instead: it replaces the carry-forward.
    assert put(w['hr'], '/medical-credit-opening', {'employeeId': ram, 'fiscalYearStart': 2083, 'balance': '700'}).status == 200
    run = regular(w, P5)
    s = slip(w, run, ram)
    t = s['tax']
    rate, cap = Decimal(c['rate']), Decimal(c['cap'])
    assert Decimal(t['medicalCredit']) == min(Decimal('10000') * rate + 700, cap, Decimal(t['grossTax']) - Decimal(t['femaleRebate']))
    report = get(w['hr'], '/reports/medical-credit', {'fy': 2083})
    assert report.status == 200, report
    row = next(x for x in report.body['rows'] if x['employeeId'] == ram)
    assert row['opening'] == '700.00' and row['openingSource'] == 'recorded'
    assert Decimal(row['usable']) <= min(Decimal(row['cap']), Decimal(row['tax']))
    assert Decimal(row['carryForward']) == Decimal(row['available']) - Decimal(row['usable'])
    # The next year opens with this year's carry-forward.
    nxt = get(w['hr'], '/medical-expenses', {'fy': 2084, 'employeeId': ram}).body['credit']
    assert nxt['opening'] == row['carryForward']
    # Removing an expense changes the year's figure.
    assert delete(w['hr'], f"/medical-expenses/{a.body['id']}").status == 200
    assert get(w['hr'], '/medical-expenses', {'fy': 2083, 'employeeId': ram}).body['total'] == '6000.00'
