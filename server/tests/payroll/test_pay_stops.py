"""
Standing stop pay (docs/rigo-parity/07-payroll-processing.md PP-5), as Rigo's Stop Payment:

- stopped from the 1st: no regular payslip that month, and pre-flight lists the stop; stopped from the 16th of a
  30-day month: paid for 15 days;
- resuming pays from the resume date, and History shows stopped from, resumed from and months;
- with "deduct days", the festival allowance's months of service and the service length leave out the stopped days;
- cancelling before a locked run used it removes its effect, needs a reason, and is refused afterwards;
- with four-eyes on, a stop waits for another HR user; the Overview count is the stops in force today.
"""
from __future__ import annotations

import pytest
from django.test import Client

from empora.payroll import pay_stops
from tests.web.factories import set_safeguards

from .helpers import attendance_for, get, line, master_data, one, post, set_policy

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083, 31 days
P7 = (2083, 7, '2026-10-18', '2026-11-16')   # Kartik 2083, 30 days


@pytest.fixture
def w(demo, login_as):
    hr, hr2 = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    emp = login_as(['employee'], employee_id=demo['ram'])
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'emp': emp.token, 'sita': demo['sita'], 'ram': demo['ram']}


def stop(w, from_, **kw):
    body = {'employeeId': w['sita'], 'category': 'suspension', 'reason': 'Under investigation', 'from': from_, **kw}
    return post(w['hr'], '/pay-stops', body)


def run(w, p, lock=False) -> str:
    for emp in (w['sita'], w['ram']):
        attendance_for(emp, p[2], p[3])
    pid = post(w['hr'], '/periods', {'bsYear': p[0], 'bsMonth': p[1]}).body['period']['id']
    rid = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    if lock:
        assert post(w['hr'], f'/runs/{rid}/review').status == 200
        assert post(w['hr2'], f'/runs/{rid}/approve').status == 200
        assert post(w['hr'], f'/runs/{rid}/lock').status == 200
    return rid


def slip(w, rid, emp):
    s = next((x for x in get(w['hr'], f'/runs/{rid}').body['payslips'] if x['employee_id'] == emp), None)
    return s and get(w['hr'], f"/payslips/{s['id']}").body


def test_stopped_from_the_first_gets_no_payslip_and_pre_flight_lists_it(w):
    r = stop(w, P6[2])
    assert r.status == 201 and r.body['status'] == 'active', r
    rid = run(w, P6)
    assert slip(w, rid, w['sita']) is None and slip(w, rid, w['ram']) is not None
    pf = post(w['hr'], f'/runs/{rid}/preflight').body
    assert pf['info']['stopped'] == [f'E001: {P6[2]} to {P6[3]}']
    assert get(w['hr'], '/pay-stops').body['activeNow'] == 1
    # One open stop per person; payroll roles only.
    assert stop(w, '2026-10-01').status == 409
    assert get(w['emp'], '/pay-stops').status == 403


def test_stopped_from_the_16th_of_a_30_day_month_is_paid_15_days(w):
    assert stop(w, '2026-11-02').status == 201
    d = slip(w, run(w, P7), w['sita'])
    assert d['payslip']['paid_days'] == '15.00'
    assert line(d['lines'], 'BASIC') == '20000.00'


def test_resume_pays_from_its_date_and_history_shows_it(w):
    s = stop(w, P6[2]).body['id']
    assert post(w['hr'], f'/pay-stops/{s}/resume', {'from': P6[2]}).status == 400
    r = post(w['hr'], f'/pay-stops/{s}/resume', {'from': '2026-10-02'})
    assert r.status == 200 and r.body['resumedFrom'] == '2026-10-02', r
    d = slip(w, run(w, P6), w['sita'])
    assert d['payslip']['paid_days'] == '16.00'                       # 2 to 17 October
    hist = get(w['hr'], '/pay-stops', {'tab': 'history'}).body['stops']
    assert [(h['from'], h['to'], h['resumedFrom'], h['months'], h['status']) for h in hist] == [
        (P6[2], '2026-10-01', '2026-10-02', 1, 'resumed')]
    assert get(w['hr'], '/pay-stops').body['stops'] == []


