"""
Hiring access scoping (WP9; docs/security/remediation/WP9-scoping.md): a manager of the job's department follows its
hiring read-only (SEC-A-09, SEC-A-27 note 10), rejecting a candidate with an open offer is for those who decide on
the offer (SEC-A-09), a candidate's other applications and others' request justifications stay with the people who
hire for them (note 10), and an interview panel member sees the candidate only around a live interview (SEC-A-23).
"""
from datetime import datetime, timedelta, timezone

import pytest

from empora.hiring import services as hiring
from tests.support.sql import execute, one
from tests.web.factories import make_employee, make_user

from .world import World, future, status


@pytest.fixture
def w(db):
    w = World.run('step_panel')
    w.dept_emp = make_employee(w.co, code='E010', name='Hari Department', org_unit=w.unit)
    w.dept = make_user(w.co, roles=['manager'], employee=w.dept_emp)     # manages the department, not this job
    return w


def test_a_department_manager_follows_the_job_read_only(w):
    assert hiring.get_job(w.dept, w.job_id)['access'] == 'view'
    assert hiring.board(w.dept, w.job_id)['access'] == 'view' and hiring.board(w.ram, w.job_id)['access'] == 'manage'
    d = hiring.application_detail(w.dept, w.app_id)
    assert d['access'] == 'view' and d['events'] and len(d['scorecards']) == 2      # reads what the job's managers read
    for fn, args in [(hiring.move_application, ({'stage': 'Screening'},)), (hiring.update_application, ({'rating': 1},)),
                     (hiring.add_note, ({'body': 'Not for me to say.'},)), (hiring.reject_application, ({'reason': 'Not the right fit', 'notifyCandidate': False},)),
                     (hiring.schedule_interview, ({'date': future(4), 'time': '10:00', 'mode': 'video', 'panel': [w.ram.id]},))]:
        assert status(fn, w.dept, w.app_id, *args) == 403, fn.__name__
    assert status(hiring.update_interview, w.dept, w.interview_id, {'status': 'cancelled'}) == 403
    assert one('SELECT status, stage FROM hiring_application WHERE id = %s', [w.app_id]) == {'status': 'active', 'stage': 'Interview'}
    # The hiring manager still runs the pipeline.
    assert status(hiring.add_note, w.ram, w.app_id, {'body': 'Strong second round.'}, ok=201) == 201


def test_rejecting_a_candidate_with_an_open_offer_is_for_those_who_decide_on_it(w):
    w.step_offer()                                                           # an approved offer the candidate accepted
    creator = make_user(w.co, roles=['manager'], name='Former Recruiter')
    execute('UPDATE hiring_job SET created_by = %s WHERE id = %s', [creator.id, w.job_id])
    assert hiring.board(creator, w.job_id)['access'] == 'manage'           # created it, but is not its hiring manager
    assert status(hiring.reject_application, creator, w.app_id, {'reason': 'Changed our mind', 'notifyCandidate': False}) == 409
    assert one('SELECT status FROM hiring_offer WHERE id = %s', [w.offer_id])['status'] == 'accepted'
    assert status(hiring.reject_application, w.ram, w.app_id, {'reason': 'Budget withdrawn', 'notifyCandidate': False}) == 200
    assert one('SELECT status FROM hiring_offer WHERE id = %s', [w.offer_id])['status'] == 'withdrawn'


def test_other_applications_and_others_justifications_stay_with_who_hires_for_them(w):
    other_unit = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'FIN', 'Finance') "
                         "RETURNING id", [w.co.id])['id'])
    job2 = hiring.create_job(w.hr, {'title': 'Accountant', 'description': 'Keeps the books of the payments business.',
                                    'orgUnitId': other_unit})
    hiring.publish_job(w.hr, job2)
    hiring.add_candidate(w.hr, job2, {'name': 'Anita Gurung', 'email': one(
        'SELECT c.email FROM hiring_application a JOIN hiring_candidate c ON c.id = a.candidate_id WHERE a.id = %s',
        [w.app_id])['email'], 'source': 'referral'})
    assert len(hiring.application_detail(w.hr, w.app_id)['otherApplications']) == 1
    assert hiring.application_detail(w.ram, w.app_id)['otherApplications'] == []          # ram does not hire for job2
    mine = next(a for a in hiring.board(w.ram, w.job_id)['applications'] if a['id'] == w.app_id)
    theirs = next(a for a in hiring.board(w.hr, w.job_id)['applications'] if a['id'] == w.app_id)
    assert (mine['other_applications'], theirs['other_applications']) == (0, 1)
    # The department's hiring requests: listed for its managers, the justification only for whoever raised it and HR.
    req = next(r for r in hiring.list_requisitions(w.dept) if str(r['id']) == w.req_id)
    assert req['justification'] is None and req['title'] == 'Backend engineer'
    assert hiring.get_requisition(w.dept, w.req_id)['justification'] is None
    assert hiring.get_requisition(w.ram, w.req_id)['justification'] == 'New payments project starting next quarter.'
    assert hiring.get_requisition(w.hr, w.req_id)['justification'] == 'New payments project starting next quarter.'


def _starts(interview_id: str, days: float, status_: str = 'scheduled') -> None:
    execute('UPDATE hiring_interview SET starts_at = %s, status = %s WHERE id = %s',
            [datetime.now(timezone.utc) + timedelta(days=days), status_, interview_id])


def test_panel_access_lasts_only_around_a_live_interview(w):
    cv = f'/api/v1/hiring/applications/{w.app_id}/cv'
    assert hiring.application_detail(w.mgr2, w.app_id)['access'] == 'panel'
    _starts(w.interview_id, 20)                                            # too far ahead
    assert status(hiring.application_detail, w.mgr2, w.app_id) == 404
    _starts(w.interview_id, -10, 'completed')                              # recently held: scorecards still to write
    assert hiring.application_detail(w.mgr2, w.app_id)['access'] == 'panel'
    _starts(w.interview_id, -15, 'completed')                              # long past
    assert status(hiring.application_detail, w.mgr2, w.app_id) == 404 and w.client(w.mgr2).get(cv).status_code == 404
    _starts(w.interview_id, 2, 'cancelled')
    assert status(hiring.application_detail, w.mgr2, w.app_id) == 404 and w.client(w.mgr2).get(cv).status_code == 404
    _starts(w.interview_id, 2)
    assert hiring.application_detail(w.mgr2, w.app_id)['access'] == 'panel'
    hiring.reject_application(w.hr, w.app_id, {'reason': 'Another candidate', 'notifyCandidate': False})
    assert status(hiring.application_detail, w.mgr2, w.app_id) == 404 and w.client(w.mgr2).get(cv).status_code == 404
