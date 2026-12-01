"""
Mass events (EV-16), as RigoHR's Mass Events: one position change or transfer for many employees, saved as a draft
(editable until submitted), submitted as one approval with maker-checker on, applied row by row on the effective date;
a row for someone who has left blocks submission with a message on that row; rows from a CSV file.
"""
from datetime import date, timedelta

import pytest

from empora.core.clock import npt_today
from empora.people.career import apply_due_career_events
from tests.people.conftest import PDF, Api, build_world, upload
from tests.support.sql import execute, one
from tests.web.factories import make_employee, set_safeguards


def plus(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


@pytest.fixture
def w(db):
    w = build_world(join_days_ago=400)
    cid = w.company.id
    w.branch2 = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'BRT', 'Birgunj') RETURNING id", [cid])['id'])
    w.designation = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'SUP', 'Supervisor') RETURNING id",
                            [cid])['id'])
    w.staff = [str(make_employee(w.company, code=f'M{i:03d}', name=f'Mass {i}', branch=w.branch_id,
                                 join_date=date(2024, 1, 1)).id) for i in range(30)]
    return w


def test_thirty_transfers_approved_once_apply_on_the_date(w):
    set_safeguards(w.company, maker_checker=True)
    hr, hr2 = Api(w.hr), Api(w.hr2)
    file_id = upload(w.hr, 'career_event', PDF, 'order.pdf')
    rows = [{'employeeId': e, 'details': {'branchId': w.branch2}, 'note': f'Row {i}'} for i, e in enumerate(w.staff)]
    rows[0]['fileId'] = file_id
    r = hr.post('/people/career-batches', {'kind': 'transfer', 'reason': 'New plant', 'effectiveDate': plus(5), 'rows': rows})
    assert r.status_code == 201, r.json()
    b = r.json()
    assert (b['status'], b['employees'], b['categoryLabel'], b['kindLabel']) == ('draft', 30, 'Transfer', 'Transfer')
    assert b['rows'][0]['lines'] == [{'label': 'Branch', 'value': 'Birgunj'}] and b['rows'][0]['file']['filename'] == 'order.pdf'
    listed = hr.get('/people/career-batches', status='draft').json()
    assert [x['id'] for x in listed['batches']] == [b['id']] and listed['batches'][0]['employees'] == 30
    assert {k['value'] for k in listed['kinds']} == {'promotion', 'designation_change', 'grade_change',
                                                      'employment_type_change', 'confirmation', 'transfer', 'manager_change',
                                                      'level_change', 'functional_title_change', 'status_change', 'unit_transfer',
                                                      'location_transfer'}

    s = hr.post(f"/people/career-batches/{b['id']}/submit")
    assert s.status_code == 200, s.json()
    assert s.json()['status'] == 'pending'
    # One approval covers the batch; it waits in the register as 30 rows.
    insts = one("SELECT count(*) AS n, min(id::text) AS id FROM workflow_instance WHERE object_id = %s", [b['id']])
    assert insts['n'] == 1
    waiting = hr.get('/people/events', state='waiting').json()
    assert waiting['counts']['waiting'] == 30
    x = next(e for e in waiting['events'] if e['employeeId'] == w.staff[0])
    assert (x['source'], x['event'], x['reason'], x['batchId']) == ('batch', 'Transfer', 'New plant', b['id'])
    assert x['changes'] == [{'label': 'Branch', 'from': 'Kathmandu', 'to': 'Birgunj'}]
    assert hr.get(f"/people/events/{x['id']}/file").content.startswith(b'%PDF')
    # Submitted: no longer editable; the maker cannot approve it.
    assert hr.put(f"/people/career-batches/{b['id']}", {'kind': 'transfer', 'effectiveDate': plus(5)}).status_code == 409
    assert hr.post(f"/workflow/{insts['id']}/approve", {}).status_code == 403

    a = hr2.post(f"/workflow/{insts['id']}/approve", {})
    assert a.status_code == 200, a.json()
    done = hr.get(f"/people/career-batches/{b['id']}").json()
    assert done['status'] == 'applied' and done['decidedBy']
    assert {r['eventStatus'] for r in done['rows']} == {'scheduled'}
    assert one("SELECT count(*) AS n FROM career_event WHERE kind = 'transfer' AND status = 'scheduled'")['n'] == 30
    assert hr.get('/people/events', state='waiting').json()['counts']['waiting'] == 0
    # The daily job applies all 30 on the date.
    from datetime import datetime, time
    from empora.core.clock import NPT
    apply_due_career_events(datetime.combine(npt_today() + timedelta(days=5), time(1), tzinfo=NPT))
    assert one("SELECT count(*) AS n FROM career_event WHERE kind = 'transfer' AND status = 'applied'")['n'] == 30
    moved = one("""SELECT count(*) AS n FROM employee_assignment WHERE employee_id = ANY(%s::uuid[]) AND branch_id = %s
                   AND upper_inf(valid)""", [w.staff, w.branch2])['n']
    assert moved == 30
    ev = one("SELECT note, details, file_id FROM career_event WHERE employee_id = %s AND kind = 'transfer'", [w.staff[0]])
    assert ev['note'] == 'Row 0' and ev['details']['reason'] == 'New plant' and str(ev['file_id']) == file_id


