"""
Industrial pay (docs/industrial-baseline.md §6): daily and hourly wages on the salary assignment, shift and night
allowances as the company's own dated rules, the placement each payslip keeps and the labour cost by cost centre.
"""
from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.test import Client

from engines.payroll import compute_payslip
from engines.payroll.fixtures import base_input
from empora.core.settings_store import get_setting, put_setting
from empora.db import models as m
from tests.core.fixtures import demo, login_as  # noqa: F401  (fixtures)
from tests.payroll.helpers import attendance_for, execute, get, line, master_data, one, post, set_policy
from tests.web.factories import make_company

P5 = (2083, 5, '2026-08-17', '2026-09-16')     # Bhadra 2083, 31 days: 4 Saturdays (weekly offs)
WAGE = {'basis': 'daily', 'rate': '800.00', 'units': '20.00', 'hoursPerDay': 8}


def wf(tok, method, path, body=None):
    c, h = Client(), {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    url = f'/api/v1/workforce/{path}'
    if method in ('get', 'delete'):
        return getattr(c, method)(url, **h)
    return getattr(c, method)(url, json.dumps(body or {}), content_type='application/json', **h)


@pytest.fixture
def pay(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    execute('UPDATE employee SET ot_eligible = true WHERE id = ANY(%s)', [[demo['sita'], demo['ram']]])
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    r = post(hr.token, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-01-01',
                                        'baseAmounts': {'BASIC': '30000.00', 'DA': '7380.00'}})
    assert r.status == 201, r
    return {'demo': demo, 'hr': hr.token, 'std': std, 'login_as': login_as}


def assign(pay, basis, rate, base=None, from_='2026-01-01'):
    return post(pay['hr'], '/assignments', {'employeeId': pay['demo']['sita'], 'structureVersionId': pay['std'], 'from': from_,
                                            'baseAmounts': base or {}, 'wageBasis': basis, 'wageRate': rate})


def run_slip(pay, emp=None):
    """A computed regular run of P5 and one employee's payslip (Sita by default)."""
    period = post(pay['hr'], '/periods', {'bsYear': P5[0], 'bsMonth': P5[1]}).body['period']['id']
    r = post(pay['hr'], '/runs', {'periodId': period})
    assert r.status == 201, r
    c = post(pay['hr'], f"/runs/{r.body['id']}/compute")
    assert c.status == 200, c
    return r.body['id'], slip_of(pay, r.body['id'], emp or pay['demo']['sita'])


def slip_of(pay, run_id, emp):
    s = next(x for x in get(pay['hr'], f'/runs/{run_id}').body['payslips'] if x['employee_id'] == emp)
    return get(pay['hr'], f"/payslips/{s['id']}").body


def snapshot(run_id, emp):
    return one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run_id, emp])['inputs_snapshot']


def ot(emp, day, minutes):
    execute("""INSERT INTO ot_slip (employee_id, local_date, detected_min, approved_min, status, day_type)
               VALUES (%s, %s, %s, %s, 'approved', 'working')""", [emp, day, minutes, minutes])


# ---------------------------------------------------------------- the engine

def test_the_engine_pays_basic_from_the_wage_and_leaves_recorded_inputs_alone():
    monthly = compute_payslip(base_input(attendance={'paidDays': '20'}))
    daily = compute_payslip({**base_input(attendance={'paidDays': '20', 'otHours': '2'}, base={'ALLOWANCE': '3100'}),
                             'wage': WAGE})
    assert line(monthly['lines'], 'BASIC') != line(daily['lines'], 'BASIC')
    assert line(daily['lines'], 'BASIC') == '16000.00'                    # 20 days × 800, not prorated again
    assert line(daily['lines'], 'ALLOWANCE') == '2000.00'                 # a fixed monthly amount is still prorated
    assert line(daily['lines'], 'OT') == '300.00'                         # 2 h × (800 ÷ 8) × 1.5
    texts = {e['code']: e['text'] for e in daily['explain']}
    assert texts['BASIC'] == '20.00 days × daily wage 800.00 = 16000.00'
    hourly = compute_payslip({**base_input(), 'wage': {'basis': 'hourly', 'rate': '95.00', 'units': '200', 'hoursPerDay': 8}})
    assert line(hourly['lines'], 'BASIC') == '19000.00' and 'BelowMinimumWage' in hourly['flags']     # 95 < 101 an hour
    assert 'BelowMinimumWage' not in daily['flags']                                                   # 800 >= 754 a day


