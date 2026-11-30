"""
Payslips after the lock (docs/rigo-parity/07-payroll-processing.md PP-16; empora/payroll/payslip_mail.py): unpublish
with a reason, e-mail only on HR's Send with a sent state, and the printable file of every payslip. No mail leaves the
test: Send only queues notification_outbox rows for the worker, which these tests never run.
"""
from __future__ import annotations

from django.core import mail

from .helpers import attendance_for, execute, get, one, post, rows
from .test_payroll_exceptions import P5, P6, computed, period, regular, w  # noqa: F401  (w is the fixture)


def _outbox(channel='email'):
    return rows("SELECT employee_id::text AS employee_id, to_email, status FROM notification_outbox "
                "WHERE template = 'payslip.emailed' AND channel = %s ORDER BY created_at", [channel])


def test_email_only_on_send_with_a_sent_state(w, login_as):
    demo, hr = w['demo'], w['hr']
    rid = regular(w, P5)
    execute("UPDATE employee SET email = 'sita.sharma@hulas.com.np' WHERE id = %s", [demo['sita']])
    execute('UPDATE employee SET email = NULL WHERE id = %s', [demo['ram']])
    # Locking and publishing never e-mail; the e-mail links to the payslip, so it waits for publishing.
    refused = post(hr, f'/runs/{rid}/payslips/email', {'all': True})
    assert refused.status == 409 and 'publish' in refused.body['error']
    assert post(hr, f'/runs/{rid}/publish').status == 200
    m = get(hr, f'/runs/{rid}/payslips/email').body
    assert m['counts'] == {'sent': 0, 'not_sent': 2, 'failed': 0} and m['locked'] and m['published']
    assert _outbox() == [] and mail.outbox == []
    assert post(hr, f'/runs/{rid}/payslips/email', {}).status == 400

    # E-mail all: one message to each employee with an address, marked Sent; the others stay Not sent with the reason.
    sent = post(hr, f'/runs/{rid}/payslips/email', {'all': True})
    assert sent.status == 200 and sent.body == {'sent': 1, 'notSent': 1}
    assert _outbox() == [{'employee_id': demo['sita'], 'to_email': 'sita.sharma@hulas.com.np', 'status': 'queued'}]
    assert mail.outbox == []
    by = {r['employeeId']: r for r in get(hr, f'/runs/{rid}/payslips/email').body['rows']}
    assert by[demo['sita']]['state'] == 'sent' and by[demo['sita']]['emailedAt']
    assert by[demo['ram']]['state'] == 'not_sent' and by[demo['ram']]['reason'] == 'no e-mail address'
    assert [r['employeeId'] for r in get(hr, f'/runs/{rid}/payslips/email', {'state': 'not_sent'}).body['rows']] == [demo['ram']]

    # A message the worker gave up on shows as Failed, with its error; sending the selection again queues a new one.
    execute("UPDATE notification_outbox SET status = 'failed', last_error = 'mailbox full' "
            "WHERE template = 'payslip.emailed' AND channel = 'email'")
    failed = get(hr, f'/runs/{rid}/payslips/email', {'state': 'failed'}).body
    assert [(r['employeeId'], r['reason']) for r in failed['rows']] == [(demo['sita'], 'mailbox full')]
    assert post(hr, f'/runs/{rid}/payslips/email', {'employeeIds': [demo['sita']]}).body == {'sent': 1, 'notSent': 0}
    assert get(hr, f'/runs/{rid}/payslips/email').body['counts'] == {'sent': 1, 'not_sent': 1, 'failed': 0}

    # The file has one printed payslip per employee of the filter.
    res = get(hr, f'/runs/{rid}/payslips.html')
    assert res.status == 200 and 'attachment' in res.headers['Content-Disposition']
    assert res.text.count('class="slip-page"') == 2
    pid = one('SELECT id FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, demo['sita']])['id']
    single = get(hr, f'/payslips/{pid}/html').text
    assert single.partition('<body>')[2].partition('</body>')[0] in res.text

    # Unpublishing (with a reason) hides the payslips from the employee at once; publishing again notifies them once.
    emp = login_as(['employee'], employee_id=demo['sita'])
    assert len(get(emp.token, '/payslips').body['payslips']) == 1
    assert post(hr, f'/runs/{rid}/unpublish', {'reason': 'no'}).status == 400
    assert post(hr, f'/runs/{rid}/unpublish', {'reason': 'Wrong month on the bank letter'}).body == {'unpublished': 2}
    assert get(emp.token, '/payslips').body['payslips'] == []
    assert next(r for r in get(hr, '/runs').body['runs'] if r['id'] == rid)['state']['payslips'] == 'not_published'
    before = one("SELECT count(*) AS n FROM notification_outbox WHERE template = 'payslip.published' AND channel = 'in_app'")['n']
    assert post(hr, f'/runs/{rid}/publish').status == 200
    after = one("SELECT count(*) AS n FROM notification_outbox WHERE template = 'payslip.published' AND channel = 'in_app'")['n']
    assert after - before == 2
    assert post(hr, f'/runs/{rid}/unpublish', {'reason': 'Wrong month on the bank letter'}).status == 200
    assert post(hr, f'/runs/{rid}/unpublish', {'reason': 'Wrong month on the bank letter'}).status == 409


def test_nothing_is_emailed_for_an_unlocked_run(w):
    regular(w, P5)
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    attendance_for(w['demo']['ram'], P6[2], P6[3])
    rid = computed(w, {'periodId': period(w, P6)})
    res = post(w['hr'], f'/runs/{rid}/payslips/email', {'all': True})
    assert res.status == 409 and 'lock' in res.body['error']
    assert post(w['hr'], f'/runs/{rid}/unpublish', {'reason': 'Not yet locked'}).status == 409
    assert _outbox() == []
