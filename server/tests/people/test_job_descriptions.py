"""CH-19: job descriptions by version, KSAs and additional responsibilities (Rigo's Profile › Job Description: JD, KSA,
Old JDs, Additional Responsibility; the KSAs screen). Publishing a new JD keeps the old one; a responsibility sent to
the employee shows on their profile with its dates; KSA statements go in one per line."""
from __future__ import annotations

from empora.core.clock import npt_today
from tests.support.sql import execute, one

from .conftest import Api, add_days

TODAY = lambda: npt_today().isoformat()  # noqa: E731


def _setup(world):
    a = {k: Api(getattr(world, k)) for k in ('hr', 'sita', 'ram', 'peer', 'foreign_hr')}
    des = a['hr'].post('/people/structure/designations', {'code': 'SE2', 'nameEn': 'Software Engineer II', 'grade': 'G5',
                                                         'description': 'Writes and reviews code.'})
    assert des.status_code == 201, des.json()
    did = des.json()['designation']['id']
    execute("UPDATE employee SET designation_id = %s, designation = 'Software Engineer II' WHERE id = %s", [did, world.sita_id])
    return a, did


def test_publishing_a_new_jd_keeps_the_old_one(world):
    a, did = _setup(world)
    hr = a['hr']
    v1 = hr.post(f'/people/structure/designations/{did}/jds', {'body': 'Builds the payroll screens.', 'publish': True,
                                                                'publishedOn': add_days(npt_today(), -30)})
    assert v1.status_code == 201 and v1.json()['version'] == 1
    draft = hr.post(f'/people/structure/designations/{did}/jds', {'body': 'Leads the payroll squad.'})
    assert draft.status_code == 201 and draft.json()['version'] == 2
    got = hr.get(f'/people/structure/designations/{did}/jds').json()
    assert got['current']['body'] == 'Builds the payroll screens.' and got['old'] == []
    assert [d['version'] for d in got['drafts']] == [2]
    assert hr.patch(f"/people/structure/designations/{did}/jds/{draft.json()['id']}", {'body': 'Leads the payroll team.'}
                    ).status_code == 200
    assert hr.patch(f"/people/structure/designations/{did}/jds/{v1.json()['id']}", {'body': 'x'}).status_code == 409
    future = add_days(npt_today(), 3)
    assert hr.post(f"/people/structure/designations/{did}/jds/{draft.json()['id']}/publish", {'publishedOn': future}
                   ).status_code == 400
    assert hr.post(f"/people/structure/designations/{did}/jds/{draft.json()['id']}/publish", {}).status_code == 200
    got = hr.get(f'/people/structure/designations/{did}/jds').json()
    assert got['current']['body'] == 'Leads the payroll team.' and got['current']['version'] == 2
    assert [o['body'] for o in got['old']] == ['Builds the payroll screens.']
    assert got['drafts'] == []
    # The designation's description follows the current JD; a published JD is never deleted.
    assert one('SELECT description FROM designation WHERE id = %s', [did])['description'] == 'Leads the payroll team.'
    assert hr.delete(f"/people/structure/designations/{did}/jds/{v1.json()['id']}").status_code == 409
    # HR only, and only in the company.
    assert a['sita'].get(f'/people/structure/designations/{did}/jds').status_code == 403
    assert a['foreign_hr'].get(f'/people/structure/designations/{did}/jds').status_code == 404


