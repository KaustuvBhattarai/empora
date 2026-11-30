"""
Loans and advances as Rigo keeps them at Hulas (docs/rigo-parity/08-payroll-setup.md PS-10): Rigo's heads, each
recovered on its own payslip line; the Calculate preview and the payment schedule (Paid, Skip, Pending); month-wise
General Advances; recovery in full by a final settlement; and the load of Rigo's running advances with their
remaining balance, including the placeholder of no amount.
"""
from __future__ import annotations

from .helpers import attendance_for, get, line, one, patch, post, post_text
from .test_payroll_exceptions import P5, P6, P7, computed, leaver, locked, period, regular, slip, w  # noqa: F401  (w is the fixture)


def schemes(w) -> dict:
    return {s['code']: s for s in get(w['hr'], '/loan-schemes').body['schemes']}


def add(w, code, **body):
    r = post(w['hr2'], '/loans', {'employeeId': w['demo']['ram'], 'schemeId': schemes(w)[code]['id'], 'startBsYear': P5[0],
                                  'startBsMonth': P5[1], **body})
    assert r.status == 201, r
    return r.body['id']


def schedule(w, lid) -> dict:
    r = get(w['hr'], f'/loans/{lid}/schedule')
    assert r.status == 200, r
    return r.body


def states(s) -> list[tuple[str, str, str]]:
    return [(r['period'], r['paid'], r['stateLabel']) for r in s['schedule']]


def test_rigo_heads_are_there_with_their_kinds(w):
    s = schemes(w)
    assert {c: (x['name'], x['kindLabel']) for c, x in s.items()} == {
        'SALA': ('Salary Advance Deduction', 'Advance'), 'OYVS': ('Own Your Vehicle Scheme', 'Loan Repayment'),
        'ADVAN': ('Advance', 'General Advance')}
    comps = {c['code']: c for c in get(w['hr'], '/components').body['components']}
    assert all(comps[c]['type'] == 'deduction' for c in s)
    # A new head makes its own deduction line; a code already used by a pay head is refused.
    r = post(w['hr'], '/loan-schemes', {'code': 'MEDADV', 'name': 'Medical Advance', 'kind': 'advance'})
    assert r.status == 201, r
    assert any(c['code'] == 'MEDADV' and c['type'] == 'deduction' for c in get(w['hr'], '/components').body['components'])
    assert post(w['hr'], '/loan-schemes', {'code': 'BASIC', 'name': 'Basic', 'kind': 'advance'}).status in (400, 409)


def test_calculate_shows_the_schedule_from_the_chosen_month(w):
    r = post(w['hr'], '/loans/preview', {'schemeId': schemes(w)['SALA']['id'], 'principal': '60000.00', 'installments': 6,
                                         'startBsYear': 2083, 'startBsMonth': 8})
    assert r.status == 200, r
    assert (r.body['emi'], r.body['installments'], r.body['endBsYear'], r.body['endBsMonth']) == ('10000.00', 6, 2084, 1)
    assert [x['period'] for x in r.body['schedule']] == ['Mangsir 2083', 'Poush 2083', 'Magh 2083', 'Falgun 2083', 'Chaitra 2083',
                                                         'Baishakh 2084']
    assert {x['stateLabel'] for x in r.body['schedule']} == {'Pending'} and r.body['schedule'][-1]['remaining'] == '0.00'
    # A Loan Repayment gives both the repayments and the monthly amount; a month-wise plan must add up to the amount.
    loan = post(w['hr'], '/loans/preview', {'schemeId': schemes(w)['OYVS']['id'], 'principal': '10000.00', 'emi': '3000.00',
                                            'startBsYear': 2083, 'startBsMonth': 8})
    assert (loan.body['installments'], loan.body['schedule'][-1]['paid']) == (4, '1000.00')
    bad = post(w['hr'], '/loans/preview', {'schemeId': schemes(w)['ADVAN']['id'], 'principal': '10000.00', 'scheduleMode': 'month_wise',
                                           'schedule': [{'bsYear': 2083, 'bsMonth': 8, 'amount': '4000.00'}]})
    assert bad.status == 400 and 'add up to 4000.00' in bad.body['error']


