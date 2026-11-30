"""
Arrears inside the regular run, with the Arrear Review (docs/rigo-parity/07-payroll-processing.md PP-21): a backdated
raise over two locked months is paid in the next regular run with statutory shares on its basic, once; HR's amount
replaces it with a reason in the audit log; a separate arrears run for months already paid is refused.
"""
from __future__ import annotations

from engines.bs_calendar import bs_month_bounds

from .helpers import attendance_for, get, line, one, patch, post, post_text
from .test_payroll_exceptions import P5, P6, P7, _revise, computed, locked, period, regular, slip, w  # noqa: F401 (fixture)

_b8 = bs_month_bounds(2083, 8)
P8 = (2083, 8, _b8['startAd'], _b8['endAd'])   # Mangsir 2083


def snapshot(payslip_id):
    return one('SELECT inputs_snapshot FROM payslip WHERE id = %s', [payslip_id])['inputs_snapshot']


def test_a_backdated_raise_is_paid_once_in_the_next_regular_run_and_hr_can_set_the_amount(w):
    demo = w['demo']
    sita, ram = demo['sita'], demo['ram']
    regular(w, P5)
    run6 = regular(w, P6)
    # Approved during Kartik, effective from the first day of Bhadra: two locked months.
    _revise(w, sita, {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}, from_=P5[2])
    for emp in (sita, ram):
        attendance_for(emp, P7[2], P7[3])
    rid = computed(w, {'periodId': period(w, P7)})
    d = slip(w, rid, sita)
    # Bhadra 5,000 of basic; Ashwin 5,000 of basic and 5,000 of festival allowance (one month's basic, paid in Ashwin).
    assert line(d['lines'], 'ARREARS') == '15000.00'
    assert snapshot(d['payslip']['id'])['input']['extras']['arrearsBasic'] == '10000.00'
    assert line(d['lines'], 'SSF_EE') == '6050.00'       # 11% of 45,000 + 11% of the 10,000 basic inside the arrears
    months = [e['text'] for e in d['payslip']['explain'] if e['code'] == 'ARREARS' and e['text'].startswith(('Bhadra', 'Ashwin'))]
    assert len(months) == 2, d['payslip']['explain']
    assert line(slip(w, rid, ram)['lines'], 'ARREARS') is None
    rv = get(w['hr'], f'/runs/{rid}/arrears').body['rows']
    assert [(r['empCode'], r['months'], r['calculated'], r['amount'], r['days']) for r in rv] == [
        ('E001', 'Bhadra 2083, Ashwin 2083', '15000.00', '15000.00', 62)]
    assert {h['code']: h['amount'] for h in rv[0]['heads']}['BASIC'] == '10000.00'
    # HR's amount needs a reason; calculating again pays it; the audit log keeps the reason.
    assert patch(w['hr'], f'/runs/{rid}/arrears/{sita}', {'amount': '14000.00'}).status == 400
    r = patch(w['hr'], f'/runs/{rid}/arrears/{sita}', {'amount': '14000.00', 'reason': 'agreed with the employee'})
    assert r.status == 200 and r.body['recalculate'], r
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    assert line(slip(w, rid, sita)['lines'], 'ARREARS') == '14000.00'
    rv = get(w['hr'], f'/runs/{rid}/arrears').body['rows']
    assert (rv[0]['calculated'], rv[0]['amount'], rv[0]['reason']) == ('15000.00', '14000.00', 'agreed with the employee')
    log = one("SELECT after FROM audit_log WHERE action = 'arrears_override' ORDER BY id DESC LIMIT 1")['after']
    assert (log['amount'], log['reason']) == ('14000.00', 'agreed with the employee')
    csv = get(w['hr'], f'/runs/{rid}/arrears', {'format': 'csv'})
    assert csv.headers['Content-Type'].startswith('text/csv') and len(csv.text.strip().splitlines()) == 2
    locked(w, rid)
    # Mangsir does not pay the same arrears again.
    for emp in (sita, ram):
        attendance_for(emp, P8[2], P8[3])
    p8 = period(w, P8)
    r8 = computed(w, {'periodId': p8})
    assert line(slip(w, r8, sita)['lines'], 'ARREARS') is None
    assert get(w['hr'], f'/runs/{r8}/arrears').body['rows'] == []
    # A separate arrears run for Ashwin is refused: Kartik's run paid it.
    ar = post(w['hr'], '/runs', {'periodId': p8, 'runType': 'arrears', 'referencesRunId': run6})
    assert ar.status == 201, ar
    pf = post(w['hr'], f"/runs/{ar.body['id']}/preflight").body
    blocker = next(b for b in pf['blockers'] if b['code'] == 'arrears_already_paid')
    assert blocker['employees'] == ['E001: Ashwin 2083']


def test_an_arrears_run_records_what_it_paid_so_the_regular_run_pays_only_the_rest(w):
    demo = w['demo']
    sita, ram = demo['sita'], demo['ram']
    run6 = regular(w, P6)
    _revise(w, sita, {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}, from_=P6[2])
    p7 = period(w, P7)
    ar = computed(w, {'periodId': p7, 'runType': 'arrears', 'referencesRunId': run6, 'employeeIds': [sita]})
    assert line(slip(w, ar, sita)['lines'], 'ARREARS') == '10000.00'
    locked(w, ar)
    # A second raise for Ashwin, approved later: Kartik's regular run pays only the new difference.
    _revise(w, sita, {'BASIC': '46000.00', 'ALLOWANCE': '20000.00'}, from_=P6[2])
    for emp in (sita, ram):
        attendance_for(emp, P7[2], P7[3])
    rid = computed(w, {'periodId': p7})
    assert line(slip(w, rid, sita)['lines'], 'ARREARS') == '2000.00'
    # HR's amounts from a file: all or nothing.
    bad = post_text(w['hr'], f'/runs/{rid}/arrears/import', 'Employee code,Amount,Reason\nE001,1500,\n')
    assert bad.status == 422 and bad.body['errors'][0]['line'] == 2
    ok = post_text(w['hr'], f'/runs/{rid}/arrears/import', 'Employee code,Amount,Reason\nE001,1500,rounded down\n')
    assert ok.status == 200 and ok.body['imported'] == 1, ok
    assert get(w['hr'], f'/runs/{rid}').body['run']['params']['arrearsOverride'][sita]['amount'] == '1500.00'
