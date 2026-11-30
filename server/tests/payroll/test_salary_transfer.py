"""PR-4 (docs/rigo-parity/09-payroll-reports.md): the Salary Transfer Sheet of a locked run (Rigo's Bank Pay and Cash
Pay) and the bank files made from it, stored encrypted and downloadable again byte for byte."""
from __future__ import annotations

import hashlib

from engines.payroll.numeric import D

from .helpers import execute, get, one, post, rows
from .test_report_placement import w  # noqa: F401  (the fixture: a locked Bhadra 2083 run, both people paid through NMB)


def net_of(run):
    return D(one('SELECT sum(net)::text AS n FROM payslip WHERE run_id = %s', [run])['n'])


def test_bank_pay_lists_every_bank_paid_person_with_rigos_columns(w):  # noqa: F811
    r = get(w['hr'], f"/runs/{w['run']}/transfer")
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns']] == ['SN', 'Name', 'EID', 'Bank', 'Account Number', 'Amount']
    assert [x['sn'] for x in r.body['rows']] == [1, 2]
    assert {x['bank'] for x in r.body['rows']} == {'NMB'}
    # On screen an account shows only its last four digits.
    assert all(x['account'] == '****0012' for x in r.body['rows'])
    assert D(r.body['grandTotal']) == net_of(w['run'])
    assert r.body['banks'] == [{'bank': 'NMB', 'count': 2, 'amount': r.body['grandTotal']}]
    assert r.body['totals']['cash'] == {'count': 0, 'amount': '0.00'}


def test_bank_cash_and_held_add_up_to_the_run_net_pay(w):  # noqa: F811
    demo = w['demo']
    execute('UPDATE employee SET bank_account_enc = NULL, bank_account_last4 = NULL WHERE id = %s', [demo['ram']])
    execute("""INSERT INTO payroll_hold (company_id, employee_id, run_id, amount, reason, status)
               SELECT %s, %s, %s, net, 'documents pending', 'held' FROM payslip WHERE run_id = %s AND employee_id = %s""",
            [demo['company_id'], demo['sita'], w['run'], w['run'], demo['sita']])
    r = get(w['hr'], f"/runs/{w['run']}/transfer").body
    assert r['rows'] == [] and r['totals']['bank']['count'] == 0
    cash = get(w['hr'], f"/runs/{w['run']}/transfer", {'mode': 'cash'}).body
    assert [c['header'] for c in cash['columns']] == ['SN', 'Name', 'EID', 'Amount']
    assert [x['employeeId'] for x in cash['rows']] == [demo['ram']]
    held = get(w['hr'], f"/runs/{w['run']}/transfer", {'mode': 'held'}).body
    assert [x['employeeId'] for x in held['rows']] == [demo['sita']] and held['rows'][0]['reason'] == 'documents pending'
    t = r['totals']
    assert D(t['bank']['amount']) + D(t['cash']['amount']) + D(t['held']['amount']) == net_of(w['run']) == D(t['net'])


def test_the_download_has_full_account_numbers_and_is_audited(w):  # noqa: F811
    csv = get(w['hr'], f"/runs/{w['run']}/transfer", {'format': 'csv', 'bank': 'NMB'})
    assert csv.status == 200 and csv.headers['Content-Type'].startswith('text/csv')
    lines = csv.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0] == 'SN,Name,EID,Bank,Account Number,Amount'
    assert '00123456000112' in csv.text and '00123456000212' in csv.text
    assert lines[-1].split(',')[1] == 'Grand Total'
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'export' AND table_name = 'salary_transfer'")['n'] == 1


def test_a_bank_file_is_stored_encrypted_and_downloads_again_unchanged(w):  # noqa: F811
    made = post(w['hr'], f"/runs/{w['run']}/bank-files", {'bank': 'nmb'})
    assert made.status == 201, made
    f = made.body
    assert f['bank'] == 'NMB' and f['rows'] == 2 and f['filename'].endswith('-bank-nmb.csv')
    again = post(w['hr'], f"/runs/{w['run']}/bank-files", {'bank': 'NMB'})
    assert again.status == 200 and again.body['id'] == f['id'] and again.body['checksum'] == f['checksum']
    first = get(w['hr'], f"/bank-files/{f['id']}")
    second = get(w['hr'], f"/bank-files/{f['id']}")
    assert first.text == second.text
    assert hashlib.sha256(first.raw.content.decode('utf-8').encode('utf-8')).hexdigest() == f['checksum']
    assert '00123456000112' in first.text
    stored = one('SELECT content, content_enc FROM bank_file WHERE id = %s', [f['id']])
    assert stored['content'] is None and b'00123456000112' not in bytes(stored['content_enc'])
    listed = get(w['hr'], f"/runs/{w['run']}/bank-files").body['files']
    assert [x['id'] for x in listed] == [f['id']]
    audits = rows("SELECT action FROM audit_log WHERE table_name = 'bank_file' ORDER BY id")
    assert [a['action'] for a in audits] == ['export', 'export', 'download', 'download']


def test_bank_files_refuse_a_bank_nobody_is_paid_through_and_people_outside_payroll(w, login_as):  # noqa: F811
    assert post(w['hr'], f"/runs/{w['run']}/bank-files", {'bank': 'NABIL'}).status == 409
    assert post(w['hr'], f"/runs/{w['run']}/bank-files", {}).status == 400
    mgr = login_as(['manager']).token
    assert get(mgr, f"/runs/{w['run']}/transfer").status == 403
    assert post(mgr, f"/runs/{w['run']}/bank-files", {'bank': 'NMB'}).status == 403
    assert get(w['hr'], '/bank-files/00000000-0000-7000-8000-0000000000ff').status == 404


def test_the_sheet_takes_the_shared_filters(w):  # noqa: F811
    r = get(w['hr'], f"/runs/{w['run']}/transfer", {'employeeId': w['demo']['ram']}).body
    assert [x['employeeId'] for x in r['rows']] == [w['demo']['ram']]
