"""PR-2: social security tax (the 1% band) and income tax, each worked out and spread on its own, on their own payslip
lines; the one SST split every report, the deposit and the voucher use (engines.payroll.tax.sst_part)."""
from __future__ import annotations

from decimal import Decimal

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy
from engines.payroll.defaults import SST_COMPONENT
from engines.payroll.tax import sst_part

HEADS = [*DEFAULT_COMPONENTS, SST_COMPONENT]


def slip(month_index, basic, *, ytd_taxable='0', ytd_tds='0', ytd_sst='0', regime='none', gender='male'):
    return compute_payslip({
        'employee': {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': gender, 'maritalStatus': 'single', 'isResident': True,
                     'regime': regime, 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None},
        'period': {'bsYear': 2083 if month_index <= 9 else 2084, 'bsMonth': (month_index + 3 - 1) % 12 + 1, 'daysInMonth': 30,
                   'fiscalYearStart': 2083, 'monthIndexInFy': month_index},
        'components': HEADS, 'baseAmounts': {'BASIC': str(basic)}, 'inputs': [],
        'attendance': {'paidDays': '30', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': ytd_taxable, 'tdsPaid': ytd_tds, 'retirementEmployee': '0', 'retirementEmployer': '0',
                'festivalPaid': True, 'sstPaid': ytd_sst},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def line(r, code):
    return Decimal(next((ln['amount'] for ln in r['lines'] if ln['code'] == code), '0'))


def year(pay, **kw):
    taxable = tds = sst = Decimal(0)
    slips = []
    for m in range(1, 13):
        r = slip(m, pay(m), ytd_taxable=str(taxable), ytd_tds=str(tds), ytd_sst=str(sst), **kw)
        assert Decimal(r['tds']) == line(r, 'SST') + line(r, 'TDS')
        taxable += Decimal(r['taxable'])
        tds += Decimal(r['tds'])
        sst += Decimal(r['tax'].get('sstWithheld') or 0)
        slips.append(r)
    return slips, taxable, tds, sst


def test_over_a_year_with_a_raise_in_poush_sst_is_the_1pc_band_and_income_tax_the_rest():
    # 1,00,000 a month, 1,20,000 from Poush (month 6): 13,40,000 in all, tax 10,000 (1% band) + 34,000 (10% band).
    slips, taxable, tds, sst = year(lambda m: 100000 if m < 6 else 120000)
    assert taxable == Decimal('1340000')
    assert slips[-1]['tax']['annualSst'] == '10000.00' and slips[-1]['tax']['annualIncomeTax'] == '34000.00'
    assert sst == Decimal('10000') and tds - sst == Decimal('34000')
    first = slips[0]
    assert (line(first, 'SST'), line(first, 'TDS')) == (Decimal('833'), Decimal('1667'))  # 10,000 / 12 and 20,000 / 12
    sst_text = next(e['text'] for e in first['explain'] if e['code'] == 'SST')
    assert sst_text.startswith('social security tax 10000.00 for the year (1% band)')
    assert next(e['text'] for e in first['explain'] if e['code'] == 'TDS').startswith('income tax part: ')


def test_an_ssf_contributor_pays_no_sst():
    slips, _, tds, sst = year(lambda m: 100000, regime='ssf')
    assert sst == 0 and all(line(r, 'SST') == 0 for r in slips)
    assert all(not any(ln['code'] == 'SST' for ln in r['lines']) for r in slips)


def test_opening_sst_paid_reduces_the_sst_left_not_the_income_tax():
    # Month 4, after a previous employer withheld 3,000 SST and 6,000 income tax on 3,00,000.
    r = slip(4, 100000, ytd_taxable='300000', ytd_tds='9000', ytd_sst='3000')
    assert line(r, 'SST') == Decimal('778')    # (10,000 - 3,000) / 9
    assert line(r, 'TDS') == Decimal('1556')   # (20,000 - 6,000) / 9
    more_sst = slip(4, 100000, ytd_taxable='300000', ytd_tds='9000', ytd_sst='4000')
    assert line(more_sst, 'SST') == Decimal('667') and line(more_sst, 'TDS') == Decimal('1667')


def test_the_female_rebate_reduces_both_taxes_alike_and_the_sst_never_exceeds_the_tds():
    r = slip(1, 100000, gender='female')
    # Tax before the rebate 30,000 (10,000 of it SST), rebate 3,000: 27,000, of which SST 9,000 and income tax 18,000.
    assert (r['tax']['annualTax'], r['tax']['annualSst'], r['tax']['annualIncomeTax']) == ('27000.00', '9000.00', '18000.00')
    # A payslip from before the split, wholly in the 1% band: tax 6,000 less the 600 rebate, 450 a month. Dividing by the
    # tax after the rebate gave 500 of SST in a TDS of 450; the split gives all 450.
    old = {'bands': [{'upTo': '1000000', 'rate': '0.01', 'slice': '600000.00', 'tax': '6000.00', 'waived': False}],
           'grossTax': '6000.00', 'femaleRebate': '600.00', 'annualTax': '5400.00'}
    assert sst_part('450.00', old) == Decimal('450.00')
    # A man's payslip from before the split: the share it always had.
    man = {'bands': [{'upTo': '1000000', 'rate': '0.01', 'slice': '1000000.00', 'tax': '10000.00', 'waived': False},
                     {'upTo': '1500000', 'rate': '0.10', 'slice': '200000.00', 'tax': '20000.00', 'waived': False}],
           'grossTax': '30000.00', 'femaleRebate': '0.00', 'annualTax': '30000.00'}
    assert sst_part('2500.00', man) == Decimal('833.33')
    # A payslip with the split gives what it withheld.
    assert sst_part(r['tds'], r['tax']) == line(r, 'SST') == Decimal('750')
