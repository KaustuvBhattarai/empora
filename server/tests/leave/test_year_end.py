"""Leave year-end and accrual corrections (05 §1.2 #12, §6.1 #2, #8): carry-forward, max balance, expiry_days and the
leave-year setting applied by an idempotent, audited job with a dry run first; worked-days accrual trued up when the
attendance of an accrued month changes."""
from __future__ import annotations

from datetime import date, timedelta

from engines.bs_calendar import BsDate, ad_to_bs, bs_to_ad

from empora.core.settings_store import get_setting, put_setting
from empora.db.models import AuditLog, Employee, LeaveLedger, LeaveType
from empora.leave.accrual import run_monthly_accrual
from empora.leave.service import ledger_balance
from empora.leave.year_end import apply_year_end, expire_carried_leave, preview_year_end, year_end_of
from tests.support.sql import execute

from .helpers import attendance

FY_END = date(2026, 7, 16)          # last day of FY 2082/83 (Ashadh end); 1 Shrawan 2083 is 2026-07-17
AS_OF = '2026-08-01'


def post(emp, type_id, days, on, reason='adjustment'):
    LeaveLedger.objects.create(employee_id=emp, leave_type_id=type_id, effective_date=on, delta_days=days, reason=reason)


def test_dry_run_then_apply_once_with_carry_cap_lapse_and_audit(world):
    sita, cid = world.demo['sita'], world.company
    LeaveType.objects.filter(pk=world.t('SICK')).update(expiry_days=30)
    post(sita, world.t('CASUAL'), 6, '2025-07-17', 'allocation')
    post(sita, world.t('CASUAL'), -2, '2026-03-01', 'usage')
    post(sita, world.t('HOME'), 50, '2026-01-15', 'accrual')
    post(sita, world.t('SICK'), 50, '2026-02-01', 'accrual')
    post(sita, world.t('SICK'), 3, '2026-07-20', 'accrual')        # next year's: not part of this year end

    dry = world.hr.get('/api/v1/leave/year-end', {'asOf': AS_OF}).json()
    rows = {r['code']: r for r in dry['rows'] if r['employeeId'] == sita}
    assert set(rows) == {'CASUAL', 'HOME', 'SICK'}
    assert (rows['CASUAL']['balance'], rows['CASUAL']['carried'], rows['CASUAL']['lapsed']) == (4, 0, 4)
    assert (rows['HOME']['carried'], rows['HOME']['lapsed'], rows['HOME']['carriedExpiresOn']) == (50, 0, None)
    # Sick leave is encashable with no year-end cap: what does not carry forward is paid out (LV-3), not lost.
    assert (rows['SICK']['carried'], rows['SICK']['encashed'], rows['SICK']['lapsed'], rows['SICK']['overCap']) == (45, 5, 0, False)
    assert rows['SICK']['carriedExpiresOn'] == '2026-08-16' and rows['SICK']['yearEnd'] == FY_END.isoformat()
    summary = {k: v for k, v in dry['summary'].items() if k != 'byType'}
    assert summary == {'mode': 'fiscal', 'employees': 1, 'carriedDays': 95, 'encashedDays': 5, 'lapsedDays': 4, 'pending': 3,
                       'applied': 0}
    assert not LeaveLedger.objects.filter(note__startswith='year_end:').exists()     # a dry run posts nothing

    # Only the attendance area may run it.
    assert world.sita.get('/api/v1/leave/year-end', {'asOf': AS_OF}).status_code == 403
    assert world.sita.post('/api/v1/leave/year-end', {'asOf': AS_OF}).status_code == 403
    assert world.hr.post('/api/v1/leave/year-end', {'asOf': '2099-01-01'}).status_code == 400

    done = world.hr.post('/api/v1/leave/year-end', {'asOf': AS_OF}).json()
    assert done['postings'] == 6 and done['summary']['carriedDays'] == 95
    assert ledger_balance(sita, world.t('CASUAL')) == 0
    assert ledger_balance(sita, world.t('HOME')) == 50
    assert ledger_balance(sita, world.t('SICK')) == 48
    assert ledger_balance(sita, world.t('SICK'), as_of=FY_END.isoformat()) == 0      # closed on the last day
    carried_in = LeaveLedger.objects.get(employee_id=sita, leave_type_id=world.t('SICK'), reason='carry_forward',
                                         delta_days__gt=0)
    assert carried_in.effective_date == FY_END + timedelta(days=1) and carried_in.expires_on == date(2026, 8, 16)
    a = AuditLog.objects.filter(table_name='leave_ledger', action='year_end').latest('id')
    assert a.after['postings'] == 6 and a.after['mode'] == 'fiscal'

    # Applying again posts nothing; the dry run shows everything applied.
    assert world.hr.post('/api/v1/leave/year-end', {'asOf': AS_OF}).json()['postings'] == 0
    again = world.hr.get('/api/v1/leave/year-end', {'asOf': AS_OF}).json()
    assert all(r['applied'] for r in again['rows']) and again['summary']['pending'] == 0

    # Carried days not used by their expiry lapse; leave taken since the carry-in uses them first.
    post(sita, world.t('SICK'), -10, '2026-07-25', 'usage')
    assert expire_carried_leave(cid, date(2026, 8, 10)) == 0        # not expired yet
    assert expire_carried_leave(cid, date(2026, 8, 20)) == 1
    assert ledger_balance(sita, world.t('SICK')) == 3                # 45 - 10 used - 35 lapsed + next year's 3
    assert expire_carried_leave(cid, date(2026, 8, 25)) == 0


