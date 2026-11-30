"""PS-1: a head's tax treatment (Regular or One time) and tax payment (spread over the year, or recovered in the month
it is paid), and an add-on run that withholds only the tax its own pay causes (B19), as Rigo projects them.

Worked examples on the FY 2083/84 slabs (1% to 10,00,000, then 10%, 20%, 27%, 29%), an employee without SSF or PF
(so the 1% band is due) on a basic of 1,00,000 a month: a year of salary alone is 12,00,000, tax 10,000 + 20,000 =
30,000, 2,500 a month.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from engines.payroll.compute import ONE_OFF
from tests.engines.payroll.test_parity import recorded_rules  # the remote-area amounts the cases were recorded with

FIXTURES = Path(__file__).parent.parent.parent / 'parity' / 'fixtures'


def comps(**flags):
    """The default heads as the migration leaves them (one-off heads One time), with per-head overrides."""
    out = []
    for c in DEFAULT_COMPONENTS:
        c = {**c, 'taxTreatment': 'one_time' if c['code'] in ONE_OFF else 'regular', 'taxOnPayment': False}
        out.append({**c, **flags.get(c['code'], {})})
    return out


def slip(*, month_index, base=None, inputs=(), components=None, ytd_taxable='0', ytd_tds='0', extras=None, festival_paid=True):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                     'regime': 'none', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None,
                     'taxMode': 'slab', 'flatTaxRate': None},
        'period': {'bsYear': 2083, 'bsMonth': 3 + month_index if month_index <= 9 else month_index - 9, 'daysInMonth': 31,
                   'fiscalYearStart': 2083, 'monthIndexInFy': month_index},
        'components': components if components is not None else comps(),
        'baseAmounts': {'BASIC': '100000'} if base is None else base,
        'inputs': [{'code': c, 'amount': a} for c, a in inputs],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': ytd_taxable, 'tdsPaid': ytd_tds, 'retirementEmployee': '0', 'retirementEmployer': '0',
                'festivalPaid': festival_paid},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
        'extras': extras or {},
    })


def test_the_migrated_treatment_recalculates_every_recorded_payslip_to_the_same_tax():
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
        inp['components'] = [{**c, 'taxTreatment': 'one_time' if c['code'] in ONE_OFF else 'regular', 'taxOnPayment': False}
                             for c in inp['components']]
        inp['employee'] = {**inp['employee'], 'taxMode': 'slab', 'flatTaxRate': None}
        got = compute_payslip(inp)
        assert (got['tds'], got['taxable'], got['net']) == (want['tds'], want['taxable'], want['net']), case.get('name')
        assert [(ln['code'], ln['amount']) for ln in got['lines']] == [(ln['code'], ln['amount']) for ln in want['lines']]
        checked += 1
    assert checked > 400


def test_a_one_time_head_is_counted_in_its_month_only():
    grade = {'code': 'GRADE', 'type': 'earning', 'nameEn': 'Grade', 'nameNe': None, 'formula': None, 'condition': None,
             'dependsOnPaymentDays': True, 'taxable': True, 'statutory': False, 'rounding': 'paisa', 'sortOrder': 15}
    base = {'BASIC': '100000', 'GRADE': '5000'}
    once = slip(month_index=1, base=base, components=[*comps(), {**grade, 'taxTreatment': 'one_time', 'taxOnPayment': False}])
    # 1,05,000 this month + 1,00,000 x 11 = 12,05,000: 10,000 + 10% of 2,05,000 = 30,500; / 12 = 2,541.67.
    assert once['tax']['projectedAnnualTaxable'] == '1205000.00'
    assert once['tax']['annualTax'] == '30500.00' and once['tds'] == '2542.00'
    assert any(e['code'] == 'GRADE' and 'one-time' in e['text'] for e in once['explain'])
    regular = slip(month_index=1, base=base, components=[*comps(), {**grade, 'taxTreatment': 'regular', 'taxOnPayment': False}])
    # Regular: 1,05,000 x 12 = 12,60,000, tax 36,000, 3,000 a month.
    assert regular['tax']['projectedAnnualTaxable'] == '1260000.00' and regular['tds'] == '3000.00'


def test_overtime_recovered_in_the_month_paid():
    on_payment = comps(OT={'taxOnPayment': True})
    m1 = slip(month_index=1, inputs=[('OT', '20000')], components=on_payment)
    # With the OT: 12,20,000, tax 32,000. Without: 12,00,000, tax 30,000. 2,500 (the year's share) + 2,000 (all the OT's tax).
    assert (m1['tax']['annualTax'], m1['tax']['annualTaxWithout'], m1['tax']['onPaymentTax']) == ('32000.00', '30000.00', '2000.00')
    assert m1['tds'] == '4500.00'
    assert any(e['code'] == 'TDS' and 'recovered in the month it is paid' in e['text'] for e in m1['explain'])
    # The next month withholds what a year without the OT would: (32,000 - 4,500) / 11 = 2,500.
    m2 = slip(month_index=2, components=on_payment, ytd_taxable='120000', ytd_tds='4500')
    assert m2['tds'] == '2500.00'
    # Spread over the year instead (the head's default): 32,000 / 12.
    assert slip(month_index=1, inputs=[('OT', '20000')])['tds'] == '2667.00'


def _festival_add_on(recovery, *, ytd_taxable='300000', ytd_tds='7500', project_current=False):
    extras = {'recurringOverride': {'taxable': '100000', 'retirement': '0'}, 'addOnTaxRecovery': recovery}
    if project_current:
        extras['projectCurrentMonth'] = True
    return slip(month_index=3, base={}, inputs=[('FESTIVAL', '100000')], ytd_taxable=ytd_taxable, ytd_tds=ytd_tds,
                extras=extras, festival_paid=False)


def test_an_add_on_run_withholds_only_the_tax_it_causes_in_full():
    # Dashain allowance of 1,00,000 paid in its own run in Ashwin (month 3), after three salaries (3 x 2,500 withheld).
    full = _festival_add_on('full')
    # With it: 3,00,000 + 1,00,000 + 1,00,000 x 9 = 13,00,000, tax 40,000; without it 30,000. The run withholds the
    # 10,000 it causes, and no share of the salary's tax (B19).
    assert full['tax']['projectedAnnualTaxable'] == '1300000.00'
    assert (full['tax']['annualTax'], full['tax']['annualTaxWithout']) == ('40000.00', '30000.00')
    assert full['tds'] == '10000.00' and full['tax']['regularShare'] is False
    # The next salary is what it would be without the allowance and its tax: (40,000 - 17,500) / 9 = 2,500.
    after = slip(month_index=4, ytd_taxable='400000', ytd_tds='17500')
    assert after['tds'] == '2500.00'


def test_an_add_on_run_distributes_its_tax_now_and_over_the_remaining_months():
    # Rigo's "Distribute now and remaining months" (HKU): 10,000 over the 10 months left, Ashwin included.
    dist = _festival_add_on('distribute')
    assert dist['tds'] == '1000.00' and dist['tax']['onPaymentRecovery'] == 'distribute'
    assert any(e['code'] == 'TDS' and 'distributed now and over the remaining months' in e['text'] for e in dist['explain'])
    # Each later salary carries its share: (40,000 - 8,500) / 9 = 3,500 = 2,500 + 1,000.
    after = slip(month_index=4, ytd_taxable='400000', ytd_tds='8500')
    assert after['tds'] == '3500.00'
    # By the year's end the same 40,000 is withheld whichever way: 7,500 + 1,000 + 9 x 3,500.
    assert Decimal('7500') + Decimal(dist['tds']) + 9 * Decimal(after['tds']) == Decimal(dist['tax']['annualTax'])


def test_an_add_on_paid_before_the_months_salary_projects_that_salary_too():
    # Only two salaries locked: Ashwin's salary is still to come, so it is projected with the remaining months.
    early = _festival_add_on('full', ytd_taxable='200000', ytd_tds='5000', project_current=True)
    assert early['tax']['projectedAnnualTaxable'] == '1300000.00'
    assert early['tds'] == '10000.00'


def test_the_years_tax_does_not_depend_on_the_timing():
    full, dist = _festival_add_on('full'), _festival_add_on('distribute')
    spread = slip(month_index=3, base={}, inputs=[('FESTIVAL', '100000')], ytd_taxable='300000', ytd_tds='7500',
                  extras={'recurringOverride': {'taxable': '100000', 'retirement': '0'}}, festival_paid=False)
    assert full['tax']['annualTax'] == dist['tax']['annualTax'] == spread['tax']['annualTax'] == '40000.00'
    # Before PS-1 the add-on run withheld a share of the whole year's remaining tax: (40,000 - 7,500) / 10.
    assert spread['tds'] == '3250.00'
