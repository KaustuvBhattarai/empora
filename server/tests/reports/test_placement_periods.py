"""RP-9: Placement periods and Transfers in the builder (RigoHR's Branch Movement and Service Period)."""
from datetime import date, timedelta

import pytest

from empora.core.errors import BadRequestError, ValidationError
from empora.reports import service
from empora.reports.adhoc import _window
from engines.bs_calendar import BsDate, bs_to_ad, fiscal_year
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one


def bs(y, m, d=1) -> str:
    return bs_to_ad(BsDate(y, m, d))


FY = fiscal_year(2082)                       # Shrawan 1 2082 to the end of Ashadh 2083
WINDOW = {'from': FY.start_ad, 'to': FY.end_ad}
SITA = [{'column': 'emp_code', 'op': 'eq', 'value': 'E001'}]


@pytest.fixture
def moved(p):
    """Sita joined branch A on 1 Shrawan 2082 as Temporary, got a manager on 1 Bhadra (a new period in the same
    branch), moved to branch B on 1 Kartik and became Permanent on 1 Poush."""
    cid = p['company_id']
    a, b = (one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id", [cid, code, name])['id']
            for code, name in (('A', 'Branch A'), ('B', 'Branch B')))
    tmp, perm = (one('INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id', [cid, c, n])['id']
                 for c, n in (('TMP', 'Temporary'), ('PRM', 'Permanent')))
    execute('UPDATE employee SET join_date = %s WHERE id = %s', [bs(2082, 4), p['sita']])
    execute('DELETE FROM employee_assignment WHERE employee_id = %s', [p['sita']])
    for lo, hi, branch, manager, cat in ((bs(2082, 4), bs(2082, 5), a, None, tmp), (bs(2082, 5), bs(2082, 7), a, p['ram'], tmp),
                                         (bs(2082, 7), bs(2082, 9), b, p['ram'], tmp), (bs(2082, 9), None, b, p['ram'], perm)):
        execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, manager_id, worker_category_id, employment_type)
                   VALUES (%s, daterange(%s, %s), %s, %s, %s, 'regular')""", [p['sita'], lo, hi, branch, manager, cat])
    return p


def run(user, dataset, **d):
    return service.run_adhoc(user, {'dataset': dataset, 'columns': list(COLUMNS[dataset]), 'scope': 'everyone',
                                    'window': WINDOW, 'filters': SITA, **d})


COLUMNS = {'placements': ('emp_code', 'value', 'start', 'end', 'days', 'period', 'open'),
           'transfers': ('emp_code', 'date', 'from_value', 'to_value', 'days_from', 'days_to', 'transfers')}


def test_one_transfer_from_a_to_b_and_a_manager_change_is_not_one(moved):
    r = run(moved['hr'], 'transfers')
    assert [c['header'] for c in r['columns']][2:4] == ['From branch', 'To branch']
    days_in_a = (date.fromisoformat(bs(2082, 7)) - date.fromisoformat(bs(2082, 4))).days       # 1 Shrawan to the end of Ashwin
    days_in_b = (date.fromisoformat(FY.end_ad) - date.fromisoformat(bs(2082, 7))).days + 1
    assert r['rows'] == [{'emp_code': 'E001', 'date': date.fromisoformat(bs(2082, 7)), 'from_value': 'Branch A',
                          'to_value': 'Branch B', 'days_from': days_in_a, 'days_to': days_in_b, 'transfers': 1,
                          'employee_id': str(moved['sita'])}]
    # The manager change on 1 Bhadra splits neither the stretch in A nor counts as a move.
    stays = run(moved['hr'], 'placements')['rows']
    end_of_ashwin = (date.fromisoformat(bs(2082, 7)) - timedelta(days=1)).isoformat()
    assert [(x['value'], x['start'].isoformat(), x['end'].isoformat(), x['open']) for x in stays] == [
        ('Branch A', bs(2082, 4), end_of_ashwin, False), ('Branch B', bs(2082, 7), FY.end_ad, True)]
    # Clipped to the window, the stretches add up to her days of service in it.
    assert sum(x['days'] for x in stays) == (date.fromisoformat(FY.end_ad) - date.fromisoformat(FY.start_ad)).days + 1
    assert stays[0]['days'] == days_in_a and stays[0]['period'].startswith('0y 3m')

def test_job_status_view_and_windows(moved):
    stays = run(moved['hr'], 'placements', by='job_status')['rows']
    assert [(x['value'], x['start'].isoformat()) for x in stays] == [('Temporary', bs(2082, 4)), ('Permanent', bs(2082, 9))]
    # A window inside the B stretch: one row, clipped; no transfer happened in it.
    inside = {'from': bs(2082, 8), 'to': bs(2082, 8, 15)}
    b = run(moved['hr'], 'placements', window=inside)['rows']
    assert [(x['value'], x['start'].isoformat(), x['end'].isoformat(), x['days']) for x in b] == [
        ('Branch B', bs(2082, 8), bs(2082, 8, 15), 15)]
    assert run(moved['hr'], 'transfers', window=inside)['rows'] == []
    # Filters and the CSV work as on the other datasets.
    to_b = run(moved['hr'], 'transfers', filters=[{'column': 'to_value', 'op': 'in', 'value': ['branch b']}])
    assert len(to_b['rows']) == 1 and to_b['total'] == 1
    csv = service.run_adhoc(moved['hr'], {'dataset': 'transfers', 'columns': ['emp_code', 'date', 'to_value'], 'scope': 'everyone',
                                          'window': WINDOW}, csv=True).content.decode()
    assert 'Date (BS),Date (AD),To branch' in csv and f"E001,{'2082-07-01'},{bs(2082, 7)},Branch B" in csv


def test_default_window_and_bad_input(moved):
    assert _window({}, date(2026, 11, 30)) == (date(2026, 7, 17), date(2026, 11, 30))     # 1 Shrawan 2083
    assert _window({'window': {'to': '2026-06-01'}}, date(2026, 11, 30)) == (date.fromisoformat(FY.start_ad), date(2026, 6, 1))
    with pytest.raises(BadRequestError):
        run(moved['hr'], 'placements', window={'from': '2026-06-01', 'to': '2026-01-01'})
    with pytest.raises((BadRequestError, ValidationError)):
        run(moved['hr'], 'placements', by='location')
    with pytest.raises(BadRequestError):
        run(moved['hr'], 'transfers', filters=[{'column': 'days_to', 'op': 'in', 'value': ['3']}])
    ds = {d['key']: d for d in service.builder_datasets(moved['hr'])['datasets']}
    assert ds['transfers']['window'] and ds['placements']['window'] and not ds['employees']['window']
