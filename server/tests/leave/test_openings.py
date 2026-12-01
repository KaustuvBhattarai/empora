"""AD-3: opening leave balances at go-live, imported from Rigo's figures (previous year balance, current year balance,
taken) with a dry run first, all rows or none, accrual starting from the go-live month, the same file giving the
same balances, and no re-import once Empora has leave for the employee."""
from __future__ import annotations

from datetime import date, timedelta

from engines.bs_calendar import bs_month_bounds

from empora.core.settings_store import get_setting
from empora.db.models import AuditLog, Company, LeaveLedger, LeaveRequest, LeaveType
from empora.leave.accrual import run_leave_catch_up
from empora.leave.service import ledger_balance
from empora.leave.year_end import preview_year_end
from tests.web.factories import make_company, make_employee

from .helpers import Api

URL = '/api/v1/leave/openings'
GO = '2083-09'                                        # Poush 2083
GO_LIVE = date.fromisoformat(bs_month_bounds(2083, 9)['startAd'])
FY_END = date(2026, 7, 16)                            # last day of FY 2082/83
HEADER = 'emp_code,leave_type_code,previous_year_balance,current_year_balance,taken\n'
FILE = HEADER + 'E001,CASUAL,0,6,2\nE001,SICK,10,4,1\nE002,HOME,20,5,0\n'


def send(api, text, dry=False, month=GO):
    q = f"?goLiveMonth={month}{'&dryRun=1' if dry else ''}" if month else ('?dryRun=1' if dry else '')
    return api.post(f'{URL}/import{q}', {'csv': text})


def openings(*filters):
    return LeaveLedger.objects.filter(ref_type='opening', *filters)


def test_the_dry_run_previews_rows_and_totals_and_posts_nothing(world):
    r = send(world.hr, FILE, dry=True)
    assert r.status_code == 200, r.content
    d = r.json()
    assert d['dryRun'] and d['errors'] == [] and d['goLive'] == GO_LIVE.isoformat()
    assert [(x['empCode'], x['code'], x['total']) for x in d['rows']] == [('E001', 'CASUAL', 4), ('E001', 'SICK', 13),
                                                                          ('E002', 'HOME', 25)]
    assert {t['code']: (t['employees'], t['total']) for t in d['totals']} == {'CASUAL': (1, 4), 'HOME': (1, 25), 'SICK': (1, 13)}
    assert not openings().exists()
    assert 'accrualStartsBsMonth' not in (get_setting(world.company, 'leave.policy') or {})


def test_one_bad_row_rejects_the_whole_file_with_row_numbers(world):
    bad = FILE + 'E999,CASUAL,0,1,0\nE001,XX,0,1,0\nE002,SICK,-1,0,0\nE001,SICK,0,1,0\nE001,MATERNITY,0,1,0\nE002,HOME,a,0,0\n'
    d = send(world.hr, bad, dry=True).json()
    msgs = {e['row']: e['message'] for e in d['errors']}
    assert 'no employee with code E999' in msgs[5] and 'no leave type with code XX' in msgs[6]
    assert 'between 0' in msgs[7] and 'already on row 3' in msgs[8] and 'per event' in msgs[9] and 'not a number' in msgs[10]
    r = send(world.hr, bad)
    assert r.status_code == 400 and len(r.json()['details']['errors']) == 6
    assert not openings().exists()


def test_imported_balances_equal_rigos_total_and_accrual_starts_at_go_live(world):
    sita, ram = world.demo['sita'], world.demo['ram']
    LeaveType.objects.filter(pk=world.t('SICK')).update(expiry_days=200)
    r = send(world.hr, FILE)
    assert r.status_code == 200 and r.json()['imported'] == 3
    assert get_setting(world.company, 'leave.policy')['accrualStartsBsMonth'] == GO
    on = GO_LIVE.isoformat()
    assert (ledger_balance(sita, world.t('CASUAL'), on), ledger_balance(sita, world.t('SICK'), on),
            ledger_balance(ram, world.t('HOME'), on)) == (4, 13, 25)
    prev = openings().get(employee_id=sita, leave_type_id=world.t('SICK'), reason='carry_forward')
    assert prev.effective_date == FY_END and prev.expires_on == FY_END + timedelta(days=201)
    assert openings().get(employee_id=sita, leave_type_id=world.t('CASUAL'), reason='allocation').effective_date == \
        GO_LIVE - timedelta(days=1)
    assert openings().filter(employee_id=sita, leave_type_id=world.t('SICK'), reason='accrual').exists()
    assert AuditLog.objects.filter(table_name='leave_ledger', action='import').count() == 3
    # The catch-up after Poush ends posts nothing for Shrawan to Mangsir and accrues Poush; casual is not granted again.
    after_poush = date.fromisoformat(bs_month_bounds(2083, 10)['startAd']) + timedelta(days=3)
    run_leave_catch_up(world.company, after_poush.isoformat())
    auto = LeaveLedger.objects.filter(employee_id=sita).exclude(ref_type='opening')
    assert not auto.filter(effective_date__lt=GO_LIVE).exists()
    assert auto.filter(leave_type_id=world.t('SICK'), reason='accrual', effective_date__gte=GO_LIVE).count() == 1
    assert not auto.filter(leave_type_id=world.t('CASUAL'), reason='allocation').exists()
    # The year end before go-live counts as done for the imported types: nothing is carried twice.
    rows = [x for x in preview_year_end(world.company, GO_LIVE)['rows'] if x['employeeId'] == sita and x['code'] == 'SICK']
    assert all(x['applied'] for x in rows)


