"""
Rehire from Exits (EV-11), as RigoHR's Re-Hire works: offered only on a completed separation that is not already
rehired or rehire-requested; the form takes the appointment (rehire date, letter number and date) and the new job
placement (level, job title, job status, branch, department, location). Applying it makes the person active again from
the rehire date (they can sign in), opens their new placement and marks the exit "Rehired" with the date. It is a
career rehire event, so maker-checker applies and a later date is scheduled.
"""
from datetime import datetime, time, timedelta, timezone

import pytest

from empora.core.clock import npt_today
from empora.core.errors import UnauthorizedError
from empora.db.models import CareerEvent, Employee, EmployeeAssignment, EmployeeExit
from empora.people.career import apply_due_career_events
from tests.people.conftest import Api, build_world
from tests.support.sql import one
from tests.web.factories import set_safeguards


def plus(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


@pytest.fixture
def w(db):
    w = build_world(join_days_ago=400)
    cid = w.company.id
    w.designation = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'OFF', 'Officer') RETURNING id",
                            [cid])['id'])
    w.dept = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'PRD', 'Production') "
                     "RETURNING id", [cid])['id'])
    w.sub = str(one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'section', 'PKG', 'Packing', %s) "
                    "RETURNING id", [cid, w.dept])['id'])
    w.category = str(one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'PERM', 'Permanent') RETURNING id",
                         [cid])['id'])
    return w


@pytest.fixture
def hr(w):
    return Api(w.hr)


def left(w, hr, employee_id: str, days_ago: int = 10) -> str:
    """Record an exit that ended `days_ago` and complete it."""
    r = hr.post('/lifecycle/exits', {'employeeId': employee_id, 'kind': 'resignation', 'lastWorkingDay': plus(-days_ago)})
    assert r.status_code == 201, r.json()
    exit_id = r.json()['id']
    assert hr.post(f'/lifecycle/exits/{exit_id}/complete', {'skipOpenTasks': True}).status_code == 200
    return exit_id


def placement(w, **extra) -> dict:
    return {'jobLevel': 'Officer', 'designationId': w.designation, 'workerCategoryId': w.category, 'branchId': w.branch_id,
            'orgUnitId': w.sub, 'workLocation': 'Birgunj plant', 'letterNumber': '12/083', 'letterDate': plus(-2), **extra}


def exit_row(hr, exit_id: str) -> dict:
    rows = hr.get('/lifecycle/exits', status='completed').json()['exits']
    return next(r for r in rows if r['id'] == exit_id)


def test_a_completed_exit_is_rehired_with_the_new_placement_and_the_person_signs_in_again(w, hr):
    r = hr.post('/lifecycle/exits', {'employeeId': w.sita_id, 'kind': 'resignation', 'lastWorkingDay': plus(-10)})
    exit_id = r.json()['id']
    # Not offered before the exit is completed.
    form = hr.get(f'/lifecycle/exits/{exit_id}/rehire').json()
    assert form['canRehire'] is False and 'completed' in form['reason']
    assert hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w)}).status_code == 409
    assert hr.post(f'/lifecycle/exits/{exit_id}/complete', {'skipOpenTasks': True}).status_code == 200
    with pytest.raises(UnauthorizedError):
        Api(w.sita)

    form = hr.get(f'/lifecycle/exits/{exit_id}/rehire').json()
    assert form['canRehire'] is True and form['defaults']['branchId'] == w.branch_id
    assert form['categories'] == [{'id': w.category, 'name': 'Permanent'}]
    # RigoHR's required fields; the rehire date comes after the last working day.
    assert hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w, jobLevel=None)}).status_code == 400
    r = hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w, workerCategoryId=None)})
    assert r.status_code == 400 and 'job status' in r.json()['error']
    r = hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(-10), **placement(w)})
    assert r.status_code == 400 and 'after the last working day' in r.json()['error']

    r = hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w), 'note': 'Back for the season'})
    assert r.status_code == 201, r.json()
    assert r.json()['kind'] == 'rehire' and r.json()['status'] == 'applied'
    e = Employee.objects.get(pk=w.sita_id)
    assert (e.status, e.exit_date, e.job_level, e.work_location, str(e.designation_ref_id)) == (
        'active', None, 'Officer', 'Birgunj plant', w.designation)
    a = EmployeeAssignment.objects.get(employee_id=w.sita_id, valid__contains=npt_today())
    assert a.valid.lower == npt_today()
    assert (str(a.branch_id), str(a.org_unit_id), str(a.worker_category_id)) == (w.branch_id, w.sub, w.category)
    assert EmployeeExit.objects.get(pk=exit_id).rehired_on == npt_today()
    row = exit_row(hr, exit_id)
    assert row['rehired_on'] == plus(0) and row['rehire_pending'] is False

    # They can sign in again; the career history shows the rehire and its placement.
    assert Api(w.sita).get('/lifecycle/exits/mine').status_code == 200
    ev = next(x for x in hr.get(f'/people/{w.sita_id}/career').json()['events'] if x['kind'] == 'rehire')
    assert 'level Officer' in ev['summary'] and 'Permanent' in ev['summary'] and 'letter 12/083' in ev['summary']

    # Rehire is offered once.
    form = hr.get(f'/lifecycle/exits/{exit_id}/rehire').json()
    assert form['canRehire'] is False and 'rehired' in form['reason']
    assert hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(1), **placement(w)}).status_code == 409


def test_with_maker_checker_the_rehire_waits_for_a_second_hr_user(w, hr):
    exit_id = left(w, hr, w.peer_id)
    set_safeguards(w.company, maker_checker=True)
    r = hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w)})
    assert r.status_code == 202 and r.json()['pending'] is True
    assert Employee.objects.get(pk=w.peer_id).status == 'exited'
    assert exit_row(hr, exit_id)['rehire_pending'] is True
    assert hr.get(f'/lifecycle/exits/{exit_id}/rehire').json()['canRehire'] is False
    assert hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w)}).status_code == 409

    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'rehire' AND object_id = %s", [r.json()['requestId']])['id']
    assert hr.post(f'/workflow/{inst}/approve').status_code == 403
    assert Api(w.hr2).post(f'/workflow/{inst}/approve').status_code == 200
    assert Employee.objects.get(pk=w.peer_id).status == 'active'
    assert EmployeeExit.objects.get(pk=exit_id).rehired_on == npt_today()
    assert CareerEvent.objects.filter(employee_id=w.peer_id, kind='rehire', status='applied').count() == 1


def test_a_later_rehire_date_is_scheduled_and_applied_on_the_day(w, hr):
    exit_id = left(w, hr, w.peer_id)
    r = hr.post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(5), **placement(w)})
    assert r.status_code == 201 and r.json()['status'] == 'scheduled'
    assert Employee.objects.get(pk=w.peer_id).status == 'exited'
    assert exit_row(hr, exit_id)['rehire_pending'] is True and exit_row(hr, exit_id)['rehired_on'] is None
    day = datetime.combine(npt_today() + timedelta(days=5), time(6, 0), tzinfo=timezone.utc)
    assert apply_due_career_events(day) == 1
    assert Employee.objects.get(pk=w.peer_id).status == 'active'
    assert EmployeeExit.objects.get(pk=exit_id).rehired_on.isoformat() == plus(5)


def test_only_hr_rehires(w, hr):
    exit_id = left(w, hr, w.peer_id)
    assert Api(w.ram).get(f'/lifecycle/exits/{exit_id}/rehire').status_code in (403, 404)
    assert Api(w.ram).post(f'/lifecycle/exits/{exit_id}/rehire', {'rehireDate': plus(0), **placement(w)}).status_code in (403, 404)
