"""Organization resources (EV-27): drafts are invisible to employees until published, an access group (a level paired
with a department or a job title) reaches only those people, and acknowledging a resource completes the onboarding
task that points to it."""
from __future__ import annotations

from datetime import date

import pytest

from tests.support.sql import execute, one
from empora.documents import resources as res
from empora.documents import services as docs

from .world import build, outbox, status, upload

pytestmark = pytest.mark.django_db


def _unit(w, code: str, name: str, parent: str | None = None) -> str:
    return str(one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'department', %s, %s, %s) "
                   "RETURNING id", [w.co.id, code, name, parent])['id'])


def test_a_draft_is_invisible_to_employees_until_published_and_then_they_are_told():
    w = build()
    before = outbox('policy.published', 'in_app')
    pid = docs.publish_policy(w.hr, {'title': 'Travel policy', 'kind': 'page', 'body': 'Book trains, not planes.',
                                     'stage': 'draft'})['id']
    assert outbox('policy.published', 'in_app') == before                      # a draft tells nobody
    assert docs.list_policies(w.sita) == []
    for fn in (docs.get_policy, docs.acknowledge_policy):
        assert status(fn, w.sita, pid) == 404
    hr_row = next(p for p in docs.list_policies(w.hr) if p['id'] == pid)
    assert hr_row['stage'] == 'draft' and hr_row['kind'] == 'page' and hr_row['in_audience'] is False
    assert [p['id'] for p in docs.list_policies(w.hr, {'stage': 'draft'})] == [pid]
    assert status(docs.remind_policy, w.hr, pid) == 409
    # A page needs its body, a file its file.
    assert status(docs.publish_policy, w.hr, {'title': 'Empty', 'kind': 'page', 'body': '  '}) == 400
    assert status(docs.publish_policy, w.hr, {'title': 'No file', 'kind': 'file'}) == 400

    docs.update_policy(w.hr, pid, {'stage': 'published'})
    assert outbox('policy.published', 'in_app') > before
    [mine] = docs.list_policies(w.sita)
    assert mine['id'] == pid and mine['kind'] == 'page'
    assert docs.get_policy(w.sita, pid)['body'] == 'Book trains, not planes.'
    assert status(docs.policy_file, w.sita, pid) == 404                       # a page has no file
    assert status(docs.update_policy, w.hr, pid, {'stage': 'draft'}) == 400   # it does not go back to draft


def test_an_access_group_reaches_only_its_level_in_its_department_or_its_job_title():
    w = build()
    eng = _unit(w, 'ENG', 'Engineering')
    web = _unit(w, 'WEB', 'Web', eng)
    ops = _unit(w, 'OPS', 'Operations')
    execute('UPDATE employee SET job_level = %s WHERE id = %s', ['Officer', w.sita_id])
    execute('UPDATE employee SET job_level = %s WHERE id = %s', ['Officer', w.peer_id])
    execute('UPDATE employee SET job_level = %s, designation = %s WHERE id = %s', ['Assistant', 'Driver', w.ram_id])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [web, w.sita_id])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [ops, w.peer_id])

    gid = res.create(w.hr, 'access-groups', {'name': 'Engineering officers and drivers', 'rules': [
        {'level': 'officer', 'orgUnitId': eng}, {'designation': 'Driver'}]})['id']
    assert status(res.create, w.hr, 'access-groups', {'name': 'engineering officers and drivers',
                                                      'rules': [{'level': 'Officer'}]}) == 409
    assert status(res.create, w.hr, 'access-groups', {'name': 'Nobody', 'rules': [{}]}) == 400
    assert status(res.create, w.hr, 'access-groups', {'name': 'Foreign unit', 'rules': [
        {'orgUnitId': '00000000-0000-7000-8000-00000000ffff'}]}) == 400
    assert status(res.create, w.sita, 'categories', {'name': 'HR'}) == 403

    pid = docs.publish_policy(w.hr, {'title': 'Lab safety', 'fileId': upload(w.hr, 'company_document'),
                                     'audience': 'group', 'accessGroupId': gid})['id']
    assert [p['id'] for p in docs.list_policies(w.sita)] == [pid]             # officer, in a team under Engineering
    assert [p['id'] for p in docs.list_policies(w.ram)] == [pid]              # a driver, any level or department
    assert docs.list_policies(w.peer) == []                                   # an officer, in Operations
    assert status(docs.acknowledge_policy, w.peer, pid) == 404
    assert next(p for p in docs.list_policies(w.hr) if p['id'] == pid)['audience_size'] == 2
    assert {e['employee_id'] for e in docs.policy_acks(w.hr, pid)} == {w.sita_id, w.ram_id}
    lists = res.lists(w.hr)
    assert [(g['name'], g['members'], g['resources']) for g in lists['accessGroups']] == [('Engineering officers and drivers', 2, 1)]
    assert status(res.delete, w.hr, 'access-groups', gid) == 409               # still used
    # A group audience needs a group; another company's HR cannot see or use it.
    assert status(docs.publish_policy, w.hr, {'title': 'x', 'fileId': upload(w.hr, 'company_document'), 'audience': 'group'}) == 400
    assert status(docs.publish_policy, w.foreign_hr, {'title': 'x', 'fileId': upload(w.foreign_hr, 'company_document'),
                                                      'audience': 'group', 'accessGroupId': gid}) == 400
    assert status(res.update, w.foreign_hr, 'access-groups', gid, {'name': 'Mine'}) == 404
    assert res.lists(w.foreign_hr)['accessGroups'] == []