def test_festival_allowance_is_not_worked_out_for_a_wage_and_leave_pay_uses_the_day_wage():
    due = base_input(period={'bsYear': 2083, 'bsMonth': 6, 'daysInMonth': 31, 'fiscalYearStart': 2083, 'monthIndexInFy': 3},
                     base={})
    r = compute_payslip({**due, 'wage': WAGE})
    assert line(r['lines'], 'FESTIVAL') is None and 'FestivalNotDerived' in r['flags']
    paid_by_hr = compute_payslip({**due, 'wage': WAGE, 'inputs': [{'code': 'FESTIVAL', 'amount': '20000.00'}]})
    assert line(paid_by_hr['lines'], 'FESTIVAL') == '20000.00'
    leaver = compute_payslip({**base_input(base={}, extras={'leaveEncashDays': '3', 'isFinalSettlement': True}), 'wage': WAGE})
    assert line(leaver['lines'], 'LEAVE_ENCASH') == '2400.00'             # 3 days × 800


# ---------------------------------------------------------------- salary assignments

def test_a_wage_needs_its_rate_and_no_basic_amount_and_the_rate_is_audited_protected(pay):
    assert assign(pay, 'daily', None).status == 400
    assert assign(pay, 'daily', '800.00', {'BASIC': '1.00'}).status == 400
    assert assign(pay, 'monthly', '800.00', {'BASIC': '40000.00'}).status == 400
    assert assign(pay, 'daily', '800.00').status == 201
    listed = get(pay['hr'], '/assignments', {'employeeId': pay['demo']['sita']}).body['assignments']
    assert [(a['wage_basis'], a['wage_rate'], a['base_amounts']) for a in listed] == [('daily', '800.00', {})]
    entry = one("SELECT after FROM audit_log WHERE table_name = 'salary_assignment' AND row_id = %s ORDER BY id DESC LIMIT 1",
                [pay['demo']['sita']])['after']
    assert entry['wageBasis'] == 'daily' and set(entry['wageRate']) == {'protected'}     # the rate is encrypted
    h = get(pay['hr'], '/assignments/history', {'employeeId': pay['demo']['sita']}).body
    assert h['current'][0]['wageRate'] == '800.00' and h['changes'][0]['wageRate'] == '800.00'


# ---------------------------------------------------------------- pay runs

def test_a_daily_wage_pays_the_paid_days_or_the_days_worked_and_overtime_at_its_rate(pay):
    sita, ram = pay['demo']['sita'], pay['demo']['ram']
    assert assign(pay, 'daily', '800.00').status == 201
    attendance_for(sita, P5[2], P5[3], absent=('2026-08-18', '2026-08-19'))
    attendance_for(ram, P5[2], P5[3])
    ot(sita, '2026-08-20', 120)
    run_id, s = run_slip(pay)
    assert line(s['lines'], 'BASIC') == '23200.00'                        # 29 paid days × 800 (weekly offs included)
    assert line(s['lines'], 'OT') == '300.00'
    assert any('29.00 days × daily wage 800.00' in e['text'] for e in s['payslip']['explain'])
    assert snapshot(run_id, sita)['input']['wage'] == {'basis': 'daily', 'rate': '800.00', 'units': '29.00', 'hoursPerDay': 8}
    assert line(slip_of(pay, run_id, ram)['lines'], 'BASIC') == '30000.00'  # a monthly salary as before
    assert 'wage' not in snapshot(run_id, ram)['input']
    set_policy(pay['demo']['company_id'], dailyWageDays='worked_days')
    assert post(pay['hr'], f'/runs/{run_id}/compute').status == 200
    assert line(slip_of(pay, run_id, sita)['lines'], 'BASIC') == '20000.00'  # 25 days worked × 800


