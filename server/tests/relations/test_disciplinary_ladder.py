"""
The disciplinary ladder (CH-18), as RigoHR's Disciplinary Action and Disciplinary Stages: a case moves Counselling,
Verbal warning, Written warning (First, Second), Take action and Close, each step with its date, people and note; Stop
promotions blocks a promotion until its end date; termination still needs a show-cause notice and its reply period;
the list has RigoHR's tabs with counts and its filters; a new case has a title, reported by, notify to and a file.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.db import transaction

from empora.core.clock import npt_today
from empora.core.errors import ConflictError
from empora.people.career import record_career_event
from empora.relations import ladder
from tests.support.sql import execute, one
from tests.web.factories import set_safeguards

from .conftest import PDF_DATA_URL
from .test_api_relations import Api


def _day(n: int = 0) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


def _stage(w, code: str) -> str:
    return next(s['id'] for s in Api(w.hr).get('/disciplinary/stages').json()['stages'] if s['code'] == code)


def _open(w, **extra) -> str:
    r = Api(w.hr).post('/disciplinary', {'employeeId': str(w.sita_e.id), 'category': 'attendance', 'incidentDate': _day(-3),
                                         'incident': 'Absent without notice for three days', **extra})
    assert r.status_code == 201, r.content
    return r.json()['id']


def _step(w, cid: str, **body):
    return Api(w.hr).post(f'/disciplinary/{cid}/steps', {'date': _day(), 'note': 'Discussed with the employee', **body})


def test_a_case_climbs_the_ladder_and_stop_promotions_blocks_a_promotion(world):
    from empora.files.service import upload
    w = world
    sita = str(w.sita_e.id)
    execute("UPDATE employee SET job_level = 'Officer', designation = 'Clerk' WHERE id = %s", [sita])
    f = upload(w.hr, {'purpose': 'career_event', 'filename': 'report.pdf', 'dataUrl': PDF_DATA_URL})
    sent = one("SELECT count(*)::int AS n FROM notification_outbox WHERE template = 'relations.disciplinary.notify'")['n']
    cid = _open(w, title='Repeated absence', reportedById=str(w.ram_e.id), notifyTo=[str(w.ram_e.id)], fileId=f['id'])
    # The people named in Notify to are told a case was opened (not what it says).
    assert one("SELECT count(*)::int AS n FROM notification_outbox WHERE template = 'relations.disciplinary.notify'")['n'] == sent + 1
    k = Api(w.hr).get(f'/disciplinary/{cid}').json()
    assert (k['case']['title'], k['case']['ladder'], k['case']['reportedByName']) == ('Repeated absence', 'open', 'Ram Thapa')
    assert k['case']['file']['filename'] == 'report.pdf' and k['steps'] == []
    assert Api(w.hr).get(f"/disciplinary/{cid}/files/{f['id']}").status_code == 200
    assert Api(w.other_hr).get(f"/disciplinary/{cid}/files/{f['id']}").status_code == 404
    assert Api(w.hr).post('/disciplinary', {'employeeId': sita, 'category': 'attendance', 'incidentDate': _day(-1), 'incident': 'x',
                                            'notifyTo': [str(w.other_hr.id)]}).status_code == 400

    # Counselling, verbal warning, written warnings (First, Second), each with its date, people and note.
    assert _step(w, cid, kind='counselling', by='Line manager').status_code == 201
    assert _step(w, cid, kind='verbal', by='Ram Thapa').status_code == 201
    assert _step(w, cid, kind='written', level=1).json() == {'error': 'choose how the warning was delivered'}
    assert _step(w, cid, kind='written', level=4, delivery='email').status_code == 400
    assert _step(w, cid, kind='written', level=1, delivery='email', by='HR One').status_code == 201
    assert _step(w, cid, kind='written', level=2, delivery='in_person', note='Second warning handed over').status_code == 201
    assert _step(w, cid, kind='verbal', date=_day(1)).status_code == 400
    got = Api(w.hr).get(f'/disciplinary/{cid}').json()
    assert got['case']['ladder'] == 'written'
    assert [s['label'] for s in got['steps']] == ['Counselling', 'Verbal warning', 'Written warning (First)',
                                                    'Written warning (Second)']
    assert got['steps'][1]['by'] == 'Ram Thapa' and got['steps'][3]['note'] == 'Second warning handed over'
    assert got['steps'][2]['deliveryLabel'] == 'E-mail'
    # The tabs and RigoHR's filters.
    listed = Api(w.hr).get('/disciplinary', ladder='written').json()
    assert [c['id'] for c in listed['cases']] == [cid] and listed['counts']['written'] == 1 and listed['counts']['open'] == 0
    assert Api(w.hr).get('/disciplinary', ladder='open').json()['cases'] == []
    assert len(Api(w.hr).get('/disciplinary', ladder='written', level='officer', designation='cler', title='absence').json()['cases']) == 1
    assert Api(w.hr).get('/disciplinary', ladder='written', title='theft').json()['cases'] == []
    assert Api(w.hr).get('/disciplinary', ladder='written', **{'from': _day(1)}).json()['cases'] == []
    assert len(Api(w.hr).get('/disciplinary', ladder='written', **{'from': _day(), 'to': _day()}).json()['cases']) == 1

    # Take action: Stop promotions is a punishment, so it needs the show-cause notice first (or HR's confirmation).
    stop = _stage(w, 'stop_promotion')
    action = {'kind': 'action', 'stageId': stop, 'effectiveFrom': _day(-1), 'effectiveTo': _day(30), 'by': 'General manager'}
    assert _step(w, cid, kind='action', stageId=stop).status_code == 400
    refused = _step(w, cid, **action)
    assert refused.status_code == 409 and 'show-cause notice' in refused.json()['error']
    # Termination stays with Decide (the notice, its reply period and the exit).
    assert _step(w, cid, **{**action, 'stageId': _stage(w, 'termination')}).status_code == 409
    assert _step(w, cid, **action, force=True).status_code == 201
    assert Api(w.hr).get(f'/disciplinary/{cid}').json()['case']['ladder'] == 'action'
    # A promotion for her is refused until the end date, with the case named; a grade change without a grade stop is not.
    d = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'SUP', 'Supervisor') RETURNING id", [w.co.id])['id'])
    with pytest.raises(ConflictError, match='Promotions are stopped for this employee until .*disciplinary case D-'):
        with transaction.atomic():
            record_career_event(company_id=str(w.co.id), employee_id=sita, kind='promotion', effective_date=npt_today(),
                                details={'designationId': d})
    ladder.assert_not_blocked(str(w.co.id), sita, 'promotion', {}, date.fromisoformat(_day(31)))
    ladder.assert_not_blocked(str(w.co.id), sita, 'grade_change', {'grade': '5'}, npt_today())
    # Decide cannot apply a dated block without its dates.
    bad = Api(w.hr).post(f'/disciplinary/{cid}/decide', {'stageId': stop, 'note': 'Stopped', 'force': True})
    assert bad.status_code == 400 and 'Take action' in bad.json()['error']

    # Close decides the case with the action taken; the block stays until its end date.
    closed = _step(w, cid, kind='close', note='Promotions stopped for a month')
    assert closed.status_code == 200 and closed.json() == {'ok': True}
    got = Api(w.hr).get(f'/disciplinary/{cid}').json()
    assert got['case']['status'] == 'decided' and got['case']['stageName'] == 'Stop promotions' and got['case']['ladder'] == 'closed'
    assert got['steps'][-1]['label'] == 'Close'
    with pytest.raises(ConflictError, match='Promotions are stopped'):
        ladder.assert_not_blocked(str(w.co.id), sita, 'promotion', {}, npt_today())
    assert _step(w, cid, kind='verbal').status_code == 409
    # Only HR, and only this company's.
    assert Api(w.sita).post(f'/disciplinary/{cid}/steps', {'kind': 'verbal', 'date': _day(), 'note': 'x'}).status_code == 403
    assert Api(w.other_hr).post(f'/disciplinary/{cid}/steps', {'kind': 'verbal', 'date': _day(), 'note': 'x'}).status_code == 404


def test_withdraw_closes_the_ladder_and_close_waits_for_a_second_hr_user(world):
    w = world
    a = _open(w)
    assert Api(w.hr).post(f'/disciplinary/{a}/withdraw', {'reason': 'Reported in error'}).json() == {'ok': True}
    got = Api(w.hr).get(f'/disciplinary/{a}').json()
    assert got['case']['ladder'] == 'closed' and [s['kind'] for s in got['steps']] == ['close']

    set_safeguards(w.co, maker_checker=True)
    b = _open(w)
    assert _step(w, b, kind='counselling').status_code == 201
    r = _step(w, b, kind='close', note='Counselled; nothing further')
    assert r.status_code == 202 and r.json()['pending'] is True
    k = Api(w.hr).get(f'/disciplinary/{b}').json()['case']
    assert k['status'] == 'open' and k['ladder'] == 'counselling' and k['pendingDecision']
    assert _step(w, b, kind='verbal').status_code == 409


def test_the_stage_names_and_written_levels_are_settings(world):
    w = world
    got = Api(w.hr).get('/disciplinary/stages').json()
    assert got['ladder'] == {'names': {'counselling': 'Counselling', 'verbal': 'Verbal warning', 'written': 'Written warning',
                                       'action': 'Take action'}, 'writtenLevels': ['First', 'Second', 'Third']}
    assert {s['code']: s['effect'] for s in got['stages']}['grade_stop'] == 'grade_stop'
    body = [{'id': s['id'], 'code': s['code'], 'name': s['name'], 'severity': s['severity'], 'effect': s['effect'],
             'letterTemplateCode': s['letter_template_code'], 'active': s['active']} for s in got['stages']]
    new = {'names': {'counselling': 'Counselling', 'verbal': 'Oral warning', 'written': 'Written warning', 'action': 'Take action'},
           'writtenLevels': ['First', 'Final']}
    assert Api(w.hr).put('/disciplinary/stages', {'stages': body, 'ladder': new}).json() == {'ok': True}
    assert Api(w.hr).get('/disciplinary/stages').json()['ladder'] == new
    cid = _open(w)
    assert _step(w, cid, kind='verbal').status_code == 201
    assert _step(w, cid, kind='written', level=3, delivery='email').status_code == 400
    assert _step(w, cid, kind='written', level=2, delivery='email').status_code == 201
    assert [s['label'] for s in Api(w.hr).get(f'/disciplinary/{cid}').json()['steps']] == ['Oral warning', 'Written warning (Final)']


def test_grade_stop_blocks_grade_changes_until_its_end_date(world):
    w = world
    co, sita = str(w.co.id), str(w.sita_e.id)
    execute("UPDATE employee SET grade = '4' WHERE id = %s", [sita])
    same = str(one("INSERT INTO designation (company_id, code, name_en, grade) VALUES (%s, 'SRC', 'Senior clerk', '4') RETURNING id",
                   [w.co.id])['id'])
    higher = str(one("INSERT INTO designation (company_id, code, name_en, grade) VALUES (%s, 'SUP', 'Supervisor', '5') RETURNING id",
                     [w.co.id])['id'])
    cid = _open(w)
    assert _step(w, cid, kind='action', stageId=_stage(w, 'grade_stop'), effectiveFrom=_day(-1), effectiveTo=_day(30),
                 force=True).status_code == 201

    def career(kind: str, details: dict) -> dict:
        with transaction.atomic():
            return record_career_event(company_id=co, employee_id=sita, kind=kind, effective_date=npt_today(), details=details)

    # A grade change, a promotion with a new grade, and a promotion to a designation of another grade are refused.
    for kind, details in (('grade_change', {'grade': '5'}), ('promotion', {'grade': '5'}), ('promotion', {'designationId': higher})):
        with pytest.raises(ConflictError, match='Grade changes are stopped for this employee until .*disciplinary case D-'):
            career(kind, details)
    # Until the end date only.
    ladder.assert_not_blocked(co, sita, 'grade_change', {'grade': '5'}, date.fromisoformat(_day(31)))
    # A promotion that leaves the grade alone goes through.
    assert career('promotion', {'designationId': same})['status'] == 'applied'
    assert one('SELECT grade, designation FROM employee WHERE id = %s', [sita]) == {'grade': '4', 'designation': 'Senior clerk'}


def test_registered_on_is_the_nepal_date(world):
    w = world
    cid = _open(w, title='Night shift')
    # 18:20 UTC on 29 November is 00:05 on 30 November in Nepal (UTC+5:45).
    execute("UPDATE disciplinary_case SET created_at = '2026-11-29T18:20:00+00:00' WHERE id = %s", [cid])
    rows = Api(w.hr).get('/disciplinary', ladder='open').json()['cases']
    assert [(c['id'], c['registeredOn']) for c in rows] == [(cid, '2026-11-30')]
    assert Api(w.hr).get(f'/disciplinary/{cid}').json()['case']['registeredOn'] == '2026-11-30'
    # The date filters use the same Nepal day.
    on = Api(w.hr).get('/disciplinary', ladder='open', **{'from': '2026-11-30', 'to': '2026-11-30'}).json()['cases']
    assert [c['id'] for c in on] == [cid]
    assert Api(w.hr).get('/disciplinary', ladder='open', **{'from': '2026-11-29', 'to': '2026-11-29'}).json()['cases'] == []
