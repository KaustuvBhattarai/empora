"""PP-26 (docs/rigo-parity/07-payroll-processing.md): expense claim bank batches (Rigo's Fund Transfer History, category
Expense claim). Approved claims waiting to be paid go into one bank's file, one row per person; making it pays them
outside payroll, so no pay run pays them again."""
from __future__ import annotations

import hashlib

from empora.db.models import ExpenseClaim, ExpensePayout

from .helpers import attendance_for, execute, get, one, post
from .test_payroll_exceptions import P6, period
from .test_report_placement import w  # noqa: F401  (the fixture: a locked Bhadra 2083 run, both people paid through NMB)


def _claim(demo, emp, amount, title='Taxi'):
    c = ExpenseClaim.objects.create(company_id=demo['company_id'], employee_id=emp, title=title, status='approved',
                                    total_claimed=amount, total_approved=amount, payment_method='payroll', decision_note='ok')
    p = ExpensePayout.objects.create(company_id=demo['company_id'], employee_id=emp, source_type='expense_claim', source_id=c.id,
                                     component_code='EXP_REIMB', amount=amount, note=f'claim {title}')
    return str(c.id), str(p.id)


def _exp_line(run, emp):
    r = one("""SELECT sum(l.amount)::text AS a FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
               WHERE p.run_id = %s AND p.employee_id = %s AND l.component_code = 'EXP_REIMB'""", [run, emp])
    return r['a']


def test_a_bank_file_pays_the_waiting_claims_of_one_bank_outside_payroll(w, login_as):  # noqa: F811
    demo, hr = w['demo'], w['hr']
    sita, ram = demo['sita'], demo['ram']
    a, _ = _claim(demo, sita, '1500.50')
    b, _ = _claim(demo, sita, '2000.00', 'Hotel')
    _claim(demo, ram, '800.00')
    execute("UPDATE employee SET bank_code = 'NABIL' WHERE id = %s", [ram])
    # A claim the next pay run already holds is paid by that run.
    run6 = post(hr, '/runs', {'periodId': period(w, P6)}).body['id']
    _, held_payout = _claim(demo, sita, '300.00', 'Meal')
    ExpensePayout.objects.filter(pk=held_payout).update(payroll_run_id=run6)

    r = get(hr, '/expense-transfer')
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns']] == ['SN', 'Name', 'EID', 'Bank', 'Account Number', 'Claims', 'Amount']
    assert r.body['banks'] == [{'bank': 'NABIL', 'count': 1, 'amount': '800.00'}, {'bank': 'NMB', 'count': 1, 'amount': '3500.50'}]
    s = next(x for x in r.body['rows'] if x['employeeId'] == sita)
    assert (s['claims'], s['amount'], s['account']) == (2, '3500.50', '****0012')
    assert (r.body['total'], r.body['cash'], r.body['own']) == ('4300.50', {'count': 0, 'amount': '0.00'}, 0)
    # Ram's own claims are left for another HR user.
    assert get(login_as(['hr'], employee_id=ram).token, '/expense-transfer').body['own'] == 1

    made = post(hr, '/expense-bank-files', {'bank': 'nmb'})
    assert made.status == 201, made
    f = made.body
    assert (f['bank'], f['rows'], f['claims'], f['amount']) == ('NMB', 1, 2, '3500.50')
    # The file is stored encrypted and downloads again byte for byte, with the full account number.
    dl = get(hr, f"/bank-files/{f['id']}")
    assert dl.status == 200 and hashlib.sha256(dl.text.encode('utf-8')).hexdigest() == f['checksum']
    assert '3500.50' in dl.text and 'Grand Total' in dl.text and '****' not in dl.text
    assert one('SELECT content FROM bank_file WHERE id = %s', [f['id']])['content'] is None
    # Paid outside payroll: the claims are paid, the payouts keep the batch.
    for c in (a, b):
        claim = ExpenseClaim.objects.get(pk=c)
        assert (claim.status, claim.payment_method) == ('paid', 'cash') and f['filename'] in claim.decision_note
    paid = ExpensePayout.objects.filter(source_id__in=[a, b]).values_list('status', 'bank_file_id')
    assert {(st, str(bf)) for st, bf in paid} == {('cash', f['id'])}
    assert ExpensePayout.objects.get(pk=held_payout).status == 'pending'
    # Nothing more to pay through NMB.
    again = post(hr, '/expense-bank-files', {'bank': 'NMB'})
    assert again.status == 409 and 'NMB' in again.body['error']
    # The history shows the batch as an expense claim batch, outside payroll.
    [h] = get(hr, '/bank-files', {'category': 'expense'}).body['files']
    assert (h['categoryLabel'], h['type'], h['run'], h['rows'], h['amount']) == ('Expense claim', 'Single', 'Outside payroll', 1, '3500.50')
    assert h['createdBy'] and h['status'] == 'processing'
    assert get(hr, '/bank-files', {'category': 'salary'}).body['files'] == []

    # The next pay run pays what is still waiting (Ram's claim, Sita's held one) and not the claims the file paid.
    for emp in (sita, ram):
        attendance_for(emp, P6[2], P6[3])
    assert post(hr, f'/runs/{run6}/compute').status == 200
    assert (_exp_line(run6, sita), _exp_line(run6, ram)) == ('300.00', '800.00')


def test_another_company_never_sees_or_downloads_an_expense_batch(w, login_as):  # noqa: F811
    demo, hr = w['demo'], w['hr']
    _claim(demo, demo['sita'], '1200.00')
    f = post(hr, '/expense-bank-files', {'bank': 'NMB'}).body
    other = login_as(['hr'], company_id=one("INSERT INTO company (code, name_en) VALUES ('OTHERX', 'Other') RETURNING id")['id']).token
    assert get(other, '/bank-files').body['files'] == []
    assert get(other, f"/bank-files/{f['id']}").status == 404
    assert get(other, '/expense-transfer').body['rows'] == []
    # Only payroll roles make a batch.
    assert post(login_as(['employee'], employee_id=demo['ram']).token, '/expense-bank-files', {'bank': 'NMB'}).status in (401, 403)
