"""PP-15: add-on pay as Rigo has it: a named off-cycle run ("Dashain Bonus") with a related month, a note, "Show this
add-on in payslip", the festival allowance calculated from a festival rule (PS-4), and the additional tax recovery:
distribute now and over the remaining months (Rigo's recommended one, HKU's setting), in full now, or in later months."""
from __future__ import annotations

from decimal import Decimal

from .helpers import attendance_for, get, patch, post
from .test_festival_rules import _dates, _rule
from .test_payroll_exceptions import P5, P6, computed, locked, period, regular, slip, w  # noqa: F401  (w is the fixture)


def _line(s, code):
    return next((ln for ln in s['lines'] if ln['code'] == code), None)


def _add_on(w, p, name='Dashain Bonus', inputs=None, **body):
    r = post(w['hr'], '/runs', {'periodId': period(w, p), 'runType': 'off_cycle', 'name': name, **body})
    assert r.status == 201, r
    if inputs:
        assert post(w['hr'], f"/runs/{r.body['id']}/inputs", {'inputs': [
            {'employeeId': e, 'componentCode': 'FESTIVAL', 'amount': a} for e, a in inputs]}).status == 201
    return r.body['id']


def test_an_add_on_has_a_name_timing_and_payslip_setting_and_lists_by_its_name(w):
    regular(w, P5)
    sita = w['demo']['sita']
    rid = _add_on(w, P6, notes='Ashwin Dashain', inputs=[(sita, '10000.00')], employeeIds=[sita])
    d = get(w['hr'], f'/runs/{rid}').body
    assert d['run']['name'] == 'Dashain Bonus' and d['run']['show_on_payslip'] is True
    a = d['addOn']
    assert (a['label'], a['timing'], a['timingLabel'], a['payslip'], a['taxRecovery'], a['relatedMonth']) == \
        ('Dashain Bonus', 'before_payroll_save', 'Before payroll save', 'Shown', 'distribute', 'Ashwin 2083')
    listed = next(r for r in get(w['hr'], '/runs').body['runs'] if r['id'] == rid)
    assert (listed['name'], listed['label']) == ('Dashain Bonus', 'Dashain Bonus')
    # A run without a name is named by its type and month.
    other = next(r for r in get(w['hr'], '/runs').body['runs'] if r['id'] != rid)
    assert other['label'] == 'Regular (Bhadra 2083)'
    # Its payslips carry the name.
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    assert slip(w, rid, sita)['payslip']['run_name'] == 'Dashain Bonus'
    # Made after the month's salary was calculated: "After payroll save".
    attendance_for(sita, P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    computed(w, {'periodId': period(w, P6)})
    later = _add_on(w, P6, name='Tihar Bonus')
    assert get(w['hr'], f'/runs/{later}').body['addOn']['timing'] == 'after_payroll_save'
    # Names are checked; only add-on runs take a tax choice.
    assert post(w['hr'], '/runs', {'periodId': period(w, P6), 'runType': 'off_cycle', 'name': 'x' * 121}).status == 400
    assert patch(w['hr'], f'/runs/{later}/add-on', {'name': 'Tihar Allowance', 'showOnPayslip': False}).status == 200
    assert get(w['hr'], f'/runs/{later}').body['addOn']['payslip'] == 'Not shown'


def test_a_dashain_add_on_pays_the_rule_estimate_and_the_regular_run_does_not_pay_it_again(w):
    _dates(w)
    rid = _rule(w)
    regular(w, P5)
    run = _add_on(w, P6, festivalRuleId=rid)
    d = get(w['hr'], f'/runs/{run}').body
    assert d['addOn']['festivalRule']['name'] == 'Dashain allowance'
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    for emp, amount in ((w['demo']['sita'], '40000.00'), (w['demo']['ram'], '9863.01')):
        s = slip(w, run, emp)
        assert _line(s, 'FESTIVAL')['amount'] == amount and _line(s, 'BASIC') is None
    locked(w, run)
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    p6 = computed(w, {'periodId': period(w, P6)})
    for emp in (w['demo']['sita'], w['demo']['ram']):
        assert _line(slip(w, p6, emp), 'FESTIVAL') is None
    # Only an off-cycle run takes a festival rule.
    bad = post(w['hr'], '/runs', {'periodId': period(w, P6), 'runType': 'supplementary', 'festivalRuleId': rid,
                                  'referencesRunId': p6})
    assert bad.status == 400


def test_in_full_now_withholds_the_tax_the_payment_causes(w):
    regular(w, P5)
    sita = w['demo']['sita']
    run = _add_on(w, P5, inputs=[(sita, '600000.00')], employeeIds=[sita], taxRecovery='full')
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    s = slip(w, run, sita)
    caused = Decimal(s['tax']['annualTax']) - Decimal(s['tax']['annualTaxWithout'])
    assert caused > 0 and Decimal(s['payslip']['tds']) == caused.quantize(Decimal('1'))


def test_recover_in_later_months_withholds_nothing_now_and_the_next_regular_run_withholds_more(w):
    regular(w, P5)
    sita = w['demo']['sita']
    attendance_for(sita, P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    p6 = computed(w, {'periodId': period(w, P6)})
    before = Decimal(slip(w, p6, sita)['payslip']['tds'])
    run = _add_on(w, P5, inputs=[(sita, '600000.00')], employeeIds=[sita], taxRecovery='defer')
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    s = slip(w, run, sita)
    assert Decimal(s['payslip']['tds']) == 0 and _line(s, 'TDS') is None
    assert Decimal(s['payslip']['taxable']) == Decimal('600000.00')
    assert any(x['code'] == 'TDS' and 'recovered in later months' in x['text'] for x in s['payslip']['explain'])
    locked(w, run)
    # Ashwin's salary, calculated again after the add-on is locked, recovers its tax over the remaining months.
    assert post(w['hr'], f'/runs/{p6}/compute').status == 200
    after = Decimal(slip(w, p6, sita)['payslip']['tds'])
    assert after > before


def test_an_add_on_not_shown_on_payslips_is_never_published_but_counts_in_the_tax_certificate(w, login_as):
    sita = w['demo']['sita']
    p5 = regular(w, P5)
    assert post(w['hr'], f'/runs/{p5}/publish').status == 200
    run = _add_on(w, P5, inputs=[(sita, '50000.00')], employeeIds=[sita], showOnPayslip=False)
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    locked(w, run)
    refused = post(w['hr'], f'/runs/{run}/publish')
    assert refused.status == 409 and 'not shown on payslips' in refused.body['error']
    me = login_as(['employee'], employee_id=sita)
    mine = get(me.token, '/payslips').body['payslips']
    assert [p['run_id'] for p in mine] == [p5]
    own = get(me.token, '/certificates/me', {'kind': 'tax', 'fiscalYearStart': 2083})
    by_hr = get(w['hr'], f'/certificates/{sita}', {'kind': 'tax', 'fiscalYearStart': 2083})
    assert own.status == 200 and own.text == by_hr.text and 'Bhadra 2083' in own.text


def test_publish_on_lock_skips_an_add_on_not_shown(w):
    from empora.core.settings_store import put_setting
    put_setting(w['demo']['company_id'], 'payroll.policy', {'publishOnLock': True})
    regular(w, P5)
    sita = w['demo']['sita']
    run = _add_on(w, P5, inputs=[(sita, '50000.00')], employeeIds=[sita], showOnPayslip=False)
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    res = post(w['hr'], f'/runs/{run}/review')
    assert res.status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    lock = post(w['hr'], f'/runs/{run}/lock')
    assert lock.status == 200 and lock.body['published'] == 0
