"""Year-end carry-forward and encashment (LV-3), as RigoHR does it at HKU: at the leave year end each balance is carried
up to the carry cap, the next part is paid out up to the year-end encashment cap (through the pay run), and the rest
lapses. Annual leave caps 90 carried / 20 paid / 90 on leaving; sick leave 45 / 45 / 45. The dry run shows it; HR
applies it once; the paid days wait as pending lines for a pay run."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from empora.db.models import AuditLog, Employee, LeaveEncashment, LeaveLedger, LeaveType
from empora.leave.service import ledger_balance
from empora.leave.year_end import split_balance

from .helpers import world  # noqa: F401 (fixture)

FY_END = date(2026, 7, 16)          # last day of FY 2082/83
AS_OF = '2026-08-01'
L = '/api/v1/leave'
AL = {'encashable': True, 'carry_forward': True, 'max_balance': None, 'carry_forward_cap': 90, 'year_end_encash_cap': 20,
      'separation_encash_cap': 90, 'year_end_order': 'carry_first'}
SL = {**AL, 'carry_forward_cap': 45, 'year_end_encash_cap': 45, 'separation_encash_cap': 45}


def D(x):
    return Decimal(str(x))


@pytest.mark.parametrize('t, balance, expected', [
    (AL, 100, (90, 10, 0)),
    (AL, 90, (90, 0, 0)),                  # exactly the carry cap: nothing paid
    (AL, 90.5, (90, 0.5, 0)),
    (AL, 110, (90, 20, 0)),                # exactly both caps
    (AL, 110.5, (90, 20, 0.5)),            # half a day above both: lapses
    (AL, 10.5, (10.5, 0, 0)),
    (AL, 0, (0, 0, 0)),
    (AL, -3, (0, 0, 0)),                   # a negative balance is left as it is
    (SL, 50, (45, 5, 0)),
    (SL, 100, (45, 45, 10)),
    ({**AL, 'year_end_order': 'encash_first'}, 100, (80, 20, 0)),
    ({**AL, 'year_end_order': 'encash_first'}, 15.5, (0, 15.5, 0)),
    ({**AL, 'encashable': False}, 100, (90, 0, 10)),
    ({**AL, 'year_end_encash_cap': 0}, 100, (90, 0, 10)),       # a cap of 0: never paid at year end
    ({**AL, 'year_end_encash_cap': None}, 150, (90, 60, 0)),    # no cap: everything above the carry cap is paid
    ({**AL, 'carry_forward': False}, 30, (0, 20, 10)),
    ({**AL, 'carry_forward_cap': None, 'max_balance': 60}, 70, (60, 10, 0)),   # the carry cap falls back to max balance
])
def test_split_of_a_balance_at_the_year_end(t, balance, expected):
    assert split_balance(balance, t) == tuple(D(x) for x in expected)


def _caps(w, code, caps):
    LeaveType.objects.filter(pk=w.t(code)).update(**{k: v for k, v in caps.items()})


def post(emp, type_id, days, on, reason='adjustment'):
    LeaveLedger.objects.create(employee_id=emp, leave_type_id=type_id, effective_date=on, delta_days=days, reason=reason)


def test_hku_caps_dry_run_then_apply_once_with_pending_lines(world):
    w = world
    sita, ram = w.demo['sita'], w.demo['ram']
    _caps(w, 'HOME', AL)
    _caps(w, 'SICK', {**SL, 'expiry_days': None})
    post(sita, w.t('HOME'), D('111'), '2025-08-01', 'accrual')
    post(sita, w.t('HOME'), D('-0.5'), '2026-03-02', 'usage')                 # a half day: 110.5 at the year end
    post(sita, w.t('SICK'), 50, '2026-02-01', 'accrual')
    post(ram, w.t('HOME'), -3, '2026-05-01', 'usage')                          # negative: untouched, runs on
    post(ram, w.t('SICK'), 45, '2026-02-01', 'accrual')                        # exactly at the cap

    dry = w.hr.get(f'{L}/year-end', {'asOf': AS_OF}).json()
    rows = {(r['empCode'], r['code']): r for r in dry['rows']}
    home = rows[('E001', 'HOME')]
    assert (home['balance'], home['carried'], home['encashed'], home['lapsed'], home['overCap']) == (110.5, 90, 20, 0.5, True)
    assert (home['carryCap'], home['encashCap'], home['order'], home['encashmentStatus']) == (90, 20, 'carry_first', None)
    sick = rows[('E001', 'SICK')]
    assert (sick['carried'], sick['encashed'], sick['lapsed']) == (45, 5, 0)
    ram_code = Employee.objects.get(pk=ram).emp_code
    assert (ram_code, 'HOME') not in rows
    assert (rows[(ram_code, 'SICK')]['carried'], rows[(ram_code, 'SICK')]['encashed']) == (45, 0)
    by_type = {x['code']: x for x in dry['summary']['byType']}
    assert (by_type['HOME']['encashed'], by_type['SICK']['encashed'], by_type['SICK']['employees']) == (20, 5, 2)
    assert dry['summary']['encashedDays'] == 25
    assert not LeaveEncashment.objects.exists()                               # the dry run posts nothing

    done = w.hr.post(f'{L}/year-end', {'asOf': AS_OF}).json()
    assert done['summary']['encashedDays'] == 25
    lines = {(str(x.employee_id), str(x.leave_type_id)): x for x in LeaveEncashment.objects.all()}
    assert set(lines) == {(sita, w.t('HOME')), (sita, w.t('SICK'))}
    h = lines[(sita, w.t('HOME'))]
    assert (h.status, h.days, h.balance, h.year_end, h.kind, h.pay_run_id) == ('pending', D('20.000'), D('110.500'), FY_END,
                                                                               'year_end', None)
    assert h.ledger.delta_days == D('-20.000') and h.ledger.effective_date == FY_END and h.ledger.reason == 'encashment'
    assert ledger_balance(sita, w.t('HOME'), as_of=FY_END.isoformat()) == 0
    assert ledger_balance(sita, w.t('HOME')) == 90
    assert ledger_balance(sita, w.t('SICK')) == 45
    assert ledger_balance(ram, w.t('HOME')) == -3
    a = AuditLog.objects.filter(table_name='leave_ledger', action='year_end').latest('id')
    assert a.after['encashedDays'] == 25

    # Twice: nothing more is posted or paid.
    assert w.hr.post(f'{L}/year-end', {'asOf': AS_OF}).json()['postings'] == 0
    assert LeaveEncashment.objects.count() == 2
    again = {(r['empCode'], r['code']): r for r in w.hr.get(f'{L}/year-end', {'asOf': AS_OF}).json()['rows']}
    assert again[('E001', 'HOME')]['applied'] and again[('E001', 'HOME')]['encashmentStatus'] == 'pending'

    # HR sees the waiting lines; employees do not.
    listed = w.hr.get(f'{L}/encashments').json()
    assert listed['days'] == '25.000' and len(listed['lines']) == 2
    assert {ln['code'] for ln in listed['lines']} == {'HOME', 'SICK'}
    assert w.sita.get(f'{L}/encashments').status_code == 403
    assert w.hr.get(f'{L}/encashments', {'status': 'paid'}).json()['lines'] == []


def test_cancelling_a_pending_line_gives_the_days_back(world):
    w = world
    sita = w.demo['sita']
    _caps(w, 'HOME', AL)
    post(sita, w.t('HOME'), 100, '2025-08-01', 'accrual')
    w.hr.post(f'{L}/year-end', {'asOf': AS_OF})
    line = LeaveEncashment.objects.get()
    assert ledger_balance(sita, w.t('HOME')) == 90
    assert w.hr.post(f'{L}/encashments/{line.pk}/cancel', {'reason': 'x'}).status_code == 400
    r = w.hr.post(f'{L}/encashments/{line.pk}/cancel', {'reason': 'Employee asked to keep the days'})
    assert r.status_code == 200, r.content[:300]
    line.refresh_from_db()
    assert (line.status, line.cancel_reason) == ('cancelled', 'Employee asked to keep the days')
    assert ledger_balance(sita, w.t('HOME')) == 100
    back = LeaveLedger.objects.filter(ref_type='year_end', ref_id=line.pk).get()
    assert (back.delta_days, back.effective_date) == (D('10.000'), FY_END)
    assert w.hr.post(f'{L}/encashments/{line.pk}/cancel', {'reason': 'again please'}).status_code == 409
    # The year end stays applied: applying again posts nothing and pays nothing.
    assert w.hr.post(f'{L}/year-end', {'asOf': AS_OF}).json()['postings'] == 0
    assert LeaveEncashment.objects.count() == 1
    assert AuditLog.objects.filter(table_name='leave_encashment', action='cancel').count() == 1


def test_joiners_and_leavers(world):
    w = world
    sita, ram = w.demo['sita'], w.demo['ram']
    _caps(w, 'HOME', AL)
    # Ram joined mid-year: his own balance is split as anyone's. Sita leaves on the year end: settled on leaving.
    Employee.objects.filter(pk=ram).update(join_date=date(2026, 1, 10))
    Employee.objects.filter(pk=sita).update(exit_date=FY_END)
    post(ram, w.t('HOME'), D('95.5'), '2026-07-01', 'accrual')
    post(sita, w.t('HOME'), 120, '2025-08-01', 'accrual')
    rows = w.hr.get(f'{L}/year-end', {'asOf': AS_OF}).json()['rows']
    assert [(r['employeeId'], r['carried'], r['encashed']) for r in rows if r['code'] == 'HOME'] == [(ram, 90, 5.5)]
    # Someone who joined after the year end has no year end yet.
    Employee.objects.filter(pk=ram).update(join_date=FY_END + timedelta(days=3))
    assert [r for r in w.hr.get(f'{L}/year-end', {'asOf': AS_OF}).json()['rows'] if r['employeeId'] == ram] == []
    w.hr.post(f'{L}/year-end', {'asOf': AS_OF})
    assert not LeaveEncashment.objects.exists()
