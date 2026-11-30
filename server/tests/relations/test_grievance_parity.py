"""Grievances as Rigo has them (docs/rigo-parity EV-13): anonymous reports, incident fields, the company's types with
Nepali names, the handlers' tabs, filters and download, the action log, reopening, and archived committee members."""
import csv
import io

import pytest

from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, ValidationError
from empora.relations import services as S
from tests.support.sql import rows

from .test_api_relations import Api


def _committee(w):
    S.set_committee(w.hr, {'userIds': [w.member.id]})


def _anon(w, **kw):
    return S.file_grievance(w.sita, {'category': 'bullying', 'subject': 'Comments at the gate', 'description': 'What happened',
                                     'anonymous': True, 'incidentDate': '2026-11-02', 'repeated': True, **kw})


def test_an_anonymous_report_is_not_disclosed_to_handlers_in_the_list_case_download_and_audit(world):
    w = world
    _committee(w)
    gid = _anon(w)['id']
    assert rows('SELECT employee_id, anonymous FROM grievance WHERE id = %s', [gid]) == [{'employee_id': None, 'anonymous': True}]

    listed = S.list_grievances(w.hr, {'scope': 'handle'})['grievances'][0]
    assert (listed['employeeName'], listed['empCode'], listed['employeeId'], listed['branch']) == ('Not disclosed', None, None, None)
    assert listed['anonymous'] is True and listed['repeated'] is True and str(listed['incidentDate']) == '2026-11-02'
    assert listed['categoryName'] == 'Bullying'

    S.add_note(w.sita, gid, {'body': 'It happened again'})
    d = S.grievance_detail(w.member, gid)
    assert d['grievance']['employeeName'] == 'Not disclosed'
    assert [n['authorName'] for n in d['notes']] == ['Not disclosed']

    r = Api(w.hr).get('/grievances', scope='handle', format='csv')
    assert r.status_code == 200
    got = list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))
    assert got[0]['Reported by'] == 'Not disclosed' and got[0]['Employee code'] == '' and got[0]['Incident repeated?'] == 'Yes'
    assert 'Sita' not in r.content.decode('utf-8-sig')

    # The reporter's own steps leave no name in the audit log.
    actors = rows("SELECT action, actor_id FROM audit_log WHERE table_name = 'grievance' AND row_id = %s "
                  "AND action IN ('create', 'note')", [gid])
    assert {a['action'] for a in actors} == {'create', 'note'} and all(a['actor_id'] is None for a in actors)

    # The reporter still sees their case and is told of progress.
    mine = S.list_grievances(w.sita, {'scope': 'mine'})['grievances'][0]
    assert mine['id'] == gid and mine['employeeName'] is None and mine['anonymous'] is True
    S.update_grievance(w.member, gid, {'status': 'under_review'})
    told = rows("SELECT user_id FROM notification_outbox WHERE template = 'relations.grievance.review'")
    assert [str(t['user_id']) for t in told] == [w.sita.id]

    # Files name who added them, so an anonymous report takes none; a future incident is refused.
    with pytest.raises(BadRequestError, match='cannot carry attachments'):
        _anon(w, fileIds=['00000000-0000-7000-8000-000000000001'])
    with pytest.raises(BadRequestError, match='cannot be in the future'):
        _anon(w, incidentDate='2099-01-01')