def test_anniversary_leave_year(world):
    cid, ram = world.company, world.demo['ram']
    put_setting(cid, 'leave.policy', {**(get_setting(cid, 'leave.policy') or {}), 'leaveYear': 'anniversary'})
    join = bs_to_ad(BsDate(2080, 5, 10))
    Employee.objects.filter(pk=ram).update(join_date=join)
    as_of = date(2026, 11, 15)
    anniversary = date.fromisoformat(bs_to_ad(BsDate(ad_to_bs(as_of).year, 5, 10)))
    assert year_end_of('anniversary', join, as_of) == anniversary - timedelta(days=1)
    assert year_end_of('anniversary', join, anniversary - timedelta(days=1)) == date.fromisoformat(
        bs_to_ad(BsDate(ad_to_bs(as_of).year - 1, 5, 10))) - timedelta(days=1)
    assert year_end_of('anniversary', as_of.isoformat(), as_of) is None              # first year not over
    assert year_end_of('anniversary', None, as_of) == year_end_of('fiscal', None, as_of)
    post(ram, world.t('CASUAL'), 2, anniversary - timedelta(days=40), 'allocation')
    dry = preview_year_end(cid, as_of)
    row = next(r for r in dry['rows'] if r['employeeId'] == ram)
    assert dry['summary']['mode'] == 'anniversary' and row['yearEnd'] == (anniversary - timedelta(days=1)).isoformat()
    assert apply_year_end(cid, as_of)['postings'] == 1 and ledger_balance(ram, world.t('CASUAL')) == 0


def test_worked_days_accrual_is_trued_up_when_attendance_changes(world):
    sita, cid = world.demo['sita'], world.company
    home = world.t('HOME')
    days = [(date(2026, 7, 17) + timedelta(days=i)).isoformat() for i in range(30)]   # Shrawan 2083
    for d in days[:10]:
        attendance(sita, d)
    run_monthly_accrual(cid, 2083, 4)
    rows = LeaveLedger.objects.filter(employee_id=sita, leave_type_id=home)
    assert [(r.reason, float(r.delta_days)) for r in rows] == [('accrual', 0.5)]
    # Ten more days worked are found later (a correction, late punches): the month is trued up once.
    for d in days[10:20]:
        attendance(sita, d)
    run_monthly_accrual(cid, 2083, 4)
    run_monthly_accrual(cid, 2083, 4)
    assert sorted((r.reason, float(r.delta_days), r.note.rsplit(':', 1)[-1]) for r in rows.filter(reason='adjustment')) == \
        [('adjustment', 0.5, '1')]
    # A day turns out to be an absence (a new attendance version): the true-up goes the other way.
    execute("INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash) VALUES (%s, %s, 2, 'Absent', 'h2')",
            [sita, days[0]])
    run_monthly_accrual(cid, 2083, 4)
    assert ledger_balance(sita, home) == 0.95
    assert rows.filter(reason='adjustment').count() == 2
