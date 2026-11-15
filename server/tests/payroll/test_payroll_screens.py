"""
Payroll screens and inert settings (audit 05 §6.1 #3, #7; §6.2 #20, #26; §6.3; docs/payroll-corrections.md §7):
structure rename with a Nepali name, loan instalment change / pause / close, a rejection always has a reason, the SSF
sheet carries the employer registration number, and the payslip settings that did nothing are gone.
"""
from __future__ import annotations

from hajiri.company_settings.service import parse_setting
from hajiri.core.settings_store import get_setting, put_setting

from .helpers import attendance_for, get, one, patch, post
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)


def test_a_structure_is_renamed_in_place_with_a_nepali_name(w, login_as):
    s = get(w['hr'], '/structures').body['structures'][0]
    r = patch(w['hr'], f"/structures/{s['id']}", {'nameEn': ' Staff salary ', 'nameNe': 'कर्मचारी तलब'})
    assert r.status == 200 and r.body == {'id': s['id'], 'nameEn': 'Staff salary', 'nameNe': 'कर्मचारी तलब'}
    after = next(x for x in get(w['hr'], '/structures').body['structures'] if x['id'] == s['id'])
    assert (after['name_en'], after['name_ne'], after['code'], after['versions']) == ('Staff salary', 'कर्मचारी तलब', s['code'], s['versions'])
    trail = one("SELECT before, after FROM audit_log WHERE table_name = 'salary_structure' AND action = 'update' ORDER BY id DESC LIMIT 1")
    assert trail['before']['nameEn'] == s['name_en'] and trail['after']['nameNe'] == 'कर्मचारी तलब'
    assert patch(w['hr'], f"/structures/{s['id']}", {'nameEn': ''}).status == 400
    created = post(w['hr'], '/structures', {'code': 'WORKER', 'nameEn': 'Worker', 'nameNe': 'कामदार', 'components': [{'code': 'BASIC'}]})
    assert next(x for x in get(w['hr'], '/structures').body['structures'] if x['id'] == created.body['id'])['name_ne'] == 'कामदार'
    # Another company's structure is not found.
    other = login_as(['hr'], company_id=one("INSERT INTO company (code, name_en) VALUES ('OTHERS', 'Other') RETURNING id")['id'])
    assert patch(other.token, f"/structures/{s['id']}", {'nameEn': 'x'}).status == 404


def loan(w, emi='5000.00', principal='20000.00'):
    r = post(w['hr2'], '/loans', {'employeeId': w['demo']['ram'], 'principal': principal, 'emi': emi, 'startBsYear': 2083, 'startBsMonth': 5})
    assert r.status == 201, r
    return r.body['id']


def test_a_loan_instalment_is_changed_paused_and_closed(w):
    ram = w['demo']['ram']
    lid = loan(w)
    attendance_for(w['demo']['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    # A calculated run recovers this loan: change it after reopening and recalculating, not under the run.
    blocked = patch(w['hr'], f'/loans/{lid}', {'emi': '2000.00'})
    assert blocked.status == 409 and 'calculated but not locked' in blocked.body['error']
    assert post(w['hr'], f'/runs/{run}/cancel', {'reason': 'loan change'}).status == 200
    r = patch(w['hr'], f'/loans/{lid}', {'emi': '3000.00'})
    assert r.status == 200 and r.body['emi'] == '3000.00' and r.body['installments'] == '7'   # 20,000 / 3,000, rounded up
    # Paused: the next run takes no instalment.
    assert patch(w['hr'], f'/loans/{lid}', {'status': 'paused', 'reason': 'hardship'}).body['status'] == 'paused'
    run2 = computed(w, {'periodId': period(w, P5)})
    assert not any(x['code'] == 'LOAN' for x in slip(w, run2, ram)['lines'])
    assert post(w['hr'], f'/runs/{run2}/cancel', {'reason': 'loan paused'}).status == 200
    # Closing with money owed needs a reason; then the loan is closed for good.
    owed = patch(w['hr'], f'/loans/{lid}', {'status': 'closed'})
    assert owed.status == 400 and 'still owed' in owed.body['error']
    assert patch(w['hr'], f'/loans/{lid}', {'status': 'closed', 'reason': 'written off by the board'}).body['status'] == 'closed'
    assert patch(w['hr'], f'/loans/{lid}', {'status': 'active'}).status == 409
    trail = one("SELECT after FROM audit_log WHERE table_name = 'loan' AND action = 'update' ORDER BY id DESC LIMIT 1")['after']
    assert trail['reason'] == 'written off by the board' and trail['remaining'] == '20000.00'
    assert patch(w['hr'], f'/loans/{lid}', {}).status in (400, 409)


def test_nobody_changes_their_own_loan(w, login_as):
    lid = loan(w)
    me = login_as(['hr'], w['demo']['ram'])
    assert patch(me.token, f'/loans/{lid}', {'emi': '1000.00'}).status == 403


def test_a_rejected_declaration_always_says_why(w):
    r = post(w['hr'], f"/declarations/{w['demo']['sita']}/verify", {'fiscalYearStart': 2083, 'decision': 'rejected'})
    assert r.status == 400 and 'reason' in str(r.body).lower()


def test_the_ssf_sheet_carries_the_employer_registration_number(w):
    cid = w['demo']['company_id']
    put_setting(cid, 'company.profile', {**(get_setting(cid, 'company.profile', {}) or {}), 'nameEn': 'Demo', 'ssfEmployerId': 'SSF-123456'})
    attendance_for(w['demo']['sita'], P5[2], P5[3])
    attendance_for(w['demo']['ram'], P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    rows = [r.split(',') for r in get(w['hr'], f'/runs/{run}/ssf-sheet.csv').text.strip().split('\r\n')]
    assert rows[0][-1] == 'employer_ssf_id' and rows[0][3] == 'basic'
    assert all(r[-1] == 'SSF-123456' for r in rows[1:]) and len(rows) > 1


def test_the_payslip_settings_that_did_nothing_are_gone():
    assert parse_setting('payslip.policy', {'language': 'ne', 'numerals': 'devanagari', 'passwordProtect': True}) == {'numerals': 'devanagari'}