def test_an_hourly_wage_pays_the_normal_hours_and_paid_leave(pay):
    sita = pay['demo']['sita']
    assert assign(pay, 'hourly', '100.00').status == 201
    attendance_for(sita, P5[2], P5[3])
    attendance_for(pay['demo']['ram'], P5[2], P5[3])
    execute("UPDATE attendance_day SET status = 'OnLeave', worked_min = 0 WHERE employee_id = %s AND local_date = '2026-08-20'", [sita])
    execute("UPDATE attendance_day SET worked_min = 540, ot_min = 60 WHERE employee_id = %s AND local_date = '2026-08-21'", [sita])
    _, s = run_slip(pay)
    assert line(s['lines'], 'BASIC') == '21600.00'                        # (26 days × 8 h + 8 h of leave) × 100
    assert 'BelowMinimumWage' in s['payslip']['flags']                    # 100 < 101 an hour (rule min_wage)


def test_a_wage_change_inside_the_period_stops_preflight(pay):
    assert assign(pay, 'monthly', None, {'BASIC': '40000.00'}).status == 201
    assert assign(pay, 'daily', '800.00', from_='2026-09-01').status == 201
    attendance_for(pay['demo']['sita'], P5[2], P5[3])
    attendance_for(pay['demo']['ram'], P5[2], P5[3])
    period = post(pay['hr'], '/periods', {'bsYear': P5[0], 'bsMonth': P5[1]}).body['period']['id']
    run = post(pay['hr'], '/runs', {'periodId': period}).body['id']
    pf = post(pay['hr'], f'/runs/{run}/preflight').body
    assert [b['employees'] for b in pf['blockers'] if b['code'] == 'wage_basis_changes'] == [['E001']]


# ---------------------------------------------------------------- allowance rules

def test_allowance_rules_are_the_companys_dated_data(pay):
    hr, gen = pay['hr'], pay['demo']['shift_id']
    clerk = pay['login_as'](['attendance_admin']).token
    rule = {'code': 'SHIFT_ALW', 'name': 'Shift allowance', 'kind': 'shift', 'shiftIds': [gen], 'amount': '100.00',
            'from': '2026-01-01'}
    assert wf(clerk, 'get', 'allowance-rules').status_code == 403
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'code': 'OT'}).status_code == 400
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'shiftIds': []}).status_code == 400
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'rate': '0.1'}).status_code == 400
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'kind': 'night'}).status_code == 400
    other = m.Shift.objects.create(company=make_company('OTHER'), code='X', name_en='X', start_time='09:00', end_time='17:00')
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'shiftIds': [str(other.id)]}).status_code == 404
    created = wf(hr, 'post', 'allowance-rules', rule)
    assert created.status_code == 201, created.content
    rid = created.json()['rule']['id']
    assert wf(hr, 'post', 'allowance-rules', {**rule, 'taxable': False}).status_code == 400     # one line, one tax treatment
    listed = wf(hr, 'get', 'allowance-rules').json()
    assert [(r['code'], r['amount'], r['to']) for r in listed['rules']] == [('SHIFT_ALW', '100.00', None)]
    assert listed['nightWindow'] is None                                  # the night window is off by default
    assert wf(hr, 'post', f'allowance-rules/{rid}/end', {'to': '2025-12-31'}).status_code == 400
    assert wf(hr, 'post', f'allowance-rules/{rid}/end', {'to': '2026-12-31'}).json()['rule']['to'] == '2026-12-31'
    assert wf(hr, 'delete', f'allowance-rules/{rid}').status_code == 200
    trail = [r['action'] for r in m.AuditLog.objects.filter(table_name='allowance_rule', row_id=rid).order_by('id').values('action')]
    assert trail == ['create', 'update', 'delete']


