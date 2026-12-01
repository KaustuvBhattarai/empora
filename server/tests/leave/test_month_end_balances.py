"""Leave balances as of a date (LV-6), as RigoHR's Leave Adjustment: the month-end grid per leave type (BoY, Accrual,
Taken, Adjusted, Lapsed, Encashed, CFwd, EoM), a New EoM with a reason posted as the difference on the month's last
day, and the same rule from a file for the cut-over from Rigo. Ashwin 2083 (Sep-Oct 2026) has ended; FY 2083/84 started
on 17 Jul 2026."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.core.clock import npt_today
from empora.db.models import AuditLog, Employee, LeaveLedger, LeaveType
from empora.leave.accrual import run_monthly_accrual
from empora.leave.service import ledger_balance

from tests.support.sql import execute

from .helpers import Api
from .helpers import world  # noqa: F401 (fixture)

L = '/api/v1/leave'
ASHWIN = bs_month_bounds(2083, 6)
ASHWIN_END = date.fromisoformat(str(ASHWIN['endAd']))
KARTIK = bs_month_bounds(2083, 7)


def D(x):
    return Decimal(str(x))


def post(emp, type_id, days, on, reason='adjustment', ref_type=None):
    LeaveLedger.objects.create(employee_id=emp, leave_type_id=type_id, effective_date=on, delta_days=D(days), reason=reason,
                               ref_type=ref_type)


def grid(w, code, month=6, **q):
    r = w.hr.get(f'{L}/adjustments', {'typeId': w.t(code), 'bsYear': 2083, 'bsMonth': month, **q})
    assert r.status_code == 200, r.content[:300]
    return r.json()


def upload(api, text, dry=True, name='balances.csv', **extra):
    f = SimpleUploadedFile(name, text.encode(), content_type='text/csv')
    return api.c.post(f'{L}/adjustments/import', {'file': f, 'dryRun': 'true' if dry else 'false', **extra}, **api.h)


def test_the_grid_adds_up_and_a_new_closing_balance_posts_the_difference(world):
    w = world
    sita, ram = w.demo['sita'], w.demo['ram']
    home = w.t('HOME')
    post(sita, home, 5, '2026-03-01', 'accrual')                          # last leave year: BoY
    post(sita, home, -5, '2026-07-16', 'carry_forward', 'year_end')       # closed at its end ...
    post(sita, home, 5, '2026-07-17', 'carry_forward', 'year_end')        # ... and carried in: BoY
    post(sita, home, 10, '2026-07-20', 'allocation')
    post(sita, home, 0.5, '2026-08-16', 'comp_off')
    post(sita, home, -2, '2026-08-20', 'usage')
    post(sita, home, 0.5, '2026-08-22', 'cancellation')
    post(sita, home, -0.5, '2026-09-20')
    post(sita, home, -1, '2026-09-25', 'expiry')
    post(sita, home, -4, str(date.fromisoformat(str(KARTIK['startAd'])) + timedelta(days=3)), 'usage')   # next month

    g = grid(w, 'HOME')
    assert (g['type']['code'], g['month']['end'], g['month']['fiscalYear']) == ('HOME', ASHWIN_END.isoformat(), '2083/84')
    assert [c['header'] for c in g['columns']][4:] == ['BoY', 'Accrual', 'Taken', 'Adjusted', 'Lapsed', 'Encashed', 'CFwd', 'EoM']
    rows = {r['employeeId']: r for r in g['rows']}
    s = rows[sita]
    assert {k: s[k] for k in ('boy', 'accrual', 'taken', 'adjusted', 'lapsed', 'encashed', 'carried', 'eom')} == {
        'boy': '5.000', 'accrual': '10.500', 'taken': '1.500', 'adjusted': '-0.500', 'lapsed': '1.000', 'encashed': '0.000',
        'carried': '0.000', 'eom': '12.500'}
    assert s['empCode'] == 'E001' and not s['closed'] and not s['self']
    assert rows[ram]['eom'] == '0.000'
    for r in g['rows']:            # every ledger row lands in one column
        f = {k: D(r[k]) for k in ('boy', 'accrual', 'taken', 'adjusted', 'lapsed', 'encashed', 'carried', 'eom')}
        assert f['boy'] + f['accrual'] - f['taken'] + f['adjusted'] - f['lapsed'] - f['encashed'] - f['carried'] == f['eom']

    csv = w.hr.get(f'{L}/adjustments', {'typeId': home, 'bsYear': 2083, 'bsMonth': 6, 'format': 'csv'})
    assert csv.status_code == 200 and csv['Content-Type'].startswith('text/csv')
    assert csv.content.decode().splitlines()[0].lstrip('﻿').startswith('EID,Name,Branch,Department,BoY,Accrual')

    body = {'typeId': home, 'bsYear': 2083, 'bsMonth': 6, 'reason': 'Closing balance from Rigo',
            'rows': [{'employeeId': sita, 'newEom': 20}, {'employeeId': ram, 'newEom': 1.5}]}
    done = w.hr.post(f'{L}/adjustments', body).json()
    assert (done['posted'], done['unchanged'], done['asOf']) == (2, 0, ASHWIN_END.isoformat())
    assert {r['employeeId']: (r['before'], r['after'], r['delta']) for r in done['rows']} == {
        sita: ('12.500', '20.000', '7.500'), ram: ('0.000', '1.500', '1.500')}
    row = LeaveLedger.objects.get(employee_id=sita, ref_type='balance_set')
    assert (row.reason, row.effective_date, row.delta_days) == ('adjustment', ASHWIN_END, D('7.500'))
    assert 'Closing balance from Rigo' in row.note
    assert ledger_balance(sita, home, as_of=ASHWIN_END.isoformat()) == 20
    assert ledger_balance(sita, home) == 16                                   # Kartik's usage runs on from it
    a = AuditLog.objects.filter(table_name='leave_ledger', action='set_balance', row_id=str(row.pk)).get()
    assert a.before['balance'] == '12.500' and a.after['balance'] == '20.000' and a.after['reason'] == 'Closing balance from Rigo'
    after = {r['employeeId']: r for r in grid(w, 'HOME')['rows']}
    assert (after[sita]['adjusted'], after[sita]['eom']) == ('7.000', '20.000')
    nxt = {r['employeeId']: r for r in grid(w, 'HOME', month=7)['rows']}
    assert (nxt[sita]['boy'], nxt[sita]['taken'], nxt[sita]['eom']) == ('5.000', '5.500', '16.000')

    # Saving the same figures again changes nothing.
    again = w.hr.post(f'{L}/adjustments', body).json()
    assert (again['posted'], again['unchanged']) == (0, 2)
    assert LeaveLedger.objects.filter(ref_type='balance_set').count() == 2


def test_what_is_refused(world):
    w = world
    sita, home = w.demo['sita'], w.t('HOME')
    ok = {'typeId': home, 'bsYear': 2083, 'bsMonth': 6, 'reason': 'Closing balance from Rigo',
          'rows': [{'employeeId': sita, 'newEom': 3}]}
    assert w.hr.post(f'{L}/adjustments', {**ok, 'reason': ''}).status_code == 400
    assert w.hr.post(f'{L}/adjustments', {**ok, 'reason': '  a '}).status_code == 400
    assert w.hr.post(f'{L}/adjustments', {**ok, 'rows': []}).status_code == 400
    assert w.hr.post(f'{L}/adjustments', {**ok, 'rows': ok['rows'] * 2}).status_code == 400
    assert w.hr.post(f'{L}/adjustments', {**ok, 'typeId': w.t('LWP')}).status_code == 400          # unpaid: no balance
    assert w.hr.post(f'{L}/adjustments', {**ok, 'typeId': w.t('MOURNING')}).status_code == 400     # per event
    now = ad_to_bs(npt_today())
    assert w.hr.post(f'{L}/adjustments', {**ok, 'bsYear': now.year, 'bsMonth': now.month}).status_code == 400   # not ended
    assert w.hr.get(f'{L}/adjustments', {'typeId': home, 'bsYear': now.year, 'bsMonth': now.month}).status_code == 400
    assert w.sita.get(f'{L}/adjustments', {'typeId': home, 'bsYear': 2083, 'bsMonth': 6}).status_code == 403
    assert w.ram.post(f'{L}/adjustments', ok).status_code == 403
    # Someone who left before the month is not in it.
    Employee.objects.filter(pk=w.demo['ram']).update(exit_date=date(2026, 8, 1))
    assert w.demo['ram'] not in {r['employeeId'] for r in grid(w, 'HOME')['rows']}
    assert w.hr.post(f'{L}/adjustments', {**ok, 'rows': [{'employeeId': w.demo['ram'], 'newEom': 1}]}).status_code == 409
    # HR never sets their own balance.
    execute('UPDATE app_user SET employee_id = NULL WHERE employee_id = %s', [sita])     # Sita's employee sign-in
    me = Api(w.login_as(['hr'], sita).token)
    assert me.post(f'{L}/adjustments', ok).status_code == 403
    assert next(r for r in me.get(f'{L}/adjustments', {'typeId': home, 'bsYear': 2083, 'bsMonth': 6}).json()['rows']
                if r['employeeId'] == sita)['self'] is True
    # A leave year closed by the year end keeps what it carried.
    post(sita, home, 4, '2026-03-01', 'accrual')
    assert w.hr.post(f'{L}/year-end', {'asOf': '2026-08-01'}).status_code == 200
    closed = {**ok, 'bsYear': 2083, 'bsMonth': 2}                           # Jestha 2083: inside FY 2082/83
    r = w.hr.post(f'{L}/adjustments', closed)
    assert r.status_code == 409 and 'closed' in r.json()['error']
    assert next(x for x in grid(w, 'HOME', month=2)['rows'] if x['employeeId'] == sita)['closed'] is True
    assert w.hr.post(f'{L}/adjustments', ok).status_code == 200           # a month after it is open
    assert not LeaveLedger.objects.filter(ref_type='balance_set', effective_date__lt=date(2026, 7, 17)).exists()


CUT_OVER = """Employee code,Leave type,As of,Balance,Reason
E001,HOME,2083-05-31,12.5,Rigo cut-over
E001,SICK,2026-09-16,7.010000000000001,Rigo cut-over
"""


def test_cut_over_import_dry_run_then_once_and_accrual_does_not_add_the_months_again(world):
    w = world
    sita = w.demo['sita']
    ram_code = Employee.objects.get(pk=w.demo['ram']).emp_code
    post(sita, w.t('HOME'), 3, '2026-08-01', 'accrual')
    LeaveType.objects.filter(pk=w.t('MATERNITY')).update(event_days=None)   # a balance type for women only
    bad = CUT_OVER + (f"{ram_code},LWP,2083-05-31,1,Rigo\n"
                      "ZZZ,HOME,2083-05-31,1,Rigo\n"
                      "E001,NOPE,2083-02-32,abc,Rigo\n"
                      "E001,HOME,2083-05-31,4,Rigo duplicate\n"
                      f"{ram_code},SICK,2026-09-16,,\n"
                      f"{ram_code},HOME,2099-01-01,1,Rigo\n"
                      f"{ram_code},MATERNITY,2083-05-31,1,Rigo\n")
    dry = upload(w.hr, bad).json()
    assert (dry['dryRun'], dry['ok'], dry['count'], dry['errors'], dry['posted']) == (True, False, 9, 7, 0)
    errs = {r['row']: r['errors'] for r in dry['rows']}
    assert errs[2] == [] and errs[3] == []
    assert 'unpaid' in errs[4][0]
    assert errs[5] == ['no employee has the code ZZZ']
    assert any('no leave type has the code NOPE' in e for e in errs[6]) and any('as-of date' in e for e in errs[6])
    assert any('balance must be a number' in e for e in errs[6])
    assert errs[7] == ['the same employee, leave type and date are on an earlier row']
    assert set(errs[8]) == {'give the balance (or the change)', 'give the reason (at least 3 characters)'}
    assert errs[9] == ['as-of date is outside the BS calendar Empora knows']
    assert any('not for this employee' in e for e in errs[10])
    first = next(r for r in dry['rows'] if r['row'] == 2)
    assert (first['before'], first['after'], first['delta'], first['asOf']) == ('3.000', '12.500', '9.500', '2026-09-16')
    assert next(r for r in dry['rows'] if r['row'] == 3)['after'] == '7.010'
    assert not LeaveLedger.objects.filter(ref_type='balance_set').exists()
    r = upload(w.hr, bad, dry=False)
    assert r.status_code == 409 and not LeaveLedger.objects.filter(ref_type='balance_set').exists()

    ok = upload(w.hr, CUT_OVER).json()
    assert ok['ok'] and ok['errors'] == 0 and {t['code']: t['after'] for t in ok['totals']} == {'HOME': '12.500', 'SICK': '7.010'}
    done = upload(w.hr, CUT_OVER, dry=False).json()
    assert (done['posted'], done['unchanged']) == (2, 0)
    assert ledger_balance(sita, w.t('HOME')) == 12.5 and ledger_balance(sita, w.t('SICK')) == 7.01
    assert AuditLog.objects.filter(table_name='leave_ledger', action='import').count() == 1
    assert AuditLog.objects.filter(table_name='leave_ledger', action='set_balance').count() == 2
    # The same file again: the balances already are these.
    assert upload(w.hr, CUT_OVER, dry=False).json()['posted'] == 0
    assert LeaveLedger.objects.filter(ref_type='balance_set').count() == 2

    # Accrual of months the balance already holds adds nothing; the next month accrues as usual.
    run_monthly_accrual(w.company, 2083, 5)                                 # Bhadra 2083 ends 16 Sep 2026
    assert ledger_balance(sita, w.t('SICK')) == 7.01
    run_monthly_accrual(w.company, 2083, 6)
    assert ledger_balance(sita, w.t('SICK')) == 8.01

    # A change adds days; employees cannot import.
    chg = "Employee code,Leave type,As of,Change,Reason\nE001,HOME,2026-10-01,-0.5,Correction after audit\n"
    assert upload(w.hr, chg, dry=False).json()['posted'] == 1
    assert ledger_balance(sita, w.t('HOME')) == 12
    assert upload(w.sita, CUT_OVER).status_code == 403
    assert upload(w.hr, 'just,some,words\n1,2,3\n').status_code == 400