def test_the_record_shows_the_jd_ksas_and_sent_responsibilities(world):
    a, did = _setup(world)
    hr, sita, ram, peer = a['hr'], a['sita'], a['ram'], a['peer']
    jd = hr.post(f'/people/structure/designations/{did}/jds', {'body': 'Builds the payroll screens.', 'publish': True}).json()
    # KSA statements in bulk, one per line; a repeat is skipped.
    bulk = hr.post('/performance/competencies/bulk', {'kind': 'knowledge', 'group': 'Payroll', 'designations': ['Software Engineer II'],
                                                     'lines': 'Nepal income tax slabs\n\nSSF rules\nNepal income tax slabs\n'})
    assert bulk.status_code == 201 and bulk.json() == {'added': 2, 'skipped': 0}
    again = hr.post('/performance/competencies/bulk', {'kind': 'ability', 'lines': 'SSF rules\nExplains a payslip calmly'})
    assert again.json() == {'added': 1, 'skipped': 1}
    assert hr.post('/performance/competencies/bulk', {'kind': 'skill', 'lines': '  \n '}).status_code == 400
    abilities = hr.get('/performance/competencies', kind='ability').json()['competencies']
    assert [c['name'] for c in abilities] == ['Explains a payslip calmly']
    knowledge = hr.get('/performance/competencies', kind='knowledge').json()['competencies']
    assert {c['group_name'] for c in knowledge} == {'Payroll'}

    # A draft responsibility is HR's until it is sent.
    start, end = add_days(npt_today(), -5), add_days(npt_today(), 25)
    r = hr.post(f'/people/{world.sita_id}/responsibilities', {'title': 'Acting payroll lead', 'body': 'Signs off runs.',
                                                             'startDate': start, 'endDate': end, 'jobDescriptionId': jd['id']})
    assert r.status_code == 201, r.json()
    assert hr.post(f'/people/{world.sita_id}/responsibilities', {'title': 'x', 'startDate': end, 'endDate': start}).status_code == 400
    assert sita.post(f'/people/{world.sita_id}/responsibilities', {'title': 'x', 'startDate': start}).status_code == 403
    mine = sita.get(f'/people/{world.sita_id}/job').json()
    assert mine['current']['body'] == 'Builds the payroll screens.' and mine['responsibilities'] == [] and mine['canEdit'] is False
    assert {k['statement'] for k in mine['ksas']} == {'Nepal income tax slabs', 'SSF rules', 'Explains a payslip calmly'}
    assert hr.post(f"/people/{world.sita_id}/responsibilities/{r.json()['id']}/send").status_code == 200
    assert hr.post(f"/people/{world.sita_id}/responsibilities/{r.json()['id']}/send").status_code == 409
    mine = sita.get(f'/people/{world.sita_id}/job').json()
    [resp] = mine['responsibilities']
    assert (resp['title'], resp['startDate'], resp['endDate'], resp['status'], resp['current'], resp['jdVersion']) == (
        'Acting payroll lead', start, end, 'sent', True, 1)
    # The manager sees it too; a colleague does not see the record's job view.
    assert len(ram.get(f'/people/{world.sita_id}/job').json()['responsibilities']) == 1
    assert peer.get(f'/people/{world.sita_id}/job').status_code == 403
    # A sent one is ended, not deleted.
    assert hr.delete(f"/people/{world.sita_id}/responsibilities/{r.json()['id']}").status_code == 409
    assert hr.patch(f"/people/{world.sita_id}/responsibilities/{r.json()['id']}",
                    {'title': 'Acting payroll lead', 'startDate': start, 'endDate': TODAY()}).status_code == 200
    d = hr.post(f'/people/{world.sita_id}/responsibilities', {'title': 'Fire warden', 'startDate': TODAY()}).json()
    assert hr.delete(f"/people/{world.sita_id}/responsibilities/{d['id']}").status_code == 200
    assert a['foreign_hr'].get(f'/people/{world.sita_id}/job').status_code == 404


def test_the_migration_made_each_description_a_first_jd(world):
    # Migration 0151's copy, run again on a designation added since: its description becomes version 1, published.
    import importlib
    m = importlib.import_module('empora.db.migrations.0151_job_descriptions')
    insert = m.FORWARD[m.FORWARD.index('INSERT INTO public.job_description'):m.FORWARD.index("<> '';") + len("<> '';")]
    a, did = _setup(world)
    assert a['hr'].get(f'/people/structure/designations/{did}/jds').json()['current'] is None
    execute(insert.replace("WHERE coalesce", "WHERE id = %s AND coalesce"), [did])
    got = a['hr'].get(f'/people/structure/designations/{did}/jds').json()
    assert (got['current']['version'], got['current']['body']) == (1, 'Writes and reviews code.')
    assert got['current']['publishedOn'] is not None