def test_deducted_days_come_off_festival_service_and_service_length(w):
    s = stop(w, '2026-07-17', deductService=True, category='leave_of_absence', reason='Study leave').body['id']
    assert post(w['hr'], f'/pay-stops/{s}/resume', {'from': '2026-09-17'}).status == 200
    assert pay_stops.deducted_days(w['demo']['company_id'], w['sita'], '2026-07-17', '2027-07-16') == 62
    service = pay_stops.service_days(w['demo']['company_id'], w['sita'], on=__import__('datetime').date(2026, 9, 30))
    assert service == {'days': 273 - 62, 'deducted': 62}
    rid = run(w, P6)
    months = {r['employee_id']: r['inputs_snapshot']['input']['extras']['monthsOfServiceInFy']
              for r in [one('SELECT employee_id::text, inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, e])
                        for e in (w['sita'], w['ram'])]}
    assert months == {w['sita']: 10, w['ram']: 12}


def test_cancel_needs_a_reason_and_is_refused_once_a_locked_run_used_the_stop(w):
    a = stop(w, '2026-11-02').body['id']
    assert post(w['hr'], f'/pay-stops/{a}/cancel', {}).status == 400
    assert post(w['hr'], f'/pay-stops/{a}/cancel', {'reason': 'entered by mistake'}).status == 200
    assert get(w['hr'], '/pay-stops', {'tab': 'cancelled'}).body['stops'][0]['cancelReason'] == 'entered by mistake'
    assert line(slip(w, run(w, P7), w['sita'])['lines'], 'BASIC') == '40000.00'

    b = stop(w, P6[2]).body['id']
    run(w, P6, lock=True)
    no = post(w['hr'], f'/pay-stops/{b}/cancel', {'reason': 'late'})
    assert no.status == 409 and 'resume' in no.body['error']


def test_with_four_eyes_a_stop_waits_for_another_hr_user(w):
    set_safeguards(w['demo']['company_id'], maker_checker=True)
    ev = one("""INSERT INTO career_event (company_id, employee_id, kind, effective_date, status)
                VALUES (%s, %s, 'suspension', %s, 'applied') RETURNING id::text""", [w['demo']['company_id'], w['sita'], P6[2]])['id']
    r = stop(w, P6[2], careerEventId=ev, note='pending inquiry')
    assert r.status == 202 and r.body['status'] == 'pending', r
    rows = get(w['hr'], '/pay-stops').body['stops']
    assert (rows[0]['status'], rows[0]['event'], rows[0]['note']) == ('pending', 'Suspension', 'pending inquiry')
    assert get(w['hr'], '/pay-stops').body['activeNow'] == 0
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'pay_stop' AND object_id = %s", [r.body['id']])['id']

    def decide(tok):
        return Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}').status_code
    assert decide(w['hr']) == 403
    assert decide(w['hr2']) == 200
    assert get(w['hr'], '/pay-stops').body['stops'][0]['status'] == 'active'
    # A career event of another kind is refused.
    other = one("""INSERT INTO career_event (company_id, employee_id, kind, effective_date, status)
                   VALUES (%s, %s, 'promotion', %s, 'applied') RETURNING id::text""", [w['demo']['company_id'], w['ram'], P6[2]])['id']
    assert post(w['hr'], '/pay-stops', {'employeeId': w['ram'], 'category': 'suspension', 'reason': 'x', 'from': P6[2],
                                        'careerEventId': other}).status == 400


def test_stopped_pay_is_paid_back_on_resume_only_when_the_company_says_so(w):
    s = stop(w, P6[2]).body['id']
    run(w, P6, lock=True)
    assert post(w['hr'], f'/pay-stops/{s}/resume', {'from': P7[2]}).status == 200
    # The default (Rigo's Stop Payment): the stopped month is not paid back.
    rid = run(w, P7)
    assert line(slip(w, rid, w['sita'])['lines'], 'ARREARS') is None
    # Paid back on resume: Ashwin's 31 stopped days at the salary then, once, with SSF on the basic inside it.
    set_policy(w['demo']['company_id'], stoppedPay='paid_on_resume')
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    assert line(slip(w, rid, w['sita'])['lines'], 'ARREARS') == '60000.00'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, w['sita']])['inputs_snapshot']
    assert snap['input']['extras']['arrearsBasic'] == '40000.00'
    assert one('SELECT paid_back_run_id::text AS r FROM pay_stop WHERE id = %s', [s])['r'] == rid
    emp = {'id': w['sita'], 'join_date': None, 'exit_date': None}
    later = {'id': '00000000-0000-7000-8000-00000000beef'}
    assert pay_stops.back_pay(w['demo']['company_id'], emp, later, {'start_ad': '2026-11-17'}) is None
