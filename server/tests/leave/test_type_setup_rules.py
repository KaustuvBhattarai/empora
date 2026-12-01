"""
LV-4 leave type setup (disable and enable, short name, statutory floor instead of a lock) and LV-8 request rules per
type (days ahead and back, minimum days, reason, who may request, eligible types).
"""
from __future__ import annotations

from datetime import date, timedelta

from empora.core.clock import npt_today
from empora.leave import accrual
from tests.support.sql import one

L = '/api/v1/leave'


def _make(w, code='STUDY', **extra):
    body = {'code': code, 'nameEn': 'Study leave', 'paid': False, 'accrualBasis': 'none', 'accrualDays': 0, 'carryForward': False,
            'encashable': False, 'allowHalfDay': True, 'minServiceDays': 0, 'negativeBalanceLimit': 0, 'genderScope': 'all',
            'sandwichRule': False, 'clubWithId': None, **extra}
    r = w.hr.post(f'{L}/types', body)
    assert r.status_code == 201, r.json()
    return r.json()['id']


def _workday(offset: int) -> str:
    """The first working day (not Saturday, Hulas's weekly off) on or after today + offset."""
    d = npt_today() + timedelta(days=offset)
    while d.weekday() == 5:
        d += timedelta(days=1)
    return d.isoformat()


def _gap(iso: str) -> int:
    return (date.fromisoformat(iso) - npt_today()).days


def _ask(api, type_id, day, **extra):
    return api.post(f'{L}/requests', {'leaveTypeId': type_id, 'from': day, 'to': day, 'reason': 'needed', **extra})


# ---------------------------------------------------------------- LV-8 window, minimum, reason

def test_days_ahead_are_limited_per_type_and_hr_can_assign_outside_the_window(world):
    day = _workday(40)
    gap = _gap(day)
    tid = _make(world, maxDaysAhead=gap - 1)
    refused = _ask(world.sita, tid, day)
    assert refused.status_code == 400 and f'at most {gap - 1} day(s) ahead' in refused.json()['error']
    assert world.hr.patch(f'{L}/types/{tid}', {'maxDaysAhead': gap}).status_code == 200
    assert _ask(world.sita, tid, day).status_code == 201
    # HR assigning is outside the window
    other = _workday(60)
    assert world.hr.patch(f'{L}/types/{tid}', {'maxDaysAhead': 1}).status_code == 200
    assert _ask(world.hr, tid, other, employeeId=world.demo['ram']).status_code == 201


def test_days_back_are_limited_per_type(world):
    day = _workday(-20)
    back = -_gap(day)
    tid = _make(world, maxDaysBack=back - 1)
    assert 'day(s) back' in _ask(world.sita, tid, day).json()['error']
    assert world.hr.patch(f'{L}/types/{tid}', {'maxDaysBack': back}).status_code == 200
    assert _ask(world.sita, tid, day).status_code == 201


def test_no_limit_by_default(world):
    tid = _make(world)
    assert _ask(world.sita, tid, _workday(200)).status_code == 201


def test_a_reason_is_required_where_the_type_says_so(world):
    tid = _make(world, reasonRequired=True)
    day = _workday(3)
    blank = world.sita.post(f'{L}/requests', {'leaveTypeId': tid, 'from': day, 'to': day, 'reason': '  '})
    assert blank.status_code == 400 and 'reason is required' in blank.json()['error']
    assert _ask(world.sita, tid, day).status_code == 201
    free = _make(world, 'FREE')
    assert world.sita.post(f'{L}/requests', {'leaveTypeId': free, 'from': _workday(10), 'to': _workday(10)}).status_code == 201


def test_minimum_days_per_request_ignores_half_days(world):
    tid = _make(world, minDays=2)
    day = _workday(5)
    refused = _ask(world.sita, tid, day)
    assert refused.status_code == 400 and 'at least 2 day(s)' in refused.json()['error']
    assert _ask(world.sita, tid, day, halfDay='first_half').status_code == 201


# ---------------------------------------------------------------- LV-8 who can have the type

def test_a_man_is_not_offered_maternity_and_gender_still_blocks_the_request(world):
    ram = world.ram.get(f"{L}/eligible-types", {'employeeId': world.demo['ram']}).json()['types']
    sita = world.sita.get(f"{L}/eligible-types").json()['types']
    assert 'MATERNITY' not in {t['code'] for t in ram} and 'PATERNITY' in {t['code'] for t in ram}
    assert 'MATERNITY' in {t['code'] for t in sita} and 'PATERNITY' not in {t['code'] for t in sita}
    r = _ask(world.hr, world.t('MATERNITY'), _workday(5), employeeId=world.demo['ram'])
    assert r.status_code == 400 and 'not available' in r.json()['error']


def test_a_type_employees_cannot_request_is_missing_for_them_but_hr_can_assign_it(world):
    tid = _make(world, employeesCanRequest=False)
    mine = {t['id'] for t in world.sita.get(f'{L}/eligible-types').json()['types']}
    assert tid not in mine
    refused = _ask(world.sita, tid, _workday(5))
    assert refused.status_code == 400 and 'assigned by HR' in refused.json()['error']
    for_hr = {t['id'] for t in world.hr.get(f'{L}/eligible-types', {'employeeId': world.demo['sita']}).json()['types']}
    assert tid in for_hr
    assert _ask(world.hr, tid, _workday(5), employeeId=world.demo['sita']).status_code == 201


