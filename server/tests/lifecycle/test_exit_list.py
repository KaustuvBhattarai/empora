"""
The exits list as RigoHR's separation screens show it (EV-10): the tabs In progress, Left, Declined and cancelled and
Rehired, paged on the server with counts from the same filters; the last working day marked future, current or past
against the current pay period; filters by name or code, dates, branch, department and level; the place, job status,
pay month, service and age on each row; a CSV with every column; and the Record exit form's facts.
"""
import csv
import io
from datetime import date, timedelta

import pytest

from empora.core.clock import npt_today
from empora.lifecycle.exit_list import age_on, pay_period, service_text
from tests.people.conftest import Api, build_world
from tests.support.sql import execute, one


def iso(d: date) -> str:
    return d.isoformat()


@pytest.fixture
def w(db):
    w = build_world(join_days_ago=800)
    cid = w.company.id
    w.dept = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'PRD', 'Production') "
                     "RETURNING id", [cid])['id'])
    w.sub = str(one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'section', 'PKG', 'Packing', %s) "
                    "RETURNING id", [cid, w.dept])['id'])
    w.category = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'CON', 'Contract') RETURNING id",
                         [cid])['id'])
    execute('UPDATE employee_assignment SET org_unit_id = %s, worker_category_id = %s WHERE employee_id = %s',
            [w.sub, w.category, w.sita_id])
    execute("UPDATE employee SET job_level = 'Officer', dob = '1990-05-10' WHERE id = %s", [w.sita_id])
    today = npt_today()
    cur = pay_period(today)
    w.future, w.current, w.past = cur['end'] + timedelta(days=3), today, cur['start'] - timedelta(days=3)
    w.exit = {}
    for key, emp, lwd in (('sita', w.sita_id, w.future), ('ram', w.ram_id, w.current), ('peer', w.peer_id, w.past)):
        w.exit[key] = str(one("""INSERT INTO employee_exit (company_id, employee_id, kind, voluntary, submitted_on, proposed_lwd,
                                                         accepted_lwd, status)
                                 VALUES (%s, %s, 'resignation', true, %s, %s, %s, 'accepted') RETURNING id""",
                              [cid, emp, today - timedelta(days=40), lwd, lwd])['id'])
    return w


def add_exits(w, n: int, status: str, employee_id: str, **cols) -> None:
    """n exits of one person (only an open exit is one per person), last working days a day apart."""
    extra = ''.join(f', {c}' for c in cols)
    vals = ''.join(', %s' for _ in cols)
    execute(f"""INSERT INTO employee_exit (company_id, employee_id, kind, voluntary, submitted_on, proposed_lwd, status{extra})
                SELECT %s, %s, 'termination', false, d::date, d::date, %s{vals}
                FROM generate_series(date '2020-01-01', date '2020-01-01' + (%s - 1), interval '1 day') d""",
            [w.company.id, employee_id, status, *cols.values(), n])


def test_tabs_are_paged_on_the_server_and_their_counts_match_beyond_500(w):
    hr = Api(w.hr)
    add_exits(w, 520, 'completed', w.peer_id)
    add_exits(w, 3, 'completed', w.peer_id, rehired_on=date(2024, 1, 1))
    add_exits(w, 2, 'rejected', w.ram_id)
    add_exits(w, 1, 'withdrawn', w.ram_id)
    add_exits(w, 1, 'cancelled', w.ram_id)
    r = hr.get('/lifecycle/exits', tab='left', pageSize=200).json()
    assert r['counts'] == {'open': 3, 'left': 523, 'declined': 4, 'rehired': 3}
    assert r['total'] == 523 and len(r['exits']) == 200
    seen = set()
    for page in (1, 2, 3):
        seen |= {x['id'] for x in hr.get('/lifecycle/exits', tab='left', pageSize=200, page=page).json()['exits']}
    assert len(seen) == 523
    # Rejected and withdrawn exits are under "Declined and cancelled"; the rehired ones under Rehired too.
    declined = hr.get('/lifecycle/exits', tab='declined').json()['exits']
    assert sorted(x['status'] for x in declined) == ['cancelled', 'rejected', 'rejected', 'withdrawn']
    rehired = hr.get('/lifecycle/exits', tab='rehired').json()['exits']
    assert len(rehired) == 3 and all(x['rehired_on'] == '2024-01-01' for x in rehired)
    # The in-progress stages count on the server as well.
    r = hr.get('/lifecycle/exits', tab='open').json()
    assert r['stages'] == {'pending': 0, 'accepted': 3, 'overdue': 1}
    assert [x['id'] for x in hr.get('/lifecycle/exits', tab='open', stage='overdue').json()['exits']] == [w.exit['peer']]


def test_the_last_working_day_is_future_current_or_past_against_the_current_pay_period(w):
    hr = Api(w.hr)
    rows = {x['id']: x for x in hr.get('/lifecycle/exits', tab='open').json()['exits']}
    assert rows[w.exit['sita']]['period'] == 'future'
    assert rows[w.exit['ram']]['period'] == 'current'
    assert rows[w.exit['peer']]['period'] == 'past'
    assert rows[w.exit['sita']]['pay_month'] == pay_period(w.future)['label']
    for when, key in (('future', 'sita'), ('current', 'ram'), ('past', 'peer')):
        assert [x['id'] for x in hr.get('/lifecycle/exits', tab='open', when=when).json()['exits']] == [w.exit[key]]
    assert hr.get('/lifecycle/exits', when='later').status_code == 400


