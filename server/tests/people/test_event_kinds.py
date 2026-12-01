"""
Rigo's five single-change events (AD-13): level change, functional title change, status change, unit transfer and
location transfer. Each is recorded through the career API, dated on the placement from its effective date (the
periods before it keep what they had, so payroll reads the right value for each month), with before and after values
in the history, and through the career approval chain with maker-checker on. Reasons come from the events and reasons
catalogue (CH-6): when an event has reasons, one must be chosen; exits and mass events take them from it too.
"""
from datetime import date, datetime, time, timedelta

import pytest

from empora.core.clock import NPT, npt_today
from empora.db.models import CareerEvent, EmployeeAssignment, EmployeeExit
from empora.payroll.runs import run_placements
from empora.people.career import apply_due_career_events, job_on
from empora.workflow import service as wf
from tests.support.sql import execute, one, rows
from tests.web.factories import set_safeguards

from .conftest import Api, build_world

JOINED = date(2024, 1, 1)


@pytest.fixture
def w(db):
    w = build_world()
    execute("UPDATE employee SET job_level = 'L3', business_unit = 'Foods', work_location = 'Head office' WHERE id = %s", [w.sita_id])
    execute("UPDATE employee_assignment SET valid = daterange(%s, NULL) WHERE employee_id = %s", [JOINED, w.sita_id])
    cid = w.company.id
    w.contract = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'CON', 'Contract') RETURNING id",
                         [cid])['id'])
    w.permanent = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'PER', 'Permanent') RETURNING id",
                          [cid])['id'])
    execute('UPDATE employee_assignment SET worker_category_id = %s WHERE employee_id = %s', [w.contract, w.sita_id])
    return w


def periods(employee_id: str, col: str) -> list[tuple]:
    return [(r['valid'].lower, r['valid'].upper, r[col]) for r in EmployeeAssignment.objects.filter(employee_id=employee_id)
            .order_by('valid__startswith').values('valid', col)]


def record(api: Api, who: str, kind: str, eff: str, **details):
    return api.post(f'/people/{who}/career', {'kind': kind, 'effectiveDate': eff, 'details': details})


def emp(employee_id: str) -> dict:
    return one('SELECT job_level, job_level_since, functional_title, business_unit, work_location FROM employee WHERE id = %s',
               [employee_id])


def placed(w, end: str) -> dict:
    return run_placements(str(w.company.id), [{'id': w.sita_id, 'exit_date': None}], end)[w.sita_id]


def test_a_past_level_change_splits_the_placement_and_payroll_keeps_the_old_level_before_it(w):
    hr = Api(w.hr)
    r = record(hr, w.sita_id, 'level_change', '2025-06-01', jobLevel='L4')
    assert r.status_code == 201, r.json()
    ev = r.json()['event']
    assert ev['status'] == 'applied' and ev['before']['job_level'] == 'L3'
    assert emp(w.sita_id)['job_level'] == 'L4' and emp(w.sita_id)['job_level_since'] == date(2025, 6, 1)
    # The placement is split at the date: before it the old level is kept as the period's own; after it, the record's.
    assert periods(w.sita_id, 'job_level') == [(JOINED, date(2025, 6, 1), 'L3'), (date(2025, 6, 1), None, None)]
    assert job_on(str(w.company.id), [w.sita_id], date(2025, 5, 31))[w.sita_id]['job_level'] == 'L3'
    assert job_on(str(w.company.id), [w.sita_id], date(2025, 6, 1))[w.sita_id]['job_level'] == 'L4'
    assert job_on(str(w.other.id), [w.sita_id], date(2025, 6, 1)) == {}
    # Payroll keeps the level in force on each month's last day.
    assert placed(w, '2025-05-31')['jobLevel'] == 'L3'
    assert placed(w, '2025-06-30')['jobLevel'] == 'L4'
    # Before and after in the history, the timeline and the register.
    assert one("SELECT old_value, new_value FROM employee_field_history WHERE employee_id = %s AND field = 'Level'",
               [w.sita_id]) == {'old_value': 'L3', 'new_value': 'L4'}
    row = next(e for e in hr.get(f'/people/{w.sita_id}/career').json()['events'] if e['kind'] == 'level_change')
    assert (row['category'], row['label']) == ('position', 'Level changed')
    assert row['changes'] == [{'label': 'Level', 'before': 'L3', 'after': 'L4'}]
    reg = next(e for e in hr.get('/people/events', state='applied').json()['events'] if e['kind'] == 'level_change')
    assert (reg['event'], reg['categoryLabel']) == ('Level change', 'Position change')
    assert reg['changes'] == [{'label': 'Level', 'from': 'L3', 'to': 'L4'}]
    # A HR edit of the level afterwards is the record's: the period from the event follows it.
    execute("UPDATE employee SET job_level = 'L4A' WHERE id = %s", [w.sita_id])
    assert placed(w, '2025-06-30')['jobLevel'] == 'L4A' and placed(w, '2025-05-31')['jobLevel'] == 'L3'


