"""PS-4: festival allowance rules as Rigo's Festival income form has them (days of service to the eligibility date, HKU's
setting), their estimate (Rigo's Festival Bonus Estimation), and a run of its own that pays exactly the estimate."""
from __future__ import annotations

import json
from decimal import Decimal

from engines.bs_calendar import bs_month_bounds

from .helpers import attendance_for, execute, get, one, patch, post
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


def _unpaid_leave(emp, on):
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, locked_at, flags)
               VALUES (%s, %s, 1, 'OnLeave', 0, 'h', now(), '[{"kind": "UnpaidLeave"}]'::jsonb)""", [emp, on])


def _stopped(w, emp, from_, resume):
    s = post(w['hr'], '/pay-stops', {'employeeId': emp, 'category': 'suspension', 'reason': 'Under investigation', 'from': from_})
    assert s.status == 201, s
    assert post(w['hr'], f"/pay-stops/{s.body['id']}/resume", {'from': resume}).status == 200


def test_unpaid_leave_absent_and_stop_payment_days_are_deducted_each_when_the_rule_says_so(w):
    _dates(w)
    sita, ram = w['demo']['sita'], w['demo']['ram']
    # Sita: 1 unpaid leave day, 2 absent days and a stop of 10 days (1 to 10 August) with an absence inside it.
    _unpaid_leave(sita, '2026-06-01')
    attendance_for(sita, '2026-08-01', '2026-09-16', absent=('2026-08-05', '2026-09-01', '2026-09-02'))
    _stopped(w, sita, '2026-08-01', '2026-08-11')
    # Ram (120 days): one absent day.
    attendance_for(ram, '2026-09-01', '2026-09-16', absent=('2026-09-10',))
    rid = _rule(w)
    # Rigo's Dashain allowance at HKU deducts none of them: every day counts.
    e = _estimate(w, rid)
    assert (e['E001']['amount'], e['E001']['unpaidDays'], e['E001']['absentDays'], e['E001']['stopPayDays']) == \
        ('40000.00', '0.00', '0.00', '0.00')
    assert e['E002']['amount'] == '9863.01'
    # Each kind on its own.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'deductUnpaid': True}).status == 200
    e = _estimate(w, rid)
    assert (e['E001']['unpaidDays'], e['E001']['absentDays'], e['E001']['eligibleDays'], e['E001']['amount']) == \
        ('1.00', '0.00', '364.00', '39890.41')   # 40,000 x 364 / 365
    assert patch(w['hr'], f'/festival-rules/{rid}', {'deductUnpaid': False, 'deductAbsent': True}).status == 200
    e = _estimate(w, rid)
    assert (e['E001']['absentDays'], e['E001']['eligibleDays'], e['E001']['amount']) == ('3.00', '362.00', '39671.23')
    assert (e['E002']['absentDays'], e['E002']['eligibleDays'], e['E002']['amount'], e['E002']['remark']) == \
        ('1.00', '119.00', '9780.82', 'Pro rata')   # 30,000 x 119 / 365, rounded to the paisa
    assert patch(w['hr'], f'/festival-rules/{rid}', {'deductAbsent': False, 'deductStopPay': True}).status == 200
    e = _estimate(w, rid)
    assert (e['E001']['stopPayDays'], e['E001']['absentDays'], e['E001']['eligibleDays'], e['E001']['amount']) == \
        ('10.00', '0.00', '355.00', '38904.11')
    # All three: the absence inside the stop is not counted twice (365 - 1 - 2 - 10).
    assert patch(w['hr'], f'/festival-rules/{rid}', {'deductUnpaid': True, 'deductAbsent': True}).status == 200
    e = _estimate(w, rid)
    assert (e['E001']['unpaidDays'], e['E001']['absentDays'], e['E001']['stopPayDays'], e['E001']['eligibleDays'],
            e['E001']['amount']) == ('1.00', '2.00', '10.00', '352.00', '38575.34')
    rule = get(w['hr'], '/festival-rules').body['rules'][0]
    assert (rule['deductUnpaid'], rule['deductAbsent'], rule['deductStopPay']) == (True, True, True)
    csv = get(w['hr'], f'/festival-rules/{rid}/estimate', {'fiscalYearStart': 2083, 'format': 'csv'})
    assert 'Absent days' in csv.text and 'Stop pay days' in csv.text


def test_a_rule_saved_before_the_absent_choice_keeps_deducting_absences_with_unpaid_days(w):
    _dates(w)
    attendance_for(w['demo']['ram'], '2026-09-01', '2026-09-16', absent=('2026-09-10',))
    rid = _rule(w, deductUnpaid=True)
    # As a rule stored before migration 0260: no absent choice.
    execute('UPDATE festival_rule SET deduct_absent = NULL WHERE id = %s', [rid])
    assert get(w['hr'], '/festival-rules').body['rules'][0]['deductAbsent'] is True
    e = _estimate(w, rid)['E002']
    assert (e['unpaidDays'], e['absentDays'], e['eligibleDays'], e['amount']) == ('0.00', '1.00', '119.00', '9780.82')
    # Saving anything else stores the choice it had, so the amount does not move.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'name': 'Dashain'}).status == 200
    assert one('SELECT deduct_absent FROM festival_rule WHERE id = %s', [rid])['deduct_absent'] is True
    assert _estimate(w, rid)['E002']['amount'] == '9780.82'


def test_hku_dashain_as_rigo_runs_it(w):
    """Rigo's notes for HKU (live2/payroll-runs.md, payroll-setup.md): the Dashain allowance is 100% of Basic, paid in
    Bhadra on its own (the "Dashain Bonus" add-on), full after 365 days and days / 365 below, excluded under 1 day and
    when leaving before the eligibility date, no days deducted, tax distributed now and over the remaining months, and
    the regular pay left as it is."""
    # A mid-month joiner (Shrawan 15) and a leaver after the eligibility date.
    _dates(w, sita=('2024-01-01', '2026-10-30'), ram=('2026-07-31', None))
    rid = _rule(w, bsMonth=5, minDays=1)
    r = get(w['hr'], f'/festival-rules/{rid}/estimate', {'fiscalYearStart': 2083})
    assert r.body['eligibilityDate'] == '2026-08-17'   # Bhadra 1, 2083
    e = {x['empCode']: x for x in r.body['rows']}
    assert (e['E001']['amount'], e['E001']['remark']) == ('40000.00', 'Full')
    # 18 days (31 July to 17 August, both counted): 30,000 x 18 / 365 = 1479.452... to the paisa.
    assert (e['E002']['fullDays'], e['E002']['amount'], e['E002']['remark']) == (18, '1479.45', 'Pro rata')
    assert r.body['total'] == '41479.45'
    made = post(w['hr'], f'/festival-rules/{rid}/run', {'periodId': period(w, P5), 'fiscalYearStart': 2083,
                                                        'taxRecovery': 'distribute'})
    assert made.status == 201, made
    assert post(w['hr'], f"/runs/{made.body['id']}/compute").status == 200
    s = slip(w, made.body['id'], w['demo']['ram'])
    assert _line(s, 'FESTIVAL')['amount'] == '1479.45' and _line(s, 'BASIC') is None
    assert s['tax']['regularShare'] is False and s['tax']['onPaymentRecovery'] == 'distribute'


# Ghatasthapana 2083 (Ashwin 25) is 11 October 2026 in Empora's holiday catalogue (shifts/holiday_catalog.py).
GHATASTHAPANA = '2026-10-11'


def _career(w, emp, kind, on, details, status='applied'):
    execute("""INSERT INTO career_event (company_id, employee_id, kind, effective_date, details, status)
               VALUES (%s, %s, %s, %s, %s::jsonb, %s)""", [w['demo']['company_id'], emp, kind, on, json.dumps(details), status])


def _rows(w, rule_id, fy=2083) -> tuple[dict, dict]:
    r = get(w['hr'], f'/festival-rules/{rule_id}/estimate', {'fiscalYearStart': fy})
    assert r.status == 200, r
    return r.body, {x['empCode']: x for x in r.body['rows']}


def test_the_eligibility_date_can_be_any_day_of_the_year_or_a_festival_day(w):
    """Rigo's Eligibility date is any date: HKU's Dashain, paid in Bhadra, counted service to Ghatasthapana."""
    _dates(w, ram=('2026-06-15', None))
    # As before: no month named, the payment month's day.
    rid = _rule(w, bsMonth=5)
    body, e = _rows(w, rid)
    assert (body['eligibilityDate'], body['eligibilityFestival'], body['baseDate']) == ('2026-08-17', '', '2026-08-17')
    assert (e['E002']['fullDays'], e['E002']['amount']) == (64, '5260.27')   # 30,000 x 64 / 365
    rule = get(w['hr'], '/festival-rules').body['rules'][0]
    assert (rule['eligibilityMonth'], rule['eligibilityFestival'], rule['countFrom']) == (None, None, 'join')
    # A day of another month: Ashwin 25.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'eligibilityMonth': 6, 'eligibilityDay': 25}).status == 200
    body, e = _rows(w, rid)
    assert (body['eligibilityDate'], body['eligibilityFestival']) == (GHATASTHAPANA, '')
    # 15 June to 11 October, both counted: 119 days; 30,000 x 119 / 365.
    assert (e['E002']['fullDays'], e['E002']['countedFrom'], e['E002']['amount'], e['E002']['remark']) == \
        (119, '2026-06-15', '9780.82', 'Pro rata')
    assert e['E001']['amount'] == '40000.00'
    # A festival day of the calendar wins where the calendar dates it.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'eligibilityMonth': None, 'eligibilityDay': 1,
                                                    'eligibilityFestival': 'ghatasthapana'}).status == 200
    body, e = _rows(w, rid)
    assert (body['eligibilityDate'], body['eligibilityFestival'], e['E002']['amount']) == \
        (GHATASTHAPANA, 'Ghatasthapana', '9780.82')
    assert {'key': 'ghatasthapana', 'name': 'Ghatasthapana'} in get(w['hr'], '/festival-rules').body['festivalDays']
    # A year the calendar has no date for: the rule's month and day (here the payment month's first day).
    body, _ = _rows(w, rid, fy=2084)
    assert (body['eligibilityDate'], body['eligibilityFestival']) == (str(bs_month_bounds(2084, 5)['startAd']), '')
    # Checked.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'eligibilityFestival': 'no_such_day'}).status == 400
    assert patch(w['hr'], f'/festival-rules/{rid}', {'eligibilityMonth': 13}).status == 400


def test_outside_the_payment_month_the_base_is_the_pay_of_the_payment_month(w):
    """Rigo works the amount out when it pays it: a raise after the payment month is not in it, even where it starts
    before the eligibility date; with no pay in the payment month there is nothing."""
    _dates(w, ram=('2024-01-01', None))
    assert post(w['hr'], '/assignments', {'employeeId': w['demo']['ram'], 'structureVersionId': w['std'], 'from': '2026-09-20',
                                          'baseAmounts': {'BASIC': '36000.00'}}).status == 201
    rid = _rule(w, bsMonth=5, eligibilityFestival='ghatasthapana')
    body, e = _rows(w, rid)
    assert body['baseDate'] == '2026-09-16'   # Bhadra 2083's last day
    assert (e['E002']['base'], e['E002']['amount']) == ('30000.00', '30000.00')
    # Paid in Ashwin with the same eligibility date (inside the payment month): read on that date, as rules always were.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'bsMonth': 6}).status == 200
    body, e = _rows(w, rid)
    assert (body['baseDate'], e['E002']['base']) == (GHATASTHAPANA, '36000.00')
    # Pay that starts only after the payment month.
    assert patch(w['hr'], f'/festival-rules/{rid}', {'bsMonth': 5}).status == 200
    execute("DELETE FROM salary_assignment WHERE employee_id = %s AND lower(valid) < '2026-09-20'", [w['demo']['ram']])
    _, e = _rows(w, rid)
    assert (e['E002']['amount'], e['E002']['reason']) == ('0.00', 'no salary in the payment month')


def test_service_can_be_counted_from_the_last_branch_transfer_or_rejoining(w):
    """Rigo counted the Dashain service of HKU's one 2026 branch transfer from the transfer (181 days to Ghatasthapana)."""
    _dates(w, ram=('2024-01-01', None))
    sita, ram = w['demo']['sita'], w['demo']['ram']
    branch = w['demo']['branch_id']
    _career(w, sita, 'transfer', '2026-04-14', {'branchId': branch, 'event': 'Branch Transfer'})
    _career(w, ram, 'transfer', '2026-04-14', {'orgUnitId': None, 'event': 'Department Transfer'})
    _career(w, ram, 'rehire', '2026-07-01', {}, status='cancelled')
    rid = _rule(w, bsMonth=5, eligibilityFestival='ghatasthapana')
    # Counted from joining (the default): both full.
    _, e = _rows(w, rid)
    assert (e['E001']['countedFrom'], e['E001']['amount'], e['E002']['amount']) == ('2024-01-01', '40000.00', '30000.00')
    assert patch(w['hr'], f'/festival-rules/{rid}', {'countFrom': 'last_transfer'}).status == 200
    _, e = _rows(w, rid)
    # 14 April to 11 October, both counted: 181 days; 40,000 x 181 / 365.
    assert (e['E001']['countedFrom'], e['E001']['fullDays'], e['E001']['amount'], e['E001']['remark']) == \
        ('2026-04-14', 181, '19835.62', 'Pro rata')
    # A department transfer and a cancelled rejoining do not count.
    assert (e['E002']['countedFrom'], e['E002']['amount']) == ('2024-01-01', '30000.00')
    # A rejoining does; a transfer after the eligibility date does not.
    _career(w, ram, 'rehire', '2026-07-01', {})
    _career(w, sita, 'transfer', '2026-10-20', {'branchId': branch})
    _, e = _rows(w, rid)
    assert (e['E002']['countedFrom'], e['E002']['fullDays'], e['E002']['amount']) == ('2026-07-01', 103, '8465.75')
    assert e['E001']['countedFrom'] == '2026-04-14'
    assert patch(w['hr'], f'/festival-rules/{rid}', {'countFrom': 'since_birth'}).status == 400


