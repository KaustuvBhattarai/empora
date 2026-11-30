"""PP-26 (docs/rigo-parity/07-payroll-processing.md): bank transfer history (Rigo's Fund Transfer History), the bank
files made from locked runs as transfer batches with their status."""
from __future__ import annotations

from engines.payroll.numeric import D

from .helpers import execute, get, one, patch, post
from .test_report_placement import w  # noqa: F401  (the fixture: a locked Bhadra 2083 run, both people paid through NMB)


def test_each_batch_has_its_amount_maker_and_status(w):  # noqa: F811
    hr, run = w['hr'], w['run']
    # Ram moves to another bank: two batches for the run.
    execute("UPDATE employee SET bank_code = 'NABIL' WHERE id = %s", [w['demo']['ram']])
    for bank in ('NMB', 'NABIL'):
        assert post(hr, f'/runs/{run}/bank-files', {'bank': bank}).status == 201
    r = get(hr, '/bank-files')
    assert r.status == 200, r
    files = r.body['files']
    assert {f['bank'] for f in files} == {'NMB', 'NABIL'}
    # The batches add up to the run's net pay for the people paid by bank (nobody is held or paid in cash here).
    net = D(one('SELECT sum(net)::text AS n FROM payslip WHERE run_id = %s', [run])['n'])
    assert sum(D(f['amount']) for f in files) == net
    nmb = next(f for f in files if f['bank'] == 'NMB')
    assert (nmb['category'], nmb['categoryLabel'], nmb['type'], nmb['rows']) == ('salary', 'Monthly salary', 'Single', 1)
    assert nmb['run'] == 'Monthly salary, Bhadra 2083' and nmb['createdBy'] and nmb['createdAt']
    assert (nmb['status'], nmb['statusLabel'], nmb['statusBy']) == ('processing', 'Processing', None)
    # HR records the bank's answer; a failed or partial transfer says what happened.
    bad = patch(hr, f"/bank-files/{nmb['id']}", {'status': 'partial'})
    assert bad.status == 400 and 'what the bank reported' in bad.text
    ok = patch(hr, f"/bank-files/{nmb['id']}", {'status': 'partial', 'note': 'One account was closed'})
    assert ok.status == 200, ok
    f = ok.body['file']
    assert (f['status'], f['statusLabel'], f['statusNote']) == ('partial', 'Partial Transfer', 'One account was closed')
    assert f['statusBy'] and f['statusAt']
    assert patch(hr, f"/bank-files/{nmb['id']}", {'status': 'partial', 'note': 'One account was closed'}).status == 409
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'bank_file' AND action = 'update'")['n'] == 1
    # The filters: status, category, dates made.
    assert [x['id'] for x in get(hr, '/bank-files', {'status': 'partial'}).body['files']] == [nmb['id']]
    assert get(hr, '/bank-files', {'category': 'expense'}).body['files'] == []
    assert len(get(hr, '/bank-files', {'from': '2026-01-01'}).body['files']) == 2
    assert get(hr, '/bank-files', {'to': '2020-01-01'}).body['files'] == []
    assert get(hr, '/bank-files', {'status': 'lost'}).status == 400