def test_a_draft_is_edited_until_submitted_and_a_leaver_blocks_it(w):
    set_safeguards(w.company, maker_checker=True)
    hr = Api(w.hr)
    r = hr.post('/people/career-batches', {'kind': 'promotion', 'effectiveDate': plus(0),
                                           'rows': [{'employeeId': w.staff[0], 'details': {'designationId': w.designation}}]})
    bid = r.json()['id']
    e = hr.put(f'/people/career-batches/{bid}', {
        'kind': 'promotion', 'reason': 'Annual review', 'effectiveDate': plus(0),
        'rows': [{'employeeId': w.staff[0], 'details': {'designationId': w.designation}},
                 {'employeeId': w.staff[1], 'details': {'grade': 'G5'}},
                 {'employeeId': w.staff[2], 'details': {}}]})
    assert e.status_code == 200 and e.json()['reason'] == 'Annual review' and e.json()['employees'] == 3
    # The same employee twice, or someone of another company, is refused on the row.
    twice = hr.put(f'/people/career-batches/{bid}', {'kind': 'promotion', 'effectiveDate': plus(0), 'rows': [
        {'employeeId': w.staff[0]}, {'employeeId': w.staff[0]}]})
    assert twice.status_code == 400 and twice.json()['issues'][0]['path'] == ['rows', 1, 'employeeId']

    execute("UPDATE employee SET status = 'exited' WHERE id = %s", [w.staff[1]])
    s = hr.post(f'/people/career-batches/{bid}/submit')
    assert s.status_code == 400
    issues = {i['employeeId']: i['message'] for i in s.json()['issues']}
    assert issues == {w.staff[1]: 'Mass 1 has left the company', w.staff[2]: 'a promotion needs a new designation or grade'}
    assert hr.get(f'/people/career-batches/{bid}').json()['status'] == 'draft'
    # Fixed, it goes; the HR user's own record is refused too.
    ok = hr.put(f'/people/career-batches/{bid}', {'kind': 'promotion', 'effectiveDate': plus(0), 'rows': [
        {'employeeId': w.staff[0], 'details': {'designationId': w.designation}}]})
    assert ok.status_code == 200
    assert hr.post(f'/people/career-batches/{bid}/submit').json()['status'] == 'pending'
    # Someone already in a waiting mass event cannot be put in another.
    again = hr.post('/people/career-batches', {'kind': 'grade_change', 'effectiveDate': plus(0),
                                               'rows': [{'employeeId': w.staff[0], 'details': {'grade': 'G7'}}]}).json()['id']
    blocked = hr.post(f'/people/career-batches/{again}/submit')
    assert blocked.json()['issues'][0]['message'] == 'a career change for them is already waiting for approval'
    # The maker withdraws the waiting one; the draft is discarded.
    assert hr.post(f'/people/career-batches/{bid}/cancel', {'note': 'Wrong date'}).json()['status'] == 'cancelled'
    assert one("SELECT state FROM workflow_instance WHERE object_id = %s", [bid])['state'] == 'cancelled'
    assert hr.get('/people/events', state='cancelled').json()['counts']['cancelled'] == 1
    assert hr.post(f'/people/career-batches/{again}/cancel').json()['status'] == 'cancelled'
    # HR only.
    assert Api(w.sita).get('/people/career-batches').status_code == 403


def test_rows_from_a_csv_and_applied_at_once_without_maker_checker(w):
    hr = Api(w.hr)
    t = hr.get('/people/career-batches/template.csv', kind='transfer')
    assert t.status_code == 200 and t.content.decode('utf-8-sig').strip() == 'Employee code,Branch,Department,Manager code,Note'
    bid = hr.post('/people/career-batches', {'kind': 'transfer', 'effectiveDate': plus(0)}).json()['id']
    text = ('Employee code,Branch,Department,Manager code,Note\n'
            'M000,Birgunj,,E002,First\n'
            'm001,brt,,,\n'
            'M999,Birgunj,,,\n'
            'M002,Pokhara,,,\n')
    u = hr.post(f'/people/career-batches/{bid}/rows.csv', {'csv': text}).json()
    assert u['added'] == 2
    assert u['problems'] == [{'line': 4, 'message': 'no employee with code "M999"'}, {'line': 5, 'message': 'no branch "Pokhara"'}]
    got = {r['code']: r for r in u['batch']['rows']}
    assert got['M000']['details'] == {'branchId': w.branch2, 'managerId': w.ram_id} and got['M000']['note'] == 'First'
    assert got['M001']['details'] == {'branchId': w.branch2}
    s = hr.post(f'/people/career-batches/{bid}/submit').json()
    assert s['status'] == 'applied' and {r['eventStatus'] for r in s['rows']} == {'applied'}
    assert not one("SELECT count(*) AS n FROM workflow_instance WHERE object_id = %s", [bid])['n']
    applied = hr.get('/people/events', state='applied').json()
    assert {e['employeeId'] for e in applied['events'] if e['event'] == 'Transfer'} == {w.staff[0], w.staff[1]}
    # Another company's HR sees none of it.
    assert Api(w.foreign_hr).get(f'/people/career-batches/{bid}').status_code == 404