def test_a_future_status_change_waits_and_payroll_sees_each_period_right(w):
    hr = Api(w.hr)
    eff = npt_today() + timedelta(days=10)
    r = record(hr, w.sita_id, 'status_change', eff.isoformat(), workerCategoryId=w.permanent)
    assert r.status_code == 201, r.json()
    assert r.json()['event']['status'] == 'scheduled'
    # Nothing changes before the date: the payroll month that ends before it is a contract month.
    assert placed(w, (eff - timedelta(days=1)).isoformat())['workerCategory'] == 'Contract'
    reg = next(e for e in hr.get('/people/events', state='scheduled').json()['events'] if e['kind'] == 'status_change')
    assert reg['changes'] == [{'label': 'Job status', 'from': 'Contract', 'to': 'Permanent'}]
    # The daily job applies it on its day; the month before keeps the old status, the month after has the new one.
    assert apply_due_career_events(datetime.combine(eff, time(1), tzinfo=NPT)) == 1
    assert CareerEvent.objects.get(employee_id=w.sita_id, kind='status_change').status == 'applied'
    assert placed(w, (eff - timedelta(days=1)).isoformat())['workerCategory'] == 'Contract'
    assert placed(w, (eff + timedelta(days=20)).isoformat())['workerCategory'] == 'Permanent'
    assert one("SELECT old_value, new_value FROM employee_field_history WHERE employee_id = %s AND field = 'Job status'",
               [w.sita_id]) == {'old_value': 'Contract', 'new_value': 'Permanent'}


def test_a_future_level_change_is_not_in_force_until_its_day(w):
    hr = Api(w.hr)
    eff = npt_today() + timedelta(days=5)
    assert record(hr, w.sita_id, 'level_change', eff.isoformat(), jobLevel='L5').json()['event']['status'] == 'scheduled'
    assert emp(w.sita_id)['job_level'] == 'L3'
    assert placed(w, (eff + timedelta(days=3)).isoformat())['jobLevel'] == 'L3'
    apply_due_career_events(datetime.combine(eff, time(1), tzinfo=NPT))
    assert emp(w.sita_id)['job_level'] == 'L5'
    assert placed(w, (eff - timedelta(days=1)).isoformat())['jobLevel'] == 'L3'
    assert placed(w, (eff + timedelta(days=3)).isoformat())['jobLevel'] == 'L5'


def test_a_back_dated_change_before_a_later_one_holds_until_that_one(w):
    hr = Api(w.hr)
    assert record(hr, w.sita_id, 'level_change', '2025-06-01', jobLevel='L4').status_code == 201
    assert record(hr, w.sita_id, 'level_change', '2025-01-01', jobLevel='L3B').status_code == 201
    assert periods(w.sita_id, 'job_level') == [(JOINED, date(2025, 1, 1), 'L3'), (date(2025, 1, 1), date(2025, 6, 1), 'L3B'),
                                               (date(2025, 6, 1), None, None)]
    # The record keeps the later change; payroll reads each month as it was.
    assert emp(w.sita_id)['job_level'] == 'L4'
    assert [placed(w, d)['jobLevel'] for d in ('2024-12-31', '2025-03-31', '2025-07-31')] == ['L3', 'L3B', 'L4']


def test_a_transfer_after_a_level_change_carries_the_period_values(w):
    hr = Api(w.hr)
    record(hr, w.sita_id, 'level_change', '2025-06-01', jobLevel='L4')
    br2 = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PKR', 'Pokhara') RETURNING id", [w.company.id])['id'])
    # A branch transfer inside the old-level period splits it; both halves keep their level and job status.
    assert record(hr, w.sita_id, 'transfer', '2025-03-01', branchId=br2).status_code == 201
    assert periods(w.sita_id, 'job_level') == [(JOINED, date(2025, 3, 1), 'L3'), (date(2025, 3, 1), date(2025, 6, 1), 'L3'),
                                               (date(2025, 6, 1), None, None)]
    assert {str(r[2]) for r in periods(w.sita_id, 'worker_category_id')} == {w.contract}
    assert placed(w, '2025-04-30')['jobLevel'] == 'L3' and placed(w, '2025-04-30')['branchId'] == br2