def test_categories_templates_and_filters_and_acknowledging_completes_the_onboarding_task():
    w = build()
    cat = res.create(w.hr, 'categories', {'name': 'Joining'})['id']
    tpl = res.create(w.hr, 'ack-templates', {'name': 'Standard', 'body': 'I have read and will follow this.'})['id']
    pid = docs.publish_policy(w.hr, {'title': 'Welcome pack', 'kind': 'page', 'body': 'Welcome.', 'categoryId': cat,
                                     'ackTemplateId': tpl, 'onboarding': True})['id']
    other = docs.publish_policy(w.hr, {'title': 'Code of conduct', 'fileId': upload(w.hr, 'company_document')})['id']
    assert [p['id'] for p in docs.list_policies(w.hr, {'categoryId': cat})] == [pid]
    assert [p['id'] for p in docs.list_policies(w.hr, {'onboarding': '1'})] == [pid]
    mine = {p['id']: p for p in docs.list_policies(w.sita)}
    assert mine[pid]['category_name'] == 'Joining' and mine[pid]['ack_text'] == 'I have read and will follow this.'
    assert set(mine) == {pid, other}
    assert status(res.delete, w.hr, 'categories', cat) == 409
    assert status(docs.publish_policy, w.hr, {'title': 'x', 'kind': 'page', 'body': 'x',
                                              'categoryId': '00000000-0000-7000-8000-00000000ffff'}) == 400

    # Sita's onboarding checklist has a task pointing to the welcome pack, and one that does not.
    case = str(one("INSERT INTO lifecycle_case (company_id, employee_id, kind, anchor_date) VALUES (%s, %s, 'onboarding', %s) "
                   "RETURNING id", [w.co.id, w.sita_id, date.today()])['id'])
    task = str(one("INSERT INTO lifecycle_task (case_id, company_id, employee_id, title, assignee_type, link) "
                   "VALUES (%s, %s, %s, 'Read the welcome pack', 'employee', %s) RETURNING id",
                   [case, w.co.id, w.sita_id, res.resource_link(pid)])['id'])
    execute("INSERT INTO lifecycle_task (case_id, company_id, employee_id, title, assignee_type) "
            "VALUES (%s, %s, %s, 'Collect the laptop', 'hr')", [case, w.co.id, w.sita_id])
    docs.acknowledge_policy(w.sita, other)                                     # not the one the task points to
    assert one('SELECT status FROM lifecycle_task WHERE id = %s', [task])['status'] == 'open'
    assert docs.acknowledge_policy(w.sita, pid) == {'ok': True, 'tasksDone': 1}
    t = one('SELECT status, done_by FROM lifecycle_task WHERE id = %s', [task])
    assert t['status'] == 'done' and str(t['done_by']) == str(w.sita.id)
    assert one('SELECT status FROM lifecycle_case WHERE id = %s', [case])['status'] == 'active'   # the laptop is still open
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'lifecycle_task' AND row_id = %s", [task])['n'] == 1

    # Removing a list item once nothing uses it.
    docs.update_policy(w.hr, pid, {'categoryId': None})
    assert res.delete(w.hr, 'categories', cat) == {'ok': True}
    assert status(res.delete, w.hr, 'categories', cat) == 404
    assert status(res.create, w.hr, 'nonsense', {'name': 'x'}) == 404
