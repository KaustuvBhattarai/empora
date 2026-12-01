"""The anniversary leave year in the leave annual report (LV-13) and the balances year summary (LV-12): where a company's
leave year is anniversary-based, each person's year runs from the BS date they joined, not Shrawan to Ashadh."""
from __future__ import annotations

from datetime import date, timedelta

from engines.bs_calendar import BsDate, bs_to_ad

from empora.core.settings_store import get_setting, put_setting
from empora.db.models import Employee
from tests.support.sql import one

from .helpers import world  # noqa: F401 (fixture)


def _anniversary(w) -> date:
    """Sita joined on Bhadra 10 2080, so her leave year 2083 runs from Bhadra 10 2083 to Bhadra 9 2084."""
    put_setting(w.company, 'leave.policy', {**(get_setting(w.company, 'leave.policy') or {}), 'leaveYear': 'anniversary'})
    Employee.objects.filter(pk=w.demo['sita']).update(join_date=bs_to_ad(BsDate(2080, 5, 10)))
    return date.fromisoformat(bs_to_ad(BsDate(2083, 5, 10)))


def _allocate(w, start: date) -> str:
    for days, on in ((5, start - timedelta(days=20)), (10, start + timedelta(days=5))):
        r = w.hr.post('/api/v1/leave/adjust', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'deltaDays': days,
                                               'reason': 'opening balance', 'kind': 'allocation', 'effectiveDate': on.isoformat()})
        assert r.status_code == 201, r.json()
    return one('SELECT emp_code FROM employee WHERE id = %s', [w.demo['sita']])['emp_code']


def test_the_annual_report_follows_each_persons_anniversary_year(world):
    w = world
    code = _allocate(w, _anniversary(w))
    rep = w.hr.get('/api/v1/reports/leave-annual', {'leaveYear': 2083}).json()
    row = next(r for r in rep['rows'] if r['leave_type'] == 'HOME' and r['emp_code'] == code)
    # The five days were added in the leave year before her anniversary, so they are carried in, not added.
    assert (row['opening'], row['added'], row['closing'], row['carry_forward']) == (5, 10, 15, 15)
    assert rep['rows'][-1]['emp_code'] == 'Total'
    prev = w.hr.get('/api/v1/reports/leave-annual', {'leaveYear': 2082}).json()
    p = next(r for r in prev['rows'] if r['leave_type'] == 'HOME' and r['emp_code'] == code)
    assert (p['opening'], p['added'], p['closing']) == (0, 5, 5)


def test_the_balance_year_summary_uses_the_anniversary_year(world):
    w = world
    start = _anniversary(w)
    _allocate(w, start)
    r = w.hr.get('/api/v1/leave/balances/year', {'employeeId': w.demo['sita'], 'leaveYear': 2083})
    assert r.status_code == 200, r.content[:300]
    body = r.json()
    assert body['mode'] == 'anniversary' and body['start'] == start.isoformat() and body['label'] == '2083-05-10 to 2084-05-09'
    home = next(t for t in body['types'] if t['code'] == 'HOME')
    assert (home['lastYear'], home['added'], home['closing']) == (5, 10, 15)
    cur = w.hr.get('/api/v1/leave/balances/year', {'employeeId': w.demo['sita']}).json()
    assert cur['mode'] == 'anniversary' and cur['start'] <= date.today().isoformat()
    # The ledger log of that year starts where the year does.
    log = w.hr.get('/api/v1/leave/ledger', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'leaveYear': 2083}).json()
    assert [r['balance'] for r in log['ledger']] == [15]


def test_a_fiscal_company_is_unchanged(world):
    w = world
    body = w.hr.get('/api/v1/leave/balances/year', {'employeeId': w.demo['sita'], 'leaveYear': 2083}).json()
    assert body['mode'] == 'fiscal' and body['label'] == '2083/84' and body['start'] == '2026-07-17'
