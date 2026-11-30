"""
Leave balance entered on the employee record (docs/rigo-parity/01-core-hr-people.md CH-23), as Rigo's Profile › Leave ›
Add Leave Balance: HR adds days to one type and the balance updates; the history shows each entry with its date, days,
note and who made it; with four-eyes on another HR user approves it first; locked pay and a leave year already carried
forward refuse it.
"""
from __future__ import annotations

from empora.core.clock import npt_today
from empora.leave.service import ledger_balance
from empora.leave.year_end import apply_year_end
from tests.support.sql import execute, one
from tests.web.factories import set_safeguards

from .helpers import world  # noqa: F401 (fixture)


def adjust(api, emp, type_id, days, on=None, note='opening balance from Rigo'):
    return api.post('/api/v1/leave/adjust', {'employeeId': emp, 'leaveTypeId': type_id, 'deltaDays': days, 'reason': note,
                                             **({'effectiveDate': on} if on else {})})


def test_hr_enters_a_balance_on_the_record_with_history_four_eyes_and_the_guards(world):
    sita, home = world.demo['sita'], world.t('HOME')
    today = npt_today().isoformat()
    r = adjust(world.hr, sita, home, 4.5)
    assert r.status_code == 201, r.content
    assert ledger_balance(sita, home) == 4.5
    rows = world.hr.get('/api/v1/leave/ledger', {'employeeId': sita, 'leaveTypeId': home}).json()['ledger']
    assert [(x['effective_date'], float(x['delta_days']), x['note'], x['ref_type']) for x in rows] == [
        (today, 4.5, 'opening balance from Rigo', 'hr_adjustment')]
    assert rows[0]['posted_by_name']

    # A year already closed and carried forward (FY 2082/83, to 16 Jul 2026) is never touched.
    execute("INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason) "
            "VALUES (%s, %s, '2026-01-15', 10, 'accrual')", [sita, home])
    apply_year_end(world.company, npt_today(), actor_id=None)
    r = adjust(world.hr, sita, home, 1, on='2026-07-10')
    assert r.status_code == 409 and 'carried forward' in r.json()['error'], r.content
    # Pay already locked refuses it, as leave decisions on locked days are.
    execute("INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, locked_at) "
            "VALUES (%s, '2026-08-04', 1, 'Present', 'h', now())", [sita])
    r = adjust(world.hr, sita, home, 1, on='2026-08-04')
    assert r.status_code == 409 and 'locked' in r.json()['error'], r.content
    assert adjust(world.hr, sita, home, 1, on='2026-08-05').status_code == 201

    # Four-eyes on: the entry waits, nothing changes until another HR user approves.
    set_safeguards(world.company, maker_checker=True)
    hr2 = world.login_as(['hr'])
    before = ledger_balance(sita, home)
    w = adjust(world.hr, sita, home, 2)
    assert w.status_code == 202 and w.json()['pending'] is True, w.content
    assert ledger_balance(sita, home) == before
    inst = one('SELECT workflow_instance_id::text AS i FROM leave_adjustment_request WHERE id = %s', [w.json()['requestId']])['i']
    assert world.hr.post(f'/api/v1/workflow/{inst}/approve', {}).status_code in (403, 409)   # not who entered it
    from tests.leave.helpers import Api
    assert Api(hr2.token).post(f'/api/v1/workflow/{inst}/approve', {}).status_code == 200
    assert ledger_balance(sita, home) == before + 2
    req = one('SELECT status, ledger_id IS NOT NULL AS posted FROM leave_adjustment_request WHERE id = %s', [w.json()['requestId']])
    assert (req['status'], req['posted']) == ('approved', True)
    entered = one("SELECT after FROM audit_log WHERE action = 'adjust' AND table_name = 'leave_ledger' ORDER BY id DESC LIMIT 1")
    assert entered['after']['enteredBy']
