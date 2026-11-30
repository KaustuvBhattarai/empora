"""PS-6: income tax per employee, as Rigo's Accounts & Tax has it: on the slabs, at a fixed flat rate of the month's
taxable pay, or not calculated; changed with a second HR approval; listed in the Fixed tax employees report."""
from __future__ import annotations

from decimal import Decimal

from engines.payroll import DEFAULT_COMPONENTS, compute_payslip, rules_for_fy

from empora.db.models import AuditLog, Employee
from tests.support.sql import one
from tests.web.factories import set_safeguards

from .helpers import attendance_for, get
from .test_payroll_exceptions import P5, computed, locked, period, slip, w  # noqa: F401  (w is the fixture)

PEOPLE = '/api/v1/people'


def _engine(mode, rate=None, ytd_tds='0', month_index=2, basic='60000'):
    employee = {'id': 'e1', 'code': 'E1', 'nameEn': 'A', 'gender': 'male', 'maritalStatus': 'single', 'isResident': True,
                'regime': 'ssf', 'remoteAreaClass': None, 'disability': False, 'otEligible': True, 'festivalMonth': None,
                'taxMode': mode, 'flatTaxRate': rate}
    return compute_payslip({
        'employee': employee, 'period': {'bsYear': 2083, 'bsMonth': 5, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': month_index},
        'components': DEFAULT_COMPONENTS, 'baseAmounts': {'BASIC': basic}, 'inputs': [],
        'attendance': {'paidDays': '31', 'lopDays': '0', 'otHours': '0'},
        'ytd': {'taxable': '72000', 'tdsPaid': ytd_tds, 'retirementEmployee': '6600', 'retirementEmployer': '12000', 'festivalPaid': False},
        'declaration': {'lifePremium': '0', 'healthPremium': '0', 'citMonthly': '0', 'medicalCost': '0', 'otherRetirementAnnual': '0'},
        'loans': [], 'rules': rules_for_fy(2083),
        'policy': {'prorationBasis': 'bs_calendar_days', 'hourlyDivisor': 208, 'rounding': 'half_up_rupee',
                   'includeEmployerContributionInIncome': True, 'fullTime': True},
    })


def test_flat_rate_is_the_rate_on_this_months_taxable_pay_whatever_the_year_to_date():
    for ytd in ('0', '5000', '250000'):
        r = _engine('flat', '0.15', ytd_tds=ytd)
        # Taxable = basic 60,000 + employer SSF 20% 12,000 = 72,000; 15% = 10,800.
        assert r['taxable'] == '72000.00'
        assert r['tds'] == '10800.00'
        assert r['tax']['status'] == 'flat' and r['tax']['bands'] == []
        assert any(e['code'] == 'TDS' and e['text'].startswith('fixed flat tax rate 15% of this month') for e in r['explain'])


def test_not_calculated_withholds_nothing_and_says_why():
    r = _engine('none')
    assert r['tds'] == '0.00'
    assert not [ln for ln in r['lines'] if ln['code'] == 'TDS']
    assert [e['text'] for e in r['explain'] if e['code'] == 'TDS'] == [
        'income tax not calculated for this employee (Do not calculate tax, on the employee record)']


def test_slab_mode_is_the_usual_projection():
    # 1,80,000 a month (basic + employer SSF) projects past the 1% band, which SSF contributors do not pay.
    plain = _engine(None, basic='150000')
    slab = _engine('slab', basic='150000')
    assert slab['tds'] == plain['tds'] and Decimal(slab['tds']) > 0
    assert slab['tax']['annualTax'] == plain['tax']['annualTax']


def test_changing_the_tax_mode_needs_a_second_hr_approval_and_is_audited(w):
    demo = w['demo']
    set_safeguards(demo['company_id'], maker_checker=True)
    from django.test import Client
    import json

    def call(tok, method, path, body=None):
        c = getattr(Client(), method)
        res = c(path, json.dumps(body) if body is not None else None, content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')
        return res.status_code, (res.json() if res.content else None)

    status, body = call(w['hr'], 'put', f"{PEOPLE}/{demo['ram']}/profile/tax", {'taxMode': 'flat'})
    assert status == 400  # a flat mode needs its rate
    status, body = call(w['hr'], 'put', f"{PEOPLE}/{demo['ram']}/profile/tax", {'taxMode': 'flat', 'flatTaxRate': '0.15'})
    assert status == 202 and body['pending'] is True, body
    assert Employee.objects.filter(pk=demo['ram'], tax_mode='slab').exists()
    req = one('SELECT id, summary FROM profile_change_request WHERE id = %s', [body['request']['id']])
    assert {'field': 'taxMode', 'label': 'Income tax', 'from': 'Tax slabs', 'to': 'Fixed flat tax rate'} in req['summary']['changes']
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [req['id']])['id']
    assert call(w['hr'], 'post', f"/api/v1/workflow/{inst}/approve")[0] == 403
    assert call(w['hr2'], 'post', f"/api/v1/workflow/{inst}/approve")[0] == 200
    e = Employee.objects.filter(pk=demo['ram']).values('tax_mode', 'flat_tax_rate').get()
    assert e == {'tax_mode': 'flat', 'flat_tax_rate': Decimal('0.1500')}
    assert AuditLog.objects.filter(action='create', table_name='profile_change_request', row_id=req['id']).exists()


def test_an_employee_cannot_request_their_own_tax_mode(demo, login_as):
    me = login_as(['employee'], demo['sita'])
    from django.test import Client
    import json
    res = Client().post(f'{PEOPLE}/me/change-requests', json.dumps({'section': 'tax', 'value': {'taxMode': 'none'}}),
                        content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {me.token}')
    assert res.status_code == 403


def test_a_run_uses_the_mode_and_the_report_lists_who_is_not_on_slabs(w):
    demo = w['demo']
    Employee.objects.filter(pk=demo['ram']).update(tax_mode='flat', flat_tax_rate=Decimal('0.10'))
    Employee.objects.filter(pk=demo['sita']).update(tax_mode='none')
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    run = locked(w, computed(w, {'periodId': period(w, P5)}))
    ram, sita = slip(w, run, demo['ram']), slip(w, run, demo['sita'])
    assert Decimal(ram['payslip']['tds']) == (Decimal(ram['payslip']['taxable']) * Decimal('0.10')).quantize(Decimal('1'))
    assert Decimal(sita['payslip']['tds']) == 0
    report = get(w['hr'], '/reports/fixed-tax')
    assert report.status == 200, report
    rows = {r_['empCode']: r_ for r_ in report.body['rows']}
    assert set(rows) == {'E001', 'E002'}
    assert rows['E002']['rate'] == '10%' and rows['E002']['taxMode'] == 'Fixed flat tax rate'
    assert rows['E001']['taxMode'] == 'Do not calculate tax' and rows['E001']['rate'] == ''
    # The annual tax summary (tax certificate) shows what was deducted.
    annual = get(w['hr'], '/reports/annual-tax', {'fiscalYearStart': 2083})
    assert annual.status == 200
    by = {r_['empCode']: r_ for r_ in annual.body['rows']}
    assert Decimal(by['E002']['sstPaid']) + Decimal(by['E002']['tdsPaid']) == Decimal(ram['payslip']['tds'])