def test_unit_location_and_functional_title_changes(w):
    hr = Api(w.hr)
    assert record(hr, w.sita_id, 'unit_transfer', '2025-02-01', businessUnit='Beverages').status_code == 201
    assert record(hr, w.sita_id, 'location_transfer', '2025-03-01', workLocation='Birgunj plant').status_code == 201
    assert record(hr, w.sita_id, 'functional_title_change', '2025-04-01', functionalTitle='Shift lead').status_code == 201
    e = emp(w.sita_id)
    assert (e['business_unit'], e['work_location'], e['functional_title']) == ('Beverages', 'Birgunj plant', 'Shift lead')
    # Before each date the old unit and location are the period's own; the functional title is the record's only.
    assert periods(w.sita_id, 'business_unit')[0] == (JOINED, date(2025, 2, 1), 'Foods')
    assert periods(w.sita_id, 'work_location')[:2] == [(JOINED, date(2025, 2, 1), 'Head office'),
                                                       (date(2025, 2, 1), date(2025, 3, 1), 'Head office')]
    assert not hasattr(EmployeeAssignment, 'functional_title')
    jan, may = placed(w, '2025-01-31'), placed(w, '2025-05-31')
    assert (jan['businessUnit'], jan['workLocation']) == ('Foods', 'Head office')
    assert (may['businessUnit'], may['workLocation']) == ('Beverages', 'Birgunj plant')
    timeline = {e['kind']: e for e in hr.get(f'/people/{w.sita_id}/career').json()['events']}
    assert timeline['unit_transfer']['category'] == 'transfer'
    assert timeline['unit_transfer']['changes'] == [{'label': 'Unit', 'before': 'Foods', 'after': 'Beverages'}]
    assert timeline['location_transfer']['changes'] == [{'label': 'Location', 'before': 'Head office', 'after': 'Birgunj plant'}]
    assert timeline['functional_title_change']['changes'] == [{'label': 'Functional title', 'before': None, 'after': 'Shift lead'}]
    by_tab = {e['kind'] for e in hr.get(f'/people/{w.sita_id}/career', category='transfer').json()['events']}
    assert {'unit_transfer', 'location_transfer'} <= by_tab and 'functional_title_change' not in by_tab
    history = {r['field'] for r in rows('SELECT field FROM employee_field_history WHERE employee_id = %s', [w.sita_id])}
    assert {'Unit', 'Location', 'Functional title'} <= history


def test_a_future_functional_title_change_sets_the_record_on_its_day(w):
    hr = Api(w.hr)
    execute("UPDATE employee SET functional_title = 'Line lead' WHERE id = %s", [w.sita_id])
    eff = npt_today() + timedelta(days=3)
    r = record(hr, w.sita_id, 'functional_title_change', eff.isoformat(), functionalTitle='Plant lead')
    assert r.json()['event']['status'] == 'scheduled' and emp(w.sita_id)['functional_title'] == 'Line lead'
    apply_due_career_events(datetime.combine(eff, time(1), tzinfo=NPT))
    assert emp(w.sita_id)['functional_title'] == 'Plant lead'
    assert one("SELECT old_value, new_value FROM employee_field_history WHERE employee_id = %s AND field = 'Functional title'",
               [w.sita_id]) == {'old_value': 'Line lead', 'new_value': 'Plant lead'}
    ev = CareerEvent.objects.get(employee_id=w.sita_id, kind='functional_title_change')
    assert ev.before['functional_title'] == 'Line lead'


def test_each_new_event_asks_for_its_value(w):
    hr = Api(w.hr)
    today = npt_today().isoformat()
    for kind, message in (('level_change', 'choose the new level'), ('functional_title_change', 'enter the new functional title'),
                          ('status_change', 'choose the new job status'), ('unit_transfer', 'choose the new unit'),
                          ('location_transfer', 'choose the new location')):
        r = record(hr, w.sita_id, kind, today)
        assert r.status_code == 400 and message in str(r.json()), (kind, r.json())
    other = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'X', 'Other') RETURNING id",
                    [w.other.id])['id'])
    assert record(hr, w.sita_id, 'status_change', today, workerCategoryId=other).status_code == 400


