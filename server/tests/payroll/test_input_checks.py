"""B20 (PS-3): a one-time input the calculation would ignore is refused, all or nothing, with one reason per line; and
pre-flight warns when overtime is paid both from approved attendance and from an OT input."""
from __future__ import annotations

from empora.db.models import PayrollInput, SalaryComponent

from .helpers import attendance_for, execute, get, post
from .test_ot_pay import ot_slip
from .test_payroll_exceptions import P5, period, w  # noqa: F401  (w is the fixture)


def _run(w) -> str:
    r = post(w['hr'], '/runs', {'periodId': period(w, P5)})
    assert r.status == 201, r
    return r.body['id']


def test_inputs_the_calculation_would_ignore_are_refused_line_by_line(w):
    demo = w['demo']
    run = _run(w)
    # A head the company has but the standard structure does not, and a structure head worked out by a formula.
    SalaryComponent.objects.create(company_id=demo['company_id'], code='MESS', name_en='Mess expense', type='deduction')
    execute("UPDATE salary_component SET formula = 'BASIC * 0.1' WHERE company_id = %s AND code = 'HRA'", [demo['company_id']])
    lines = [
        {'employeeId': demo['sita'], 'componentCode': 'BONUS', 'amount': '1000.00'},      # fine
        {'employeeId': demo['sita'], 'componentCode': 'MESS', 'amount': '500.00'},
        {'employeeId': demo['ram'], 'componentCode': 'HRA', 'amount': '200.00'},
        {'employeeId': demo['ram'], 'componentCode': 'TDS', 'amount': '300.00'},
        {'employeeId': demo['ram'], 'componentCode': 'SSF_EE', 'amount': '10.00'},
        {'employeeId': demo['ram'], 'componentCode': 'CIT', 'amount': '10.00'},
        {'employeeId': demo['ram'], 'componentCode': 'LOAN', 'amount': '10.00'},
        {'employeeId': demo['sita'], 'componentCode': 'OT', 'amount': '750.00'},          # fine: added to computed OT
    ]
    r = post(w['hr'], f'/runs/{run}/inputs', {'inputs': lines})
    assert r.status == 400, r
    assert r.body['error'].startswith('6 inputs would be ignored by the calculation, so nothing was saved: line 2, E001 MESS: '
                                      "not in this employee's salary structure")
    assert [(d['line'], d['employeeCode'], d['code'], d['reason']) for d in r.body['details']] == [
        (2, 'E001', 'MESS', "not in this employee's salary structure"),
        (3, 'E002', 'HRA', 'worked out by a formula, so a one-time amount would be ignored'),
        (4, 'E002', 'TDS', 'worked out by Empora, so a one-time amount would be ignored'),
        (5, 'E002', 'SSF_EE', 'worked out by Empora, so a one-time amount would be ignored'),
        (6, 'E002', 'CIT', 'worked out by Empora, so a one-time amount would be ignored'),
        (7, 'E002', 'LOAN', 'worked out by Empora, so a one-time amount would be ignored'),
    ]
    assert not PayrollInput.objects.filter(run_id=run).exists()
    ok = post(w['hr'], f'/runs/{run}/inputs', {'inputs': [lines[0], lines[-1]]})
    assert ok.status == 201 and ok.body == {'added': 2}


def test_an_employee_without_salary_for_the_period_cannot_take_an_input(w):
    demo = w['demo']
    run = _run(w)
    execute('DELETE FROM salary_assignment WHERE employee_id = %s', [demo['ram']])
    r = post(w['hr'], f'/runs/{run}/inputs', {'inputs': [{'employeeId': demo['ram'], 'componentCode': 'BONUS', 'amount': '1.00'}]})
    assert r.status == 400
    assert r.body['details'][0]['reason'] == 'this employee has no salary assignment for the period'


def test_preflight_warns_when_overtime_comes_from_attendance_and_an_input(w):
    demo = w['demo']
    run = _run(w)
    attendance_for(demo['sita'], P5[2], P5[3])
    ot_slip(demo['sita'], '2026-08-20', 90, 'working')
    assert post(w['hr'], f'/runs/{run}/inputs', {'inputs': [
        {'employeeId': demo['sita'], 'componentCode': 'OT', 'amount': '750.00'}]}).status == 201
    pf = post(w['hr'], f'/runs/{run}/preflight').body
    warn = next(x for x in pf['warnings'] if x['code'] == 'ot_two_sources')
    assert warn['employees'] == ['E001: 1 h 30 min of approved overtime and an OT input of NPR 750.00']


def test_the_input_picker_offers_only_the_heads_the_employee_can_take(w):
    demo = w['demo']
    run = _run(w)
    SalaryComponent.objects.create(company_id=demo['company_id'], code='MESS', name_en='Mess expense', type='deduction')
    execute("UPDATE salary_component SET formula = 'BASIC * 0.1' WHERE company_id = %s AND code = 'HRA'", [demo['company_id']])
    r = get(w['hr'], f'/runs/{run}/input-heads', {'employeeId': demo['sita']})
    assert r.status == 200, r
    codes = set(r.body['codes'])
    assert {'BASIC', 'BONUS', 'OT', 'FESTIVAL', 'ADVANCE'} <= codes
    # Outside the structure, worked out by a formula, or worked out by Empora: not offered.
    assert not {'MESS', 'HRA', 'TDS', 'SSF_EE', 'CIT', 'LOAN', 'GROSS', 'SSF_ER'} & codes
    execute('DELETE FROM salary_assignment WHERE employee_id = %s', [demo['ram']])
    none = get(w['hr'], f'/runs/{run}/input-heads', {'employeeId': demo['ram']})
    assert none.body == {'codes': [], 'reason': 'this employee has no salary assignment for the period'}
