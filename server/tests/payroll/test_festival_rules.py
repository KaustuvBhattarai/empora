"""PS-4: festival allowance rules as Rigo's Festival income form has them (days of service to the eligibility date, HKU's
setting), their estimate (Rigo's Festival Bonus Estimation), and a run of its own that pays exactly the estimate."""
from __future__ import annotations

from decimal import Decimal

from .helpers import attendance_for, execute, get, patch, post
from .test_payroll_exceptions import P5, P6, computed, locked, period, regular, slip, w  # noqa: F401  (w is the fixture)

# Ashwin 2083 starts on 2026-09-17: the eligibility date of a Dashain rule paid in Ashwin from its first day.
ELIGIBLE_ON = '2026-09-17'
RAM_JOINS = '2026-05-21'   # 120 days of service on the eligibility date, counting both ends


def _dates(w, sita=('2024-01-01', None), ram=(RAM_JOINS, None)):
    for emp, (joined, leaves) in ((w['demo']['sita'], sita), (w['demo']['ram'], ram)):
        execute('UPDATE employee SET join_date = %s, exit_date = %s WHERE id = %s', [joined, leaves, emp])


def _rule(w, **kw) -> str:
    r = post(w['hr'], '/festival-rules', {'code': 'DASHAIN', 'name': 'Dashain allowance', 'bsMonth': 6, **kw})
    assert r.status == 201, r
    return r.body['id']


def _estimate(w, rule_id) -> dict:
    r = get(w['hr'], f'/festival-rules/{rule_id}/estimate', {'fiscalYearStart': 2083})
    assert r.status == 200, r
    assert r.body['eligibilityDate'] == ELIGIBLE_ON
    return {x['empCode']: x for x in r.body['rows']}


def _line(s, code):
    return next((ln for ln in s['lines'] if ln['code'] == code), None)


def test_a_full_year_of_service_gets_the_full_basic_and_120_days_get_120_of_365(w):
    _dates(w)
    rid = _rule(w)
    rule = get(w['hr'], '/festival-rules').body['rules'][0]
    assert (rule['counting'], rule['fullAfterDays'], rule['divisorDays'], rule['baseCodes'], rule['payMode']) == \
        ('service_days', 365, 365, ['BASIC'], 'separate')
    e = _estimate(w, rid)
    assert (e['E001']['amount'], e['E001']['remark']) == ('40000.00', 'Full')
    assert (e['E002']['fullDays'], e['E002']['eligibleDays'], e['E002']['amount'], e['E002']['remark']) == \
        (120, '120.00', '9863.01', 'Pro rata')   # 30,000 x 120 / 365
    # Joined after the eligibility date: nothing.
    _dates(w, ram=('2026-10-01', None))
    assert (_estimate(w, rid)['E002']['amount'], _estimate(w, rid)['E002']['reason']) == ('0.00', 'joined after the eligibility date')
    # Leaving before the eligibility date: excluded while the rule excludes them.
    _dates(w, ram=('2024-01-01', '2026-09-10'))
    assert _estimate(w, rid)['E002']['remark'] == 'Excluded'
    assert patch(w['hr'], f'/festival-rules/{rid}', {'excludeLeavingBefore': False}).status == 200
    assert _estimate(w, rid)['E002']['amount'] == '30000.00'
    # Download as CSV.
    csv = get(w['hr'], f'/festival-rules/{rid}/estimate', {'fiscalYearStart': 2083, 'format': 'csv'})
    assert csv.status == 200 and 'Eligible days' in csv.text and '30000.00' in csv.text


def test_a_rule_is_checked(w):
    assert post(w['hr'], '/festival-rules', {'code': 'dashain', 'name': 'x', 'bsMonth': 6}).status == 400
    assert post(w['hr'], '/festival-rules', {'code': 'DASHAIN', 'name': 'x', 'bsMonth': 13}).status == 400
    _rule(w)
    assert post(w['hr'], '/festival-rules', {'code': 'DASHAIN', 'name': 'again', 'bsMonth': 6}).status == 409


def test_a_run_from_the_rule_pays_the_estimate_and_the_regular_run_does_not_pay_it_again(w):
    _dates(w)
    rid = _rule(w)
    # Before Dashain, the regular run projects the rule's amount in the year's tax (from the start of the year).
    p5 = regular(w, P5)
    ram = slip(w, p5, w['demo']['ram'])
    tax = ram['tax']
    assert _line(ram, 'FESTIVAL') is None
    assert (Decimal(tax['projectedAnnualTaxable']) - Decimal(ram['payslip']['taxable']) - Decimal(tax['recurringTaxable']) * 10
            == Decimal('9863.01'))
    made = post(w['hr'], f'/festival-rules/{rid}/run', {'periodId': period(w, P6), 'fiscalYearStart': 2083})
    assert made.status == 201, made
    assert (made.body['employees'], made.body['total']) == (2, '49863.01')
    assert post(w['hr'], f"/runs/{made.body['id']}/compute").status == 200
    for emp, amount in ((w['demo']['sita'], '40000.00'), (w['demo']['ram'], '9863.01')):
        s = slip(w, made.body['id'], emp)
        assert _line(s, 'FESTIVAL')['amount'] == amount and _line(s, 'BASIC') is None
        # An add-on run: it withholds only the tax its own pay causes (PS-1).
        assert s['tax']['regularShare'] is False
    locked(w, made.body['id'])
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    p6 = computed(w, {'periodId': period(w, P6)})
    for emp in (w['demo']['sita'], w['demo']['ram']):
        assert _line(slip(w, p6, emp), 'FESTIVAL') is None


def test_a_rule_paid_with_the_salary_pays_its_amount_in_its_month(w):
    _dates(w)
    _rule(w, payMode='with_salary')
    regular(w, P5)
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    p6 = computed(w, {'periodId': period(w, P6)})
    ram = slip(w, p6, w['demo']['ram'])
    assert _line(ram, 'FESTIVAL')['amount'] == '9863.01'
    assert any(x['code'] == 'FESTIVAL' and x['text'].startswith('Dashain allowance: BASIC 30000.00 x 1 x 120.00 days (pro rata)')
               for x in ram['payslip']['explain'])
    assert _line(slip(w, p6, w['demo']['sita']), 'FESTIVAL')['amount'] == '40000.00'