def test_types_are_the_companys_list_with_nepali_names_and_hr_edits_them(world):
    w = world
    got = S.list_categories(w.sita)['categories']
    assert len(got) == 11 and got[2] == {**got[2], 'code': 'bullying', 'nameEn': 'Bullying', 'nameNe': 'धम्की र दुर्व्यवहार'}
    with pytest.raises(ForbiddenError):
        S.save_categories(w.sita, {'categories': [{'nameEn': 'X'}]})
    # Rename one, switch one off, add one; a type left out of the list is switched off, not removed.
    rows_in = [{'code': c['code'], 'nameEn': c['nameEn'], 'nameNe': c['nameNe'], 'active': True} for c in got]
    rows_in[0]['nameNe'] = 'यौन उत्पीडन'
    rows_in[1]['active'] = False
    rows_in = rows_in[:-1] + [{'nameEn': 'Travel and transport', 'nameNe': 'यातायात'}]
    saved = S.save_categories(w.hr, {'categories': rows_in})['categories']
    by = {c['code']: c for c in saved}
    assert by['harassment']['nameNe'] == 'यौन उत्पीडन' and by['discrimination']['active'] is False
    assert by['travel_and_transport']['active'] is True and by['other']['active'] is False
    assert 'discrimination' not in {c['code'] for c in S.list_categories(w.sita)['categories']}
    # Only a type in use can be chosen.
    with pytest.raises(ValidationError):
        S.file_grievance(w.sita, {'category': 'discrimination', 'subject': 's', 'description': 'd'})
    gid = S.file_grievance(w.sita, {'category': 'travel_and_transport', 'subject': 's', 'description': 'd'})['id']
    # Rigo's Edit Grievance Type, audited.
    _committee(w)
    assert S.update_grievance(w.member, gid, {'category': 'workload'}) == {'ok': True}
    assert S.grievance_detail(w.hr, gid)['grievance']['categoryName'] == 'Workload'
    assert rows("SELECT before->>'category' AS b, after->>'category' AS a FROM audit_log WHERE table_name = 'grievance' "
                "AND action = 'update' AND row_id = %s", [gid]) == [{'b': 'travel_and_transport', 'a': 'workload'}]


def test_tabs_filters_and_the_action_log(world):
    w = world
    _committee(w)
    a = S.file_grievance(w.sita, {'category': 'workload', 'subject': 'Night shifts', 'description': 'd'})['id']
    b = S.file_grievance(w.ram, {'category': 'safety', 'subject': 'Wet floor', 'description': 'd'})['id']
    S.update_grievance(w.hr, b, {'status': 'under_review'})
    listed = S.list_grievances(w.hr, {'scope': 'handle', 'group': 'new'})
    assert [g['id'] for g in listed['grievances']] == [a] and listed['counts'] == {'new': 1, 'pending': 1, 'resolved': 0}
    assert [g['id'] for g in S.list_grievances(w.hr, {'scope': 'handle', 'group': 'pending'})['grievances']] == [b]
    assert [g['id'] for g in S.list_grievances(w.hr, {'scope': 'handle', 'q': 'wet'})['grievances']] == [b]
    assert [g['id'] for g in S.list_grievances(w.hr, {'scope': 'handle', 'q': 'sita'})['grievances']] == [a]
    assert [g['id'] for g in S.list_grievances(w.hr, {'scope': 'handle', 'category': 'safety'})['grievances']] == [b]
    assert len(S.list_grievances(w.hr, {'scope': 'handle', 'branchId': w.branch})['grievances']) == 2
    today = npt_today().isoformat()
    assert len(S.list_grievances(w.hr, {'scope': 'handle', 'from': today, 'to': today})['grievances']) == 2
    assert S.list_grievances(w.hr, {'scope': 'handle', 'to': '2020-01-01'})['grievances'] == []
    assert S.list_grievances(w.hr, {'scope': 'handle', 'branchId': w.branch})['grievances'][0]['branch'] == 'Head Office'

    # The action log: a dated statement; its author may change or remove it while the case is open.
    nid = S.add_note(w.member, b, {'body': 'Inspected the kitchen', 'actionDate': '2026-11-20'})['id']
    assert S.edit_note(w.member, b, nid, {'body': 'Inspected the kitchen floor', 'shared': True}) == {'ok': True}
    n = S.grievance_detail(w.hr, b)['notes'][0]
    assert (n['body'], str(n['actionDate']), n['shared'], n['canEdit']) == ('Inspected the kitchen floor', '2026-11-20', True, False)
    assert n['editedAt'] is not None
    # Sharing it told the employee.
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'relations.grievance.note' AND user_id = %s", [w.ram.id])
    with pytest.raises(ForbiddenError):
        S.edit_note(w.hr, b, nid, {'body': 'Not mine'})
    assert S.delete_note(w.member, b, nid) == {'ok': True}
    assert S.grievance_detail(w.hr, b)['notes'] == []