def test_applies_to_worker_categories(world):
    from empora.db.models import EmployeeAssignment, WorkerCategory
    cat = WorkerCategory.objects.create(company_id=world.company, code='CON', name_en='Contract')
    other = WorkerCategory.objects.create(company_id=world.company, code='PER', name_en='Permanent')
    EmployeeAssignment.objects.filter(employee_id=world.demo['sita']).update(worker_category=cat)
    tid = _make(world, appliesToCategories=[str(other.pk)])
    assert tid not in {t['id'] for t in world.sita.get(f'{L}/eligible-types').json()['types']}
    assert 'employment status' in _ask(world.sita, tid, _workday(5)).json()['error']
    assert world.hr.patch(f'{L}/types/{tid}', {'appliesToCategories': [str(cat.pk)]}).status_code == 200
    assert tid in {t['id'] for t in world.sita.get(f'{L}/eligible-types').json()['types']}


# ---------------------------------------------------------------- LV-4 disable, short name, statutory floor

def test_a_disabled_type_is_hidden_cannot_be_applied_for_and_gets_no_allocation(world):
    casual = world.t('CASUAL')
    assert world.hr.patch(f'{L}/types/{casual}', {'active': False}).status_code == 200
    assert casual not in {t['id'] for t in world.hr.get(f'{L}/types').json()['types']}
    both = {t['id']: t for t in world.hr.get(f'{L}/types', {'include': 'disabled'}).json()['types']}
    assert both[casual]['active'] is False and both[casual]['disabled_at'] is not None
    assert casual not in {t['id'] for t in world.sita.get(f'{L}/eligible-types').json()['types']}
    refused = _ask(world.sita, casual, _workday(5))
    assert refused.status_code == 400 and 'disabled' in refused.json()['error']
    accrual.allocate_annual_leave(world.company, npt_today().isoformat())
    assert one('SELECT count(*) AS n FROM leave_ledger WHERE leave_type_id = %s', [casual])['n'] == 0
    assert casual not in {b['leaveTypeId'] for b in world.sita.get(f'{L}/balances').json()['balances']}
    # enabling brings it back
    assert world.hr.patch(f'{L}/types/{casual}', {'active': True}).status_code == 200
    assert casual in {t['id'] for t in world.hr.get(f'{L}/types').json()['types']}


def test_short_name_is_saved_and_cleared(world):
    tid = world.t('HOME')
    assert world.hr.patch(f'{L}/types/{tid}', {'shortName': 'AL'}).status_code == 200
    assert next(t for t in world.hr.get(f'{L}/types').json()['types'] if t['id'] == tid)['short_name'] == 'AL'
    assert world.hr.patch(f'{L}/types/{tid}', {'shortName': 'TOOLONG'}).status_code == 400
    assert world.hr.patch(f'{L}/types/{tid}', {'shortName': ''}).status_code == 200
    assert next(t for t in world.hr.get(f'{L}/types').json()['types'] if t['id'] == tid)['short_name'] is None


def test_statutory_home_leave_may_be_made_more_generous_but_not_below_the_statute(world):
    tid = world.t('HOME')
    ok = world.hr.patch(f'{L}/types/{tid}', {'accrualBasis': 'monthly', 'accrualDays': 1.5, 'accrualPerWorkedDays': None})
    assert ok.status_code == 200, ok.json()
    low = world.hr.patch(f'{L}/types/{tid}', {'accrualBasis': 'monthly', 'accrualDays': 1.0})
    assert low.status_code == 400 and 'Labour Act' in low.json()['error']
    assert world.hr.patch(f'{L}/types/{tid}', {'accrualBasis': 'none'}).status_code == 400
    assert world.hr.patch(f'{L}/types/{tid}', {'paid': False}).status_code == 400
    # a higher cap is fine, a lower one is not
    assert world.hr.patch(f'{L}/types/{tid}', {'maxBalance': 120}).status_code == 200
    assert world.hr.patch(f'{L}/types/{tid}', {'maxBalance': 60}).status_code == 400


def test_statutory_event_leave_keeps_its_days_floor_and_the_current_values_are_not_a_change(world):
    mourning = world.t('MOURNING')
    assert world.hr.patch(f'{L}/types/{mourning}', {'eventDays': 13, 'paid': True}).status_code == 200
    assert world.hr.patch(f'{L}/types/{mourning}', {'eventDays': 20}).status_code == 200
    assert world.hr.patch(f'{L}/types/{mourning}', {'eventDays': 5}).status_code == 400
    assert world.hr.patch(f'{L}/types/{mourning}', {'accrualBasis': 'monthly', 'accrualDays': 1}).status_code == 400


def test_rigo_leave_rules_are_applied_once_and_change_nothing_else(world):
    from empora.leave.rigo_setup import apply_rigo_rules
    dry = apply_rigo_rules(world.company, apply=False)
    assert {c['code'] for c in dry} >= {'HOME', 'SICK', 'LWP', 'CASUAL', 'SUBSTITUTE'}
    assert one('SELECT short_name FROM leave_type WHERE id = %s', [world.t('HOME')])['short_name'] is None      # a dry run writes nothing
    assert apply_rigo_rules(world.company)
    row = one('SELECT short_name, max_days_ahead, max_days_back, reason_required FROM leave_type WHERE id = %s', [world.t('HOME')])
    assert (row['short_name'], row['max_days_ahead'], row['max_days_back'], row['reason_required']) == ('AL', 30, 60, True)
    assert one('SELECT active FROM leave_type WHERE id = %s', [world.t('CASUAL')])['active'] is False
    assert one('SELECT max_consecutive_days FROM leave_type WHERE id = %s', [world.t('SUBSTITUTE')])['max_consecutive_days'] == 10
    assert apply_rigo_rules(world.company) == []                                                              # idempotent