def test_each_head_is_its_own_payslip_line_and_a_paused_month_is_a_skip(w):
    ram = w['demo']['ram']
    sala = add(w, 'SALA', principal='8000.00', installments=4)
    oyvs = add(w, 'OYVS', principal='6000.00', emi='1500.00', installments=4, accountRef='VL-22')
    assert schedule(w, sala)['endLabel'] == 'Mangsir 2083'
    run = regular(w, P5)
    lines = slip(w, run, ram)['lines']
    assert (line(lines, 'SALA'), line(lines, 'OYVS'), line(lines, 'LOAN')) == ('2000.00', '1500.00', None)
    assert next(x for x in lines if x['code'] == 'SALA')['name_en'] == 'Salary Advance Deduction'
    # Paused for Ashwin: no instalment, and the schedule shows Skip with the end a month later.
    assert patch(w['hr'], f'/loans/{sala}', {'status': 'paused', 'reason': 'festival month'}).status == 200
    run2 = regular(w, P6)
    lines2 = slip(w, run2, ram)['lines']
    assert line(lines2, 'SALA') is None and line(lines2, 'OYVS') == '1500.00'
    s = schedule(w, sala)
    assert states(s)[:2] == [('Bhadra 2083', '2000.00', 'Paid'), ('Ashwin 2083', '0.00', 'Skip')]
    assert [x['stateLabel'] for x in s['schedule'][2:]] == ['Pending'] * 3 and s['endLabel'] == 'Poush 2083' and s['paused']
    # The register shows the head, the deducted and the remaining; ?schemeKind= narrows to one kind of head.
    rows = {x['id']: x for x in get(w['hr'], '/loans', {'employeeId': ram}).body['loans']}
    assert (rows[oyvs]['scheme_name'], rows[oyvs]['remaining'], rows[oyvs]['account_ref'], rows[oyvs]['remaining_months']) == \
        ('Own Your Vehicle Scheme', '3000.00', 'VL-22', 2)
    assert [x['id'] for x in get(w['hr'], '/loans', {'schemeKind': 'advance'}).body['loans']] == [sala]


def test_a_month_wise_general_advance_recovers_only_its_months(w):
    ram = w['demo']['ram']
    lid = add(w, 'ADVAN', principal='10000.00', scheduleMode='month_wise',
              schedule=[{'bsYear': 2083, 'bsMonth': 5, 'amount': '4000.00'}, {'bsYear': 2083, 'bsMonth': 7, 'amount': '6000.00'}])
    assert patch(w['hr'], f'/loans/{lid}', {'emi': '1000.00'}).status == 400
    run = regular(w, P5)
    assert line(slip(w, run, ram)['lines'], 'ADVAN') == '4000.00'
    run2 = regular(w, P6)
    assert line(slip(w, run2, ram)['lines'], 'ADVAN') is None
    assert states(schedule(w, lid)) == [('Bhadra 2083', '4000.00', 'Paid'), ('Kartik 2083', '6000.00', 'Pending')]
    # The months still to come are re-planned; they must add up to what is owed.
    assert patch(w['hr'], f'/loans/{lid}', {'schedule': [{'bsYear': 2083, 'bsMonth': 7, 'amount': '5000.00'}]}).status == 400
    r = patch(w['hr'], f'/loans/{lid}', {'schedule': [{'bsYear': 2083, 'bsMonth': 7, 'amount': '3000.00'},
                                                      {'bsYear': 2083, 'bsMonth': 8, 'amount': '3000.00'}]})
    assert r.status == 200, r
    assert [x['period'] for x in schedule(w, lid)['schedule']] == ['Bhadra 2083', 'Kartik 2083', 'Mangsir 2083']


def test_a_final_settlement_recovers_each_head_in_full(w):
    demo = w['demo']
    ram = demo['ram']
    sala = add(w, 'SALA', principal='8000.00', installments=4)
    oyvs = add(w, 'OYVS', principal='6000.00', emi='1500.00', installments=4)
    regular(w, P5)
    leaver(w)
    attendance_for(ram, P6[2], '2026-10-10')
    fs = computed(w, {'periodId': period(w, P6), 'runType': 'final_settlement', 'employeeIds': [ram]}, expect_payslips=1)
    lines = slip(w, fs, ram)['lines']
    assert (line(lines, 'SALA'), line(lines, 'OYVS')) == ('6000.00', '4500.00')
    locked(w, fs)
    rows = {x['id']: x for x in get(w['hr'], '/loans', {'employeeId': ram, 'status': 'history'}).body['loans']}
    assert {rows[sala]['state'], rows[oyvs]['state']} == {'completed'}


