"""
Notices management as Rigo has it (docs/rigo-parity 02 EV-12): drafts, publish, unpublish and copy; several targets of a
kind, user groups, levels and named employees; mediums; an attachment. Only publishing tells anyone, and the mediums
are queued in the outbox: no e-mail is sent from a test.
"""
import base64

from django.core import mail

from empora.core.errors import ConflictError, ForbiddenError, NotFoundError
from empora.db.models import Employee, JobLevel, UserGroup, UserGroupMember
from empora.engage import services as S
from empora.files import service as files
from empora.relations import services as R
from tests.support.sql import one

from .conftest import client_for

PDF = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-1.4\n%%EOF').decode()


def ids(items):
    return [i['id'] for i in items]


def told(aid, channel='in_app'):
    return one("SELECT count(*)::int AS n FROM notification_outbox WHERE template = 'engage.announcement' "
               "AND channel = %s AND payload->>'announcementId' = %s", [channel, aid])['n']


def test_a_draft_reaches_nobody_until_hr_publishes_it(world):
    w = world
    d = S.post_announcement(w.hr, {'title': 'Dashain holidays', 'body': '**Office closed** from Monday', 'status': 'draft',
                                   'popup': True})
    assert d['notified'] == 0 and told(d['id']) == 0
    assert d['id'] not in ids(S.list_announcements(w.sita)) and R.popups(w.sita)['popups'] == []
    assert d['id'] in ids(S.list_announcements(w.hr, {'all': '1', 'status': 'draft'}))
    # Editing a draft tells nobody either.
    S.edit_announcement(w.hr, d['id'], {'title': 'Dashain holidays 2083'})
    assert told(d['id']) == 0
    out = S.publish_announcement(w.hr, d['id'])
    assert out['notified'] == 7 and told(d['id']) == 7
    assert d['id'] in ids(S.list_announcements(w.sita)) and [p['id'] for p in R.popups(w.sita)['popups']] == [d['id']]
    try:
        S.publish_announcement(w.hr, d['id'])
        raise AssertionError('published twice')
    except ConflictError:
        pass
    # Unpublished: out of the feed and the pop-ups, and nobody is told.
    S.unpublish_announcement(w.hr, d['id'])
    assert d['id'] not in ids(S.list_announcements(w.sita)) and R.popups(w.sita)['popups'] == []
    assert told(d['id']) == 7
    assert S.list_announcements(w.hr, {'all': '1', 'status': 'unpublished'})[0]['status'] == 'unpublished'
    try:
        S.publish_announcement(w.sita, d['id'])
        raise AssertionError('an employee published a notice')
    except NotFoundError:
        pass


def test_a_notice_for_named_employees_reaches_only_them_and_the_mediums_are_queued(world):
    w = world
    p0, p3 = w.extra[0], w.extra[3]
    Employee.objects.filter(pk=p0.id).update(personal_email='p0@home.test')
    r = S.post_announcement(w.hr, {'title': 'Your training', 'body': 'Room 2', 'audienceKind': 'employees',
                                   'audienceIds': [p0.id, p3.id], 'channels': ['email', 'personal_email', 'sms']})
    assert r['notified'] == 2
    assert r['id'] in ids(S.list_announcements(p0.user)) and r['id'] not in ids(S.list_announcements(w.sita))
    assert (told(r['id']), told(r['id'], 'email'), told(r['id'], 'sms')) == (2, 3, 2)
    personal = one("SELECT to_email FROM notification_outbox WHERE channel = 'email' AND to_email IS NOT NULL "
                   "AND payload->>'announcementId' = %s", [r['id']])
    assert personal['to_email'] == 'p0@home.test'
    assert mail.outbox == []        # queued for the worker, never sent here
    item = next(a for a in S.list_announcements(w.hr, {'all': '1'}) if a['id'] == r['id'])
    assert item['audienceLabel'] == 'Person 0, Person 3' and item['channels'] == ['email', 'personal_email', 'sms']


def test_several_departments_user_groups_and_levels(world):
    w = world
    both = S.post_announcement(w.hr, {'title': 'Both', 'body': 'x', 'audienceKind': 'department',
                                      'audienceIds': [w.dept_a, w.dept_b]})
    ops = S.post_announcement(w.hr, {'title': 'Ops', 'body': 'x', 'audienceKind': 'department', 'audienceIds': [w.dept_b]})
    assert both['notified'] == 7 and ops['notified'] == 2
    assert ops['id'] not in ids(S.list_announcements(w.sita)) and ops['id'] in ids(S.list_announcements(w.extra[3].user))
    g = UserGroup.objects.create(company_id=w.company_id, name='Safety team')
    UserGroupMember.objects.create(group=g, user_id=w.sita.id)
    grp = S.post_announcement(w.hr, {'title': 'Drill', 'body': 'x', 'audienceKind': 'user_group', 'audienceIds': [str(g.pk)]})
    assert grp['notified'] == 1 and grp['id'] in ids(S.list_announcements(w.sita))
    assert grp['id'] not in ids(S.list_announcements(w.ram))
    lvl = JobLevel.objects.create(company_id=w.company_id, code='L5', name_en='Officer')
    Employee.objects.filter(pk=w.ram_id).update(job_level='Officer')
    lv = S.post_announcement(w.hr, {'title': 'Officers', 'body': 'x', 'audienceKind': 'level', 'audienceIds': [str(lvl.pk)]})
    assert lv['notified'] == 1 and lv['id'] in ids(S.list_announcements(w.ram)) and lv['id'] not in ids(S.list_announcements(w.sita))
    # Targets of another company are refused.
    try:
        S.post_announcement(w.hr, {'title': 'x', 'body': 'x', 'audienceKind': 'employees', 'audienceIds': [str(g.pk)]})
        raise AssertionError('a foreign id was accepted')
    except Exception as e:  # noqa: BLE001
        assert 'pick the employees' in str(e)


def test_copy_makes_a_draft_and_the_attachment_follows_the_notice(world):
    w = world
    f = files.upload(w.hr, {'purpose': 'notice_attachment', 'filename': 'circular.pdf', 'dataUrl': PDF})
    r = S.post_announcement(w.hr, {'title': 'Circular', 'body': 'See the file', 'fileId': f['id'], 'channels': ['push']})
    got = client_for(w.sita).get(f"/api/v1/engage/announcements/{r['id']}/file")
    assert got.status_code == 200 and got.content.startswith(b'%PDF')
    c = S.copy_announcement(w.hr, r['id'])
    copy = next(a for a in S.list_announcements(w.hr, {'all': '1'}) if a['id'] == c['id'])
    assert (copy['status'], copy['title'], copy['body'], copy['fileId'], copy['channels']) == \
        ('draft', 'Circular', 'See the file', f['id'], ['push'])
    assert told(c['id']) == 0 and c['id'] not in ids(S.list_announcements(w.sita))
    # A manager posts to the team only, published at once, with no mediums or drafts.
    try:
        S.post_announcement(w.ram, {'title': 'x', 'body': 'x', 'audienceKind': 'reports', 'status': 'draft'})
        raise AssertionError('a manager saved a draft')
    except ForbiddenError:
        pass
    api = client_for(w.hr)
    assert api.post(f"/api/v1/engage/announcements/{c['id']}/publish").status_code == 200
    assert api.post(f"/api/v1/engage/announcements/{c['id']}/unpublish").status_code == 200
    assert client_for(w.foreign_hr).post(f"/api/v1/engage/announcements/{c['id']}/copy").status_code == 404