def test_filters_and_the_place_on_each_row(w):
    hr = Api(w.hr)
    one_of = lambda **q: [x['id'] for x in hr.get('/lifecycle/exits', tab='open', **q).json()['exits']]  # noqa: E731
    assert one_of(search='sita') == [w.exit['sita']] and one_of(search='E002') == [w.exit['ram']]
    assert one_of(lwdFrom=iso(w.current), lwdTo=iso(w.current)) == [w.exit['ram']]
    # A department takes in the units below it; the place is the one on the last working day (today while ahead).
    assert one_of(orgUnitId=w.dept) == [w.exit['sita']] and one_of(orgUnitId=w.sub) == [w.exit['sita']]
    assert sorted(one_of(branchId=w.branch_id)) == sorted(w.exit.values())
    assert one_of(level='officer') == [w.exit['sita']]
    r = hr.get('/lifecycle/exits', tab='open', search='sita').json()
    assert 'Officer' in r['levels']
    row = r['exits'][0]
    assert (row['branch_name'], row['unit_name'], row['job_status'], row['job_level']) == ('Kathmandu', 'Packing', 'Contract', 'Officer')
    assert row['service'] == service_text(date.fromisoformat(row['join_date']), w.future)
    assert row['age'] == age_on(date(1990, 5, 10), npt_today()) and row['dob'] == '1990-05-10'
    assert row['submitted_on'] == iso(npt_today() - timedelta(days=40))
    # A manager sees the people they manage, without their date of birth.
    mine = Api(w.ram).get('/lifecycle/exits', tab='open').json()
    assert [x['id'] for x in mine['exits']] == [w.exit['sita']] and 'dob' not in mine['exits'][0]
    assert mine['counts']['open'] == 1


def test_the_csv_has_every_column_on_screen(w):
    hr = Api(w.hr)
    res = hr.get('/lifecycle/exits.csv', tab='open', search='sita')
    assert res.status_code == 200 and res['Content-Type'].startswith('text/csv')
    assert 'exits-in-progress.csv' in res['Content-Disposition']
    rows = list(csv.DictReader(io.StringIO(res.content.decode('utf-8-sig'))))
    assert list(rows[0]) == ['Employee code', 'Employee', 'Branch', 'Department', 'Job title', 'Level', 'Job status', 'Type',
                             'Reason', 'Last working day (BS)', 'Last working day (AD)', 'Pay period', 'Pay month',
                             'Join date (BS)', 'Join date (AD)', 'Service', 'Age', 'Requested on (BS)', 'Requested on (AD)',
                             'Status', 'Settlement', 'Pay', 'Clearance', 'Assets held', 'Rehired (BS)', 'Rehired (AD)']
    assert len(rows) == 1
    row = rows[0]
    assert (row['Employee code'], row['Department'], row['Job status'], row['Type'], row['Pay period'], row['Status']) == (
        'E001', 'Packing', 'Contract', 'Resignation', 'Future', 'Serving notice')
    assert (row['Settlement'], row['Pay']) == ('Yes', 'Process pay')
    # Each date in BS and in AD (reports/csv.py dual_dates).
    assert row['Last working day (AD)'] == iso(w.future) and row['Last working day (BS)'] not in ('', iso(w.future))
    assert one("SELECT count(*) AS n FROM audit_log WHERE table_name = 'employee_exit' AND action = 'export'")['n'] == 1
    assert Api(w.sita).get('/lifecycle/exits.csv').status_code == 403
    assert Api(w.foreign_hr).get('/lifecycle/exits.csv', search='sita').content.decode('utf-8-sig').count('\n') == 1


def test_the_record_exit_form_shows_the_facts_today_and_on_the_last_working_day(w):
    hr = Api(w.hr)
    today = npt_today()
    lwd = today + timedelta(days=45)
    r = hr.get('/lifecycle/exits/facts', employeeId=w.sita_id, on=iso(lwd)).json()
    join = date.fromisoformat(r['joinDate'])
    assert r['today'] == {'date': iso(today), 'age': age_on(date(1990, 5, 10), today), 'service': service_text(join, today),
                          'payPeriod': pay_period(today)['label']}
    assert r['on'] == {'date': iso(lwd), 'age': age_on(date(1990, 5, 10), lwd), 'service': service_text(join, lwd),
                       'payPeriod': pay_period(lwd)['label']}
    assert hr.get('/lifecycle/exits/facts', employeeId=w.sita_id).json()['on'] is None
    assert Api(w.foreign_hr).get('/lifecycle/exits/facts', employeeId=w.sita_id).status_code == 404
    assert Api(w.ram).get('/lifecycle/exits/facts', employeeId=w.sita_id).status_code == 403


def test_service_and_age_are_counted_as_rigohr_writes_them():
    assert service_text(date(2020, 5, 10), date(2021, 10, 2)) == '1y 4m 22d'
    assert service_text(date(2024, 1, 31), date(2024, 3, 1)) == '0y 1m 1d'
    assert service_text(date(2024, 1, 1), date(2024, 1, 1)) == '0y 0m 0d'
    assert service_text(date(2024, 1, 2), date(2024, 1, 1)) is None and service_text(None, date(2024, 1, 1)) is None
    assert age_on(date(1990, 5, 10), date(2026, 5, 9)) == 35 and age_on(date(1990, 5, 10), date(2026, 5, 10)) == 36
    assert age_on(None, date(2026, 1, 1)) is None