def test_reopen_sends_a_resolved_case_back_to_review_and_tells_the_reporter(world):
    w = world
    _committee(w)
    gid = S.file_grievance(w.sita, {'category': 'workload', 'subject': 'Night shifts', 'description': 'd'})['id']
    with pytest.raises(ConflictError, match='only a decided or closed grievance can be reopened'):
        S.reopen_grievance(w.hr, gid, {'reason': 'More to look at'})
    S.decide_grievance(w.member, gid, {'outcome': 'not_upheld', 'findings': 'No pattern found'})
    S.close_grievance(w.sita, gid)
    assert S.grievance_detail(w.hr, gid)['canReopen'] is True
    with pytest.raises(ForbiddenError):
        S.reopen_grievance(w.sita, gid, {'reason': 'Please'})
    assert S.reopen_grievance(w.member, gid, {'reason': 'New witness came forward'}) == {'ok': True}
    d = S.grievance_detail(w.hr, gid)
    assert d['grievance']['status'] == 'under_review' and d['grievance']['outcome'] is None and d['canReopen'] is False
    bodies = [(n['body'], n['shared']) for n in d['notes']]
    assert ('Earlier decision: Not upheld. No pattern found', False) in bodies
    assert ('Reopened: New witness came forward', True) in bodies
    # The reporter sees the reason only, and is told.
    assert [n['body'] for n in S.grievance_detail(w.sita, gid)['notes']] == ['Reopened: New witness came forward']
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'relations.grievance.reopened' AND user_id = %s", [w.sita.id])
    # It can be decided again.
    assert S.decide_grievance(w.member, gid, {'outcome': 'upheld', 'findings': 'Pattern confirmed'}) == {'ok': True}


def test_an_archived_committee_member_gets_no_new_cases(world):
    w = world
    _committee(w)
    with pytest.raises(ForbiddenError):
        S.archive_committee_member(w.member, w.member.id, {})
    assert S.archive_committee_member(w.hr, w.member.id, {'archived': True}) == {'ok': True}
    c = S.committee(w.hr)['members']
    assert c[0]['active'] is False and c[0]['archived_at'] is not None
    assert S.committee(w.member)['isMember'] is False
    gid = S.file_grievance(w.sita, {'category': 'workload', 'subject': 's', 'description': 'd'})['id']
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'relations.grievance.new'")}
    assert w.member.id not in told and w.hr.id in told
    with pytest.raises(ForbiddenError):
        S.list_grievances(w.member, {'scope': 'handle'})
    assert w.member.id not in {h['id'] for h in S.handlers_for_filing(w.sita)['handlers']}
    # Saving the active list keeps the archived member on record; restoring brings them back.
    S.set_committee(w.hr, {'userIds': [w.hr2.id]})
    assert {m['user_id'] for m in S.committee(w.hr)['members']} == {w.member.id, w.hr2.id}
    S.archive_committee_member(w.hr, w.member.id, {'archived': False})
    assert S.grievance_detail(w.member, gid)['grievance']['id'] == gid


def test_the_api_routes(world):
    w = world
    _committee(w)
    assert Api(w.sita).get('/grievances/categories').status_code == 200
    assert Api(w.sita).put('/grievances/categories', {'categories': [{'nameEn': 'X'}]}).status_code == 403
    filed = Api(w.sita).post('/grievances', {'category': 'workload', 'subject': 's', 'description': 'd', 'anonymous': True})
    assert filed.status_code == 201
    gid = filed.json()['id']
    assert Api(w.member).patch(f'/grievances/{gid}', {'category': 'bullying'}).json() == {'ok': True}
    nid = Api(w.member).post(f'/grievances/{gid}/notes', {'body': 'Called a meeting', 'actionDate': '2026-11-21'}).json()['id']
    assert Api(w.member).patch(f'/grievances/{gid}/notes/{nid}', {'body': 'Met both sides'}).json() == {'ok': True}
    assert Api(w.member).delete(f'/grievances/{gid}/notes/{nid}').json() == {'ok': True}
    assert Api(w.member).post(f'/grievances/{gid}/decision', {'outcome': 'upheld', 'findings': 'f'}).json() == {'ok': True}
    assert Api(w.member).post(f'/grievances/{gid}/reopen', {'reason': 'Again'}).json() == {'ok': True}
    assert Api(w.hr).post(f'/grievances/committee/{w.member.id}/archive', {'archived': True}).json() == {'ok': True}
    assert Api(w.member).get('/grievances', scope='handle').status_code == 403
