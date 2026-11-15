"""The holiday-work setting (05 §6.1 #4) decides what approved work on a public holiday earns: under "substitute leave"
the approval credits substitute leave at once instead of pay; under "pay" it is approved for payroll; under "employee's
choice" the employee may take substitute leave instead of pay until the period's pay run is calculated. Work on a
weekly off stays overtime in every case."""
from __future__ import annotations

from hajiri.core.settings_store import get_setting, put_setting
from hajiri.db.models import AuditLog, LeaveLedger, LeaveType, NotificationOutbox, OtSlip
from hajiri.leave.services import ledger_balance

from .helpers import slip, sub_type

OT = '/api/v1/ot'


def _holiday_work(world, value):
    put_setting(world.company, 'attendance.policy', {**(get_setting(world.company, 'attendance.policy') or {}), 'holidayWork': value})


def test_substitute_leave_setting_credits_leave_on_approval(world):
    _holiday_work(world, 'substitute_leave')
    ram = world.demo['ram']
    hol = slip(ram, '2026-10-21', 240, 'holiday')
    r = world.hr.post(f'{OT}/slips/{hol}/approve', {})
    assert r.status_code == 200
    assert r.json() == {'ok': True, 'approvedMin': 240, 'substituteLeave': {'days': 0.5, 'expiresOn': '2026-11-11'}}
    s = OtSlip.objects.get(pk=hol)
    assert s.status == 'comp_off' and s.approved_min == 240 and s.comp_off_ledger_id is not None
    assert ledger_balance(ram, sub_type(world.company)) == 0.5
    assert str(LeaveLedger.objects.get(pk=s.comp_off_ledger_id).ref_id) == hol
    a = AuditLog.objects.filter(table_name='ot_slip', row_id=hol, action='approve').latest('id')
    assert a.after == {'approvedMin': 240, 'substituteLeave': {'days': 0.5, 'expires': '2026-11-11'}}
    assert NotificationOutbox.objects.filter(employee_id=ram, template='ot.substitute_leave', channel='in_app').count() == 1
    # Weekly-off and working-day overtime is still approved for payroll, in bulk too.
    off = slip(ram, '2026-10-24', 120, 'weekly_off')
    hol2 = slip(ram, '2026-10-22', 60, 'holiday')
    res = {x['id']: x for x in world.hr.post(f'{OT}/slips/bulk-approve', {'ids': [off, hol2]}).json()['results']}
    assert res[off] == {'id': off, 'approvedMin': 120} and OtSlip.objects.get(pk=off).status == 'approved'
    assert res[hol2]['substituteLeave'] == {'days': 0.13, 'expiresOn': '2026-11-12'}
    assert OtSlip.objects.get(pk=hol2).status == 'comp_off'


def test_pay_setting_approves_holiday_work_for_payroll(world):
    _holiday_work(world, 'pay')
    hol = slip(world.demo['ram'], '2026-10-21', 240, 'holiday')
    r = world.hr.post(f'{OT}/slips/{hol}/approve', {})
    assert r.json() == {'ok': True, 'approvedMin': 240}
    assert OtSlip.objects.get(pk=hol).status == 'approved'
    assert ledger_balance(world.demo['ram'], sub_type(world.company)) == 0
    # Only under "employee's choice" may the employee swap it for leave.
    no = world.ram.post(f'{OT}/slips/{hol}/substitute-leave')
    assert no.status_code == 409 and 'nothing to choose' in no.json()['error']


def test_employee_choice_lets_the_employee_take_leave_instead_of_pay(world):
    _holiday_work(world, 'employee_choice')
    ram = world.demo['ram']
    hol = slip(ram, '2026-10-21', 240, 'holiday')
    off = slip(ram, '2026-10-24', 120, 'weekly_off')
    # Before approval there is nothing to swap; approval itself is for payroll.
    early = world.ram.post(f'{OT}/slips/{hol}/substitute-leave')
    assert early.status_code == 409 and 'this one is detected' in early.json()['error']
    assert world.hr.post(f'{OT}/slips/{hol}/approve', {}).json() == {'ok': True, 'approvedMin': 240}
    assert world.hr.post(f'{OT}/slips/{off}/approve', {}).status_code == 200
    # Only one's own slip, and only holiday work.
    assert world.sita.post(f'{OT}/slips/{hol}/substitute-leave').status_code == 404
    w = world.ram.post(f'{OT}/slips/{off}/substitute-leave')
    assert w.status_code == 409 and w.json()['error'] == 'Only work on a public holiday can be taken as substitute leave.'

    r = world.ram.post(f'{OT}/slips/{hol}/substitute-leave')
    assert r.status_code == 200 and r.json() == {'ok': True, 'days': 0.5, 'expiresOn': '2026-11-11'}
    s = OtSlip.objects.get(pk=hol)
    assert s.status == 'comp_off' and s.reviewed_by_id is not None       # the manager's approval stays recorded
    assert ledger_balance(ram, sub_type(world.company)) == 0.5
    a = AuditLog.objects.filter(table_name='ot_slip', row_id=hol, action='comp_off').latest('id')
    assert a.after == {'days': 0.5, 'expires': '2026-11-11', 'choice': 'employee'}
    assert world.ram.post(f'{OT}/slips/{hol}/substitute-leave').status_code == 409          # once only


def test_a_missing_substitute_leave_type_is_explained(world):
    _holiday_work(world, 'substitute_leave')
    LeaveType.objects.filter(company_id=world.company, code='SUBSTITUTE').update(code='SUBST_OLD')
    hol = slip(world.demo['ram'], '2026-10-21', 240, 'holiday')
    r = world.hr.post(f'{OT}/slips/{hol}/approve', {})
    assert r.status_code == 409 and 'no Substitute leave type (code SUBSTITUTE)' in r.json()['error']
    assert OtSlip.objects.get(pk=hol).status == 'detected'