def test_a_run_pays_the_allowances_keeps_the_placement_and_totals_cost_centres(pay):
    sita, ram, hr = pay['demo']['sita'], pay['demo']['ram'], pay['hr']
    company = pay['demo']['company_id']
    put_setting(company, 'attendance.policy', {**(get_setting(company, 'attendance.policy') or {}), 'nightWindowEnabled': True})
    assert assign(pay, 'monthly', None, {'BASIC': '40000.00'}).status == 201
    for p in (sita, ram):
        attendance_for(p, P5[2], P5[3])
    execute("""UPDATE attendance_day SET shift_id = %s,
                      first_in = (local_date + time '14:00') AT TIME ZONE 'Asia/Kathmandu',
                      last_out = (local_date + time '22:30') AT TIME ZONE 'Asia/Kathmandu'
               WHERE employee_id = %s AND status = 'Present'""", [pay['demo']['shift_id'], sita])
    for rule in ({'code': 'SHIFT_ALW', 'name': 'Second shift allowance', 'kind': 'shift', 'shiftIds': [pay['demo']['shift_id']],
                  'amount': '100.00', 'from': '2026-01-01'},
                 {'code': 'NIGHT_ALW', 'name': 'Night allowance', 'kind': 'night', 'amount': '50.00', 'from': '2026-01-01'}):
        assert wf(hr, 'post', 'allowance-rules', rule).status_code == 201
    cc = wf(hr, 'post', 'cost-centres', {'code': 'PLANT-1', 'nameEn': 'Plant one'}).json()['costCentre']
    assert m.EmployeeAssignment.objects.filter(employee_id=sita).update(cost_centre_id=cc['id']) >= 1
    run_id, s = run_slip(pay)
    assert line(s['lines'], 'SHIFT_ALW') == '2700.00'                     # 27 days on the shift × 100
    assert line(s['lines'], 'NIGHT_ALW') == '675.00'                      # 27 × 30 min after 22:00 = 13.5 h × 50
    texts = [e['text'] for e in s['payslip']['explain']]
    assert 'Night allowance: 13.50 night hour(s) × 50.00 = 675.00 (company allowance rule)' in texts
    snap = snapshot(run_id, sita)
    assert {a['code']: a['units'] for a in snap['allowances']} == {'SHIFT_ALW': 27, 'NIGHT_ALW': 810}
    assert snap['placement']['costCentreCode'] == 'PLANT-1' and snapshot(run_id, ram)['placement']['costCentreId'] is None
    totals = wf(hr, 'get', f'cost-centre-totals?runId={run_id}').json()
    rows = {r['costCentre']: r for r in totals['costCentres']}
    assert set(rows) == {'PLANT-1 Plant one', 'No cost centre'}
    plant = rows['PLANT-1 Plant one']
    assert plant['headcount'] == 1 and plant['allowances'] == '3375.00' and plant['gross'] == s['payslip']['gross']
    assert Decimal(plant['labourCost']) == Decimal(plant['gross']) + Decimal(plant['employerContributions'])
    assert totals['total']['headcount'] == 2
    # A company that shows the employer's SSF inside gross, as Rigo does (PS-12): the totals follow the payslip's gross;
    # labour cost is unchanged.
    set_policy(pay['demo']['company_id'], ssfPresentation='in_gross')
    shown = get(hr, f"/payslips/{s['payslip']['id']}").body
    plant_in = {r['costCentre']: r for r in wf(hr, 'get', f'cost-centre-totals?runId={run_id}').json()['costCentres']}['PLANT-1 Plant one']
    assert plant_in['gross'] == shown['payslip']['gross'] and Decimal(plant_in['gross']) > Decimal(plant['gross'])
    assert plant_in['labourCost'] == plant['labourCost'] and plant_in['net'] == plant['net']
    set_policy(pay['demo']['company_id'], ssfPresentation='employer_outside')
    # A rule that paid someone is ended, not deleted.
    rid = next(r['id'] for r in wf(hr, 'get', 'allowance-rules').json()['rules'] if r['code'] == 'NIGHT_ALW')
    assert wf(hr, 'delete', f'allowance-rules/{rid}').status_code == 409
