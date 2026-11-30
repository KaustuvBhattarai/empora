"""
Per-head pay on the employee record (docs/rigo-parity/08-payroll-setup.md PS-8), as Rigo's Pay & Benefits:

- Add Pay on Basic changes only Basic; a percent head follows it;
- with four-eyes on, the approver sees the head, before, after, the event reason and the note;
- Income Change History lists date, event reason, before and after;
- Disable from a month stops the head from that month; Basic cannot be disabled;
- a deduction with an end month stops after it without a new salary;
- a backdated change still produces arrears.
"""
from __future__ import annotations

import pytest
from django.test import Client

from empora.db.models import SalaryAssignment, SalaryAssignmentHistory
from tests.web.factories import set_safeguards

from .helpers import attendance_for, get, line, master_data, one, post

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083
P7 = (2083, 7, '2026-10-18', '2026-11-16')   # Kartik 2083


@pytest.fixture
def w(demo, login_as):
    hr, hr2 = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    std = next(s for s in get(hr.token, '/structures').body['structures'] if s['code'] == 'STD')['versions'][0]['id']
    assert post(hr.token, '/components', {'code': 'TRANSPORT', 'nameEn': 'Transport', 'type': 'earning', 'formula': 'BASIC * 0.1'}).status == 201
    assert post(hr.token, '/components', {'code': 'MOBILE', 'nameEn': 'Mobile', 'type': 'earning'}).status == 201
    assert post(hr.token, '/components', {'code': 'CANTEEN', 'nameEn': 'Canteen', 'type': 'deduction'}).status == 201
    made = post(hr.token, '/structures', {'code': 'PS8', 'nameEn': 'Staff', 'components': [{'code': 'BASIC'}, {'code': 'ALLOWANCE'}, {'code': 'ARREARS'},
                                                                                        {'code': 'TRANSPORT'}]})
    assert made.status == 201, made
    sv = made.body['versionId']
    for emp, ver, base in ((demo['sita'], sv, {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}),
                           (demo['ram'], std, {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': ver, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    emp = login_as(['employee'], employee_id=demo['ram'])
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'emp': emp.token, 'sita': demo['sita'], 'sv': sv}


def pay(w, path='', body=None, tok=None):
    url = f"/employees/{w['sita']}/pay{path}"
    return post(tok or w['hr'], url, body) if body is not None else get(tok or w['hr'], url)


def approve(w, request_id):
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [request_id])['id']
    ok = Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr2']}")
    assert ok.status_code == 200, ok.content


def timeline(emp):
    return [(str(a.valid.lower), a.valid.upper and str(a.valid.upper), a.base_amounts, a.disabled_codes, a.reason_code)
            for a in SalaryAssignment.objects.filter(employee_id=emp).order_by('valid__startswith')]


def run(w, p, lock=True) -> dict:
    """A regular run of the month; Sita's payslip lines by code."""
    for emp in (w['demo']['sita'], w['demo']['ram']):
        attendance_for(emp, p[2], p[3])
    pid = post(w['hr'], '/periods', {'bsYear': p[0], 'bsMonth': p[1]}).body['period']['id']
    rid = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    if lock:
        assert post(w['hr'], f'/runs/{rid}/review').status == 200
        assert post(w['hr2'], f'/runs/{rid}/approve').status == 200
        assert post(w['hr'], f'/runs/{rid}/lock').status == 200
    s = next(x for x in get(w['hr'], f'/runs/{rid}').body['payslips'] if x['employee_id'] == w['sita'])
    return {'id': rid, 'lines': get(w['hr'], f"/payslips/{s['id']}").body['lines']}


def head(view, code):
    return next(h for h in view['incomes'] + view['deductions'] if h['code'] == code)


def test_the_record_lists_incomes_and_deductions_with_rigo_types_actions_and_reasons(w):
    v = pay(w).body
    basic, alw, tr = head(v, 'BASIC'), head(v, 'ALLOWANCE'), head(v, 'TRANSPORT')
    assert (basic['type'], basic['amount'], basic['state'], basic['canRevise'], basic['canDisable']) == ('Fixed', '40000.00', 'enabled', True, False)
    assert (alw['canRevise'], alw['canDisable'], alw['source']) == (True, True, 'Salary structure')
    # A percent head is worked out from its formula: Rigo gives it no actions.
    assert (tr['type'], tr['rate'], tr['canRevise'], tr['canDisable']) == ('Percentage', '10% of BASIC', False, False)
    assert [r['name'] for r in v['reasons']][:4] == ['Confirmation', 'Renewal', 'Promotion', 'Other'] and len(v['reasons']) == 15
    assignable = {a['code']: a for a in v['assignable']}
    assert 'MOBILE' in assignable and 'CANTEEN' in assignable and 'BASIC' not in assignable and 'TDS' not in assignable
    assert assignable['CANTEEN']['kind'] == 'deduction'
    # Payroll roles only.
    assert pay(w, tok=w['emp']).status == 403


def test_add_pay_on_basic_changes_only_basic_and_the_percent_head_follows(w):
    # A pay review needs its event reason and a note.
    bad = pay(w, '/revise', {'code': 'BASIC', 'amount': '45000.00', 'from': '2026-09-17'})
    assert bad.status == 400 and 'event reason' in bad.body['error']
    assert pay(w, '/revise', {'code': 'TRANSPORT', 'amount': '100.00', 'from': '2026-09-17', 'reasonCode': 'OTHER', 'note': 'x'}).status == 400
    r = pay(w, '/revise', {'code': 'BASIC', 'amount': '45000.00', 'from': '2026-09-17', 'reasonCode': 'SALARY_REVISED', 'note': 'annual review'})
    assert r.status == 200 and r.body['pending'] is False, r
    assert timeline(w['sita']) == [
        ('2026-01-01', '2026-09-17', {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}, [], None),
        ('2026-09-17', None, {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}, [], 'SALARY_REVISED')]
    lines = run(w, P6, lock=False)['lines']
    assert (line(lines, 'BASIC'), line(lines, 'ALLOWANCE'), line(lines, 'TRANSPORT')) == ('45000.00', '20000.00', '4500.00')
    hist = pay(w, '/history?code=BASIC').body['history']
    assert [(h['date'], h['reason'], h['before'], h['after']) for h in hist] == [
        ('2026-09-17', 'Salary Revised', '40000.00', '45000.00'), ('2026-01-01', 'Initial Pay', None, '40000.00')]
    assert hist[0]['note'] == 'annual review'


def test_a_change_of_an_earlier_date_keeps_later_changes_of_other_heads(w):
    assert pay(w, '/revise', {'code': 'BASIC', 'amount': '45000.00', 'from': '2026-10-18', 'reasonCode': 'PROMOTION', 'note': 'p'}).status == 200
    assert pay(w, '/revise', {'code': 'ALLOWANCE', 'amount': '22000.00', 'from': '2026-09-17', 'reasonCode': 'INCREMENT', 'note': 'i'}).status == 200
    assert [(t[0], t[2]) for t in timeline(w['sita'])] == [
        ('2026-01-01', {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}),
        ('2026-09-17', {'BASIC': '40000.00', 'ALLOWANCE': '22000.00'}),
        ('2026-10-18', {'BASIC': '45000.00', 'ALLOWANCE': '22000.00'})]
    # Every replaced row is kept in the append-only history.
    assert SalaryAssignmentHistory.objects.filter(employee_id=w['sita']).count() >= 2


def test_with_four_eyes_the_approver_sees_head_before_after_reason_and_note(w):
    set_safeguards(w['demo']['company_id'], maker_checker=True)
    r = pay(w, '/revise', {'code': 'BASIC', 'amount': '45000.00', 'from': '2026-09-17', 'reasonCode': 'PROMOTION', 'note': 'Grade 5'})
    assert r.status == 202 and r.body['pending'] is True, r
    assert len(timeline(w['sita'])) == 1
    changes = one('SELECT summary FROM profile_change_request WHERE id = %s', [r.body['requestId']])['summary']['changes']
    got = {c['field']: (c['label'], c['from'], c['to']) for c in changes}
    assert got['BASIC'] == ('Basic salary', '40000.00', '45000.00')
    assert got['reason'][2] == 'Promotion' and got['note'][2] == 'Grade 5' and got['from'][2] == '2026-09-17'
    approve(w, r.body['requestId'])
    assert timeline(w['sita'])[-1][2] == {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}


def test_disable_stops_the_head_from_its_month_and_basic_cannot_be_disabled(w):
    no = pay(w, '/disable', {'code': 'BASIC', 'fromBsYear': 2083, 'fromBsMonth': 7})
    assert no.status == 400 and 'Basic' in no.body['error']
    r = pay(w, '/disable', {'code': 'ALLOWANCE', 'fromBsYear': 2083, 'fromBsMonth': 7, 'reasonCode': 'OTHER', 'note': 'ended'})
    assert r.status == 200, r
    assert timeline(w['sita'])[-1][:4] == ('2026-10-18', None, {'BASIC': '40000.00'}, ['ALLOWANCE'])
    assert line(run(w, P6)['lines'], 'ALLOWANCE') == '20000.00'
    assert line(run(w, P7)['lines'], 'ALLOWANCE') is None
    alw = head(pay(w).body, 'ALLOWANCE')
    assert (alw['state'], alw['canRevise'], alw['canDisable']) == ('disabled', False, False)
    assert pay(w, '/revise', {'code': 'ALLOWANCE', 'amount': '1.00', 'from': '2026-11-17', 'reasonCode': 'OTHER', 'note': 'x'}).status == 409
    assert pay(w, '/history?code=ALLOWANCE').body['history'][0]['after'] == 'Disabled'


def test_an_assigned_deduction_with_an_end_month_stops_after_it(w):
    assert pay(w, '/assign', {'codes': ['CANTEEN', 'MOBILE'], 'fromBsYear': 2083, 'fromBsMonth': 6}).status == 201
    v = pay(w).body
    canteen = head(v, 'CANTEEN')
    assert (canteen['source'], canteen['amount'], canteen['canRemove']) == ('Individual Assignment', None, True)
    assert 'CANTEEN' not in {a['code'] for a in v['assignable']}
    # Initial Pay (no amount yet) needs no event reason.
    r = pay(w, '/revise', {'code': 'CANTEEN', 'amount': '500.00', 'from': '2026-09-17', 'untilBsYear': 2083, 'untilBsMonth': 6})
    assert r.status == 200, r
    assert pay(w, '/remove', {'code': 'MOBILE'}).status == 200
    assert 'MOBILE' in {a['code'] for a in pay(w).body['assignable']}
    assert line(run(w, P6)['lines'], 'CANTEEN') == '500.00'
    assert line(run(w, P7)['lines'], 'CANTEEN') is None
    # A head with pay history is disabled, not deleted.
    assert pay(w, '/remove', {'code': 'CANTEEN'}).status == 409


def test_a_backdated_change_waits_for_approval_and_produces_arrears(w):
    paid = run(w, P6)
    assert line(paid['lines'], 'BASIC') == '40000.00'
    r = pay(w, '/revise', {'code': 'BASIC', 'amount': '46200.00', 'from': '2026-09-17', 'reasonCode': 'SALARY_REVISED', 'note': 'back pay'})
    assert r.status == 202 and r.body['backdated'] is True, r
    changes = one('SELECT summary FROM profile_change_request WHERE id = %s', [r.body['requestId']])['summary']['changes']
    assert any(c['field'] == 'backdated' for c in changes)
    approve(w, r.body['requestId'])
    pid = post(w['hr'], '/periods', {'bsYear': P7[0], 'bsMonth': P7[1]}).body['period']['id']
    ar = post(w['hr'], '/runs', {'periodId': pid, 'runType': 'arrears', 'referencesRunId': paid['id']})
    assert post(w['hr'], f"/runs/{ar.body['id']}/compute").status == 200
    s = next(x for x in get(w['hr'], f"/runs/{ar.body['id']}").body['payslips'] if x['employee_id'] == w['sita'])
    # 6,200 more Basic and its 10% Transport (620) for Ashwin.
    assert line(get(w['hr'], f"/payslips/{s['id']}").body['lines'], 'ARREARS') == '6820.00'


def test_a_new_company_gets_rigo_reasons(demo):
    from empora.payroll.pay_heads import seed_pay_change_reasons
    assert seed_pay_change_reasons(demo['company_id']) == {'reasons': 0}
    n = one('SELECT count(*)::int AS n FROM pay_change_reason WHERE company_id = %s', [demo['company_id']])['n']
    assert n == 15