def test_with_maker_checker_each_new_event_waits_on_its_own_chain(w):
    set_safeguards(w.company, maker_checker=True)
    hr = Api(w.hr)
    r = record(hr, w.sita_id, 'unit_transfer', '2025-02-01', businessUnit='Beverages')
    assert r.status_code == 202, r.json()
    inst = one("SELECT id, object_type FROM workflow_instance WHERE object_id = %s", [r.json()['requestId']])
    assert inst['object_type'] == 'unit_transfer'
    assert emp(w.sita_id)['business_unit'] == 'Foods'
    waiting = hr.get('/people/events', state='waiting').json()['events']
    assert waiting[0]['event'] == 'Unit transfer' and waiting[0]['changes'] == [{'label': 'Unit', 'from': 'Foods', 'to': 'Beverages'}]
    assert wf.decide(w.hr2, str(inst['id']), 'approve') == 'approved'
    assert emp(w.sita_id)['business_unit'] == 'Beverages'
    assert CareerEvent.objects.get(employee_id=w.sita_id, kind='unit_transfer').status == 'applied'
    from empora.workflow.flows import REQUEST_TYPE_BY_KEY
    assert [REQUEST_TYPE_BY_KEY[k].label for k in ('level_change', 'functional_title_change', 'status_change', 'location_transfer')] \
        == ['Level change', 'Functional title change', 'Status change', 'Location transfer']


# ---------------------------------------------------------------- reasons (CH-6, AD-13)

REASONS = ('Event,Event Reason\nLevel Change,Promotion\nLevel Change,Re-Appointment\nBranch Transfer,Transfer\n'
           'Department Transfer,Appointment\nResignation,Better opportunity\nResignation,Further studies\n')


def load_reasons(api: Api) -> None:
    r = api.post('/people/event-reasons/import', {'csv': REASONS}).json()
    assert r['applied'] is True and r['added'] == 6, r


def test_rigo_event_names_load_and_a_reason_must_be_chosen_when_the_event_has_reasons(w):
    hr = Api(w.hr)
    load_reasons(hr)
    kinds = {r['kind'] for r in hr.get('/people/event-reasons').json()['reasons']}
    assert kinds == {'level_change', 'transfer', 'separation'}
    today = npt_today().isoformat()
    r = record(hr, w.sita_id, 'level_change', today, jobLevel='L4')
    assert r.status_code == 400 and 'a reason must be chosen' in str(r.json())
    r = record(hr, w.sita_id, 'level_change', today, jobLevel='L4', reason='Because')
    assert r.status_code == 400 and 'choose a reason from the list' in str(r.json())
    promo = next(x for x in hr.get('/people/event-reasons', kind='level_change').json()['reasons'] if x['text'] == 'Promotion')
    r = record(hr, w.sita_id, 'level_change', today, jobLevel='L4', reasonId=promo['id'])
    assert r.status_code == 201 and r.json()['event']['details']['reason'] == 'Promotion'
    # The reason's text works as well as its id; an event with no reasons keeps the typed reason, or none.
    assert record(hr, w.sita_id, 'level_change', today, jobLevel='L5', reason=' re-appointment ').json()['event']['details']['reason'] \
        == 'Re-Appointment'
    assert record(hr, w.sita_id, 'unit_transfer', today, businessUnit='Beverages').status_code == 201
    assert record(hr, w.sita_id, 'location_transfer', today, workLocation='Plant', reason='Plant opened').json()['event']['details'][
        'reason'] == 'Plant opened'
    # A switched-off reason is no longer offered or accepted, and stays on the event it is on.
    hr.patch(f"/people/event-reasons/{promo['id']}", {'active': False})
    assert record(hr, w.sita_id, 'level_change', today, jobLevel='L6', reasonId=promo['id']).status_code == 400
    assert CareerEvent.objects.filter(employee_id=w.sita_id, kind='level_change', details__reason='Promotion').exists()


def test_exits_take_their_reason_from_the_catalogue_and_old_ones_stay_readable(w):
    hr, sita = Api(w.hr), Api(w.sita)
    plus = (npt_today() + timedelta(days=20)).isoformat()
    # An exit recorded before the catalogue had reasons keeps its free-text reason.
    old = hr.post('/lifecycle/exits', {'employeeId': w.peer_id, 'kind': 'resignation', 'lastWorkingDay': plus,
                                       'reasonCategory': 'Better pay'})
    assert old.status_code == 201, old.json()
    load_reasons(hr)
    listed = {x['id']: x for x in hr.get('/lifecycle/exits', status='open').json()['exits']}
    assert listed[old.json()['id']]['reason_category'] == 'Better pay'
    # Editing other fields of that exit leaves the old reason as it is.
    assert hr.patch(f"/lifecycle/exits/{old.json()['id']}", {'reasonCategory': 'Better pay', 'reason': 'Moved'}).status_code == 200
    assert hr.patch(f"/lifecycle/exits/{old.json()['id']}", {'reasonCategory': 'Something else'}).status_code == 400
    # HR must choose one of the separation reasons.
    body = {'employeeId': w.ram_id, 'kind': 'resignation', 'lastWorkingDay': plus}
    r = hr.post('/lifecycle/exits', body)
    assert r.status_code == 400 and 'a reason must be chosen' in str(r.json())
    assert hr.post('/lifecycle/exits', {**body, 'reasonCategory': 'Better pay'}).status_code == 400
    studies = next(x for x in hr.get('/people/event-reasons', kind='separation').json()['reasons'] if x['text'] == 'Further studies')
    ok = hr.post('/lifecycle/exits', {**body, 'reasonId': studies['id']})
    assert ok.status_code == 201, ok.json()
    assert EmployeeExit.objects.get(pk=ok.json()['id']).reason_category == 'Further studies'
    # The employee's own resignation offers the same reasons (optional), and the career form's separation uses them.
    assert sita.get('/people/event-reasons', kind='separation').status_code == 200
    r = sita.post('/lifecycle/exits/resign', {'proposedLastWorkingDay': plus, 'reasonCategory': 'Free text'})
    assert r.status_code == 400
    r = sita.post('/lifecycle/exits/resign', {'proposedLastWorkingDay': plus, 'reasonCategory': 'better opportunity'})
    assert r.status_code == 201, r.json()
    assert EmployeeExit.objects.get(pk=r.json()['id']).reason_category == 'Better opportunity'