def test_the_same_file_twice_gives_the_same_balances_until_empora_has_leave(world):
    sita = world.demo['sita']
    send(world.hr, FILE)
    first = sorted(openings().values_list('employee_id', 'leave_type_id', 'reason', 'delta_days'))
    assert send(world.hr, FILE).status_code == 200
    assert sorted(openings().values_list('employee_id', 'leave_type_id', 'reason', 'delta_days')) == first
    assert send(world.hr, HEADER + 'E001,SICK,8,4,1\n').status_code == 200
    assert ledger_balance(sita, world.t('SICK'), GO_LIVE.isoformat()) == 11
    LeaveRequest.objects.create(employee_id=sita, leave_type_id=world.t('SICK'), from_date=GO_LIVE + timedelta(days=5),
                                to_date=GO_LIVE + timedelta(days=5), days_requested=1)
    r = send(world.hr, FILE)
    assert r.status_code == 400 and 'leave adjustment' in r.json()['details']['errors'][0]['message']
    listed = {(x['empCode'], x['code']): x for x in world.hr.get(URL).json()['rows']}
    assert listed[('E001', 'SICK')]['state'] == 'locked' and listed[('E002', 'HOME')]['state'] == 'imported'
    assert listed[('E001', 'SICK')]['total'] == 11
    assert ledger_balance(sita, world.t('SICK'), GO_LIVE.isoformat()) == 11


def test_a_month_end_balance_set_first_locks_the_opening_import(world):
    """LV-6's month-end balances and AD-3's openings are two ways to load Rigo's figures: never both for a person."""
    ram = world.demo['ram']
    LeaveLedger.objects.create(employee_id=ram, leave_type_id=world.t('HOME'), effective_date=GO_LIVE - timedelta(days=40),
                               delta_days=12, reason='adjustment', ref_type='balance_set', note='month end')
    d = send(world.hr, FILE, dry=True).json()
    assert [e['row'] for e in d['errors']] == [4] and 'month-end balance' in d['errors'][0]['message']
    assert send(world.hr, HEADER + 'E001,SICK,10,4,1\n').status_code == 200


def test_go_live_rules(world):
    first = send(world.hr, HEADER + 'E001,SICK,5,1,0\n', dry=True, month='2083-04').json()
    assert 'first month of the leave year' in first['errors'][0]['message']
    assert send(world.hr, HEADER + 'E001,SICK,5,0,0\n', month='2083-04').status_code == 200
    # The go-live month is now set: another one is refused, and no month at all uses it.
    assert send(world.hr, FILE, dry=True, month='2083-09').status_code == 400
    assert send(world.hr, HEADER + 'E002,SICK,1,0,0\n', dry=True, month=None).json()['goLiveMonth'] == '2083-04'
    assert send(world.hr, FILE, month='13-2083').status_code == 400


def test_only_leave_administrators_of_the_company_and_never_their_own_row(world):
    assert world.sita.get(URL).status_code == 403
    assert world.sita.get(f'{URL}/template.csv').status_code == 403
    assert send(world.sita, FILE, dry=True).status_code == 403
    other = make_company('OTHERCO', 'Other Co')
    them = Api(world.login_as(['hr'], company_id=str(other.id)).token)
    d = send(them, FILE, dry=True).json()
    assert d['rows'] == [] and {e['message'] for e in d['errors']} >= {'no employee with code E001'}
    send(world.hr, FILE)
    assert them.get(URL).json()['rows'] == []
    me = make_employee(Company.objects.get(pk=world.company), code='HR01')
    own = Api(world.login_as(['hr'], str(me.id)).token)
    assert 'your own' in send(own, HEADER + 'HR01,HOME,1,0,0\n', dry=True).json()['errors'][0]['message']


def test_the_template_lists_each_active_employee_and_balance_type(world):
    r = world.hr.get(f'{URL}/template.csv')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    text = r.content.decode('utf-8-sig')
    assert text.splitlines()[0] == HEADER.strip()
    assert 'E001,CASUAL,,,' in text and 'E001,MATERNITY' not in text