CSV = """Employee code,Head,Amount,Terms,Start,Monthly deduction,Deducted,Remaining,Taken on
E002,Salary Advance Deduction,"50,000",10,2083-01,5000,20000,30000,2082-12-20
E001,SALA,0,,Baishakh 2083,0,0,0,
"""


def test_rigo_running_advances_load_with_their_remaining_balance(w):
    ram, sita = w['demo']['ram'], w['demo']['sita']
    dry = post_text(w['hr'], '/loans/import?dryRun=1', CSV)
    assert dry.status == 200, dry
    assert dry.body['new'] == 2 and [r['state'] for r in dry.body['rows']] == ['new', 'new']
    assert get(w['hr'], '/loans').body['loans'] == []
    r = post_text(w['hr'], '/loans/import', CSV)
    assert (r.status, r.body['loaded'], r.body['skipped'], r.body['warnings']) == (200, 2, 0, []), r
    by = {x['employee_id']: x for x in get(w['hr'], '/loans').body['loans']}
    a = by[ram]
    assert (a['scheme_code'], a['principal'], a['opening_repaid'], a['remaining'], a['emi'], a['start_bs_year'], a['start_bs_month'],
            a['installments'], a['taken_on']) == ('SALA', '50000.00', '20000.00', '30000.00', '5000.00', 2083, 1, 10, '2026-04-03')
    # The placeholder of no amount is kept as Rigo has it, and recovers nothing.
    z = by[sita]
    assert (z['principal'], z['emi'], z['remaining'], z['start_label'], z['status']) == ('0.00', '0.00', '0.00', 'Baishakh 2083', 'active')
    trail = one("SELECT after FROM audit_log WHERE table_name = 'loan' AND action = 'create' AND row_id = %s", [a['id']])['after']
    assert trail['source'] == 'rigo_register' and trail['openingRepaid'] == '20000.00'
    # Loaded again: nothing is added twice.
    again = post_text(w['hr'], '/loans/import', CSV)
    assert (again.body['loaded'], again.body['skipped']) == (0, 2)
    # Empora goes on from Rigo's balance: the first run takes the monthly deduction; the months Rigo recovered show as
    # paid before Empora.
    run = regular(w, P5)
    assert line(slip(w, run, ram)['lines'], 'SALA') == '5000.00'
    assert line(slip(w, run, sita)['lines'], 'SALA') is None
    s = schedule(w, a['id'])['schedule']
    assert [(x['period'], x['stateLabel'], x.get('beforeEmpora', False)) for x in s[:5]] == [
        ('Baishakh 2083', 'Paid', True), ('Jestha 2083', 'Paid', True), ('Ashadh 2083', 'Paid', True), ('Shrawan 2083', 'Paid', True),
        ('Bhadra 2083', 'Paid', False)]
    assert len(s) == 10 and s[4]['remaining'] == '25000.00' and s[-1]['period'] == 'Magh 2083'


def test_a_bad_row_loads_nothing_and_a_mismatch_is_a_warning(w):
    bad = CSV + 'E404,SALA,1000,1,2083-01,1000,0,1000,\n'
    r = post_text(w['hr'], '/loans/import', bad)
    assert r.status == 400 and r.body['details']['errors'] == [{'row': 4, 'message': 'no employee with code E404'}]
    assert get(w['hr'], '/loans').body['loans'] == []
    odd = 'Employee code,Head,Amount,Start,Monthly deduction,Deducted,Remaining\nE002,SALA,10000,2083-04,2000,1000,6000\n'
    r = post_text(w['hr'], '/loans/import', odd)
    assert r.status == 200 and r.body['loaded'] == 1
    assert 'the remaining balance is used' in r.body['warnings'][0]['message']
    assert get(w['hr'], '/loans').body['loans'][0]['remaining'] == '6000.00'
    missing = post_text(w['hr'], '/loans/import', 'Employee code,Head,Amount\nE002,SALA,100\n')
    assert missing.status == 400 and 'missing column' in missing.body['error']