def test_a_separation_from_the_career_form_keeps_the_catalogue_reason_on_the_exit(w):
    hr = Api(w.hr)
    load_reasons(hr)
    plus = (npt_today() + timedelta(days=20)).isoformat()
    r = record(hr, w.peer_id, 'separation', plus, separationType='resignation')
    assert r.status_code == 400 and 'a reason must be chosen' in str(r.json())
    r = hr.post(f'/people/{w.peer_id}/career', {'kind': 'separation', 'effectiveDate': plus, 'note': 'Leaving for Canada',
                                                 'details': {'separationType': 'resignation', 'reason': 'Further studies'}})
    assert r.status_code == 201, r.json()
    x = EmployeeExit.objects.get(pk=r.json()['exitId'])
    assert (x.reason_category, x.reason) == ('Further studies', 'Leaving for Canada')


def test_a_mass_event_takes_its_reason_from_the_catalogue(w):
    hr = Api(w.hr)
    load_reasons(hr)
    rows_ = [{'employeeId': w.sita_id, 'details': {'jobLevel': 'L4'}}, {'employeeId': w.peer_id, 'details': {'jobLevel': 'L4'}}]
    eff = npt_today().isoformat()
    assert hr.post('/people/career-batches', {'kind': 'level_change', 'reason': 'Free text', 'effectiveDate': eff,
                                              'rows': rows_}).status_code == 400
    b = hr.post('/people/career-batches', {'kind': 'level_change', 'effectiveDate': eff, 'rows': rows_}).json()
    # A draft may wait for its reason; submitting asks for it.
    s = hr.post(f"/people/career-batches/{b['id']}/submit")
    assert s.status_code == 400 and 'a reason must be chosen' in str(s.json())
    re_app = next(x for x in hr.get('/people/event-reasons', kind='level_change').json()['reasons'] if x['text'] == 'Re-Appointment')
    saved = hr.put(f"/people/career-batches/{b['id']}", {'kind': 'level_change', 'reasonId': re_app['id'], 'effectiveDate': eff,
                                                          'rows': rows_})
    assert saved.status_code == 200 and saved.json()['reason'] == 'Re-Appointment'
    s = hr.post(f"/people/career-batches/{b['id']}/submit")
    assert s.status_code == 200, s.json()
    evs = CareerEvent.objects.filter(kind='level_change', employee_id__in=[w.sita_id, w.peer_id])
    assert evs.count() == 2 and {e.details['reason'] for e in evs} == {'Re-Appointment'}
    assert emp(w.peer_id)['job_level'] == 'L4'


def test_a_mass_event_csv_reads_the_new_events_columns(w):
    hr = Api(w.hr)
    b = hr.post('/people/career-batches', {'kind': 'status_change', 'effectiveDate': npt_today().isoformat()}).json()
    tpl = hr.get('/people/career-batches/template.csv', kind='status_change')
    assert tpl.content.decode().splitlines()[0].lstrip('﻿') == 'Employee code,Job status,Note'
    up = hr.post(f"/people/career-batches/{b['id']}/rows.csv", {'csv': 'Employee code,Job status,Note\nE001,PER,\nE002,Nope,\n'})
    assert up.status_code == 200, up.json()
    assert up.json()['added'] == 1 and 'no job status "Nope"' in up.json()['problems'][0]['message']
    assert up.json()['batch']['rows'][0]['details'] == {'workerCategoryId': w.permanent}