def test_hku_dashain_with_rigos_eligibility_date(w):
    """HKU's Dashain rule as Rigo paid it in Bhadra 2083: 100% of Basic, paid separately in Bhadra, service counted to
    Ghatasthapana (Ashwin 25 where the calendar has no date) from joining or the last branch transfer, full from 365
    days, days / 365 below, excluded under 1 day and when leaving before that date, nothing deducted."""
    _dates(w, sita=('2023-04-01', None), ram=('2025-12-16', None))
    _career(w, w['demo']['sita'], 'transfer', '2026-04-14', {'branchId': w['demo']['branch_id'], 'event': 'Branch Transfer'})
    rid = _rule(w, bsMonth=5, eligibilityMonth=6, eligibilityDay=25, eligibilityFestival='ghatasthapana',
                countFrom='last_transfer', minDays=1)
    body, e = _rows(w, rid)
    assert body['eligibilityDate'] == GHATASTHAPANA
    assert (e['E001']['fullDays'], e['E001']['amount']) == (181, '19835.62')
    # 16 December 2025 to 11 October 2026: 300 days; 30,000 x 300 / 365.
    assert (e['E002']['fullDays'], e['E002']['amount']) == (300, '24657.53')
    made = post(w['hr'], f'/festival-rules/{rid}/run', {'periodId': period(w, P5), 'fiscalYearStart': 2083})
    assert made.status == 201, made
    assert made.body['total'] == '44493.15'
