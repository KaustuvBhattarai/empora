"""Employee self-onboarding: the sign-in gate, HR's settings, the steps and their draft, the photo, submitting, and what
follows HR's decisions."""
import io
import json

import pytest

from empora.core import auth, users
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from empora.db.models import EmployeeOnboarding
from empora.files.store import ParsedFile, save_file
from empora.people import onboarding as ob
from empora.workflow import services as wf
from tests.support.sql import execute, one, rows
from tests.web.factories import PW, make_employee, make_user

from .conftest import Api


def photo_bytes(size=(700, 900), color=(240, 240, 240)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, format='JPEG')
    return buf.getvalue()


def uploaded(user, data: bytes, mime='image/jpeg', purpose='employee_document') -> str:
    return save_file(company_id=user.company_id, purpose=purpose, filename='scan.jpg', file=ParsedFile(mime, data),
                     uploaded_by=user.id)['id']


@pytest.fixture
def joiner(world):
    """A new employee whose account an administrator has just made: their first sign-in goes through onboarding."""
    w = world
    emp = make_employee(w.company, code='E100', name='Nabin Thapa')
    admin = make_user(w.company, roles=['admin'])
    users.admin_create_user(admin, {'email': 'nabin@test.local', 'name': 'Nabin Thapa', 'password': PW, 'roles': ['employee'],
                                    'employeeId': str(emp.id)})
    execute("UPDATE app_user SET must_change_password = false WHERE email = 'nabin@test.local'")
    user = auth.resolve_session(auth.login('nabin@test.local', PW).token)
    return {'emp': str(emp.id), 'user': user, 'admin': admin}


def items(user):
    return {i['key']: i['state'] for i in ob.state(user)['items']}


def citizenship_category(w):
    return str(one("SELECT id FROM document_category WHERE company_id = %s AND code = 'citizenship'", [w.company.id])['id'])


def fill_everything(w, user):
    ob.save_step(user, 'personal', {'dob': '1998-05-01', 'gender': 'male'})
    ob.save_step(user, 'contact', {'permanentAddress': {'province': 'Bagmati', 'district': 'Kathmandu', 'ward': 4}})
    ob.save_step(user, 'emergency', {'contacts': [{'name': 'Hari Thapa', 'relation': 'father', 'phone': '9800000001'}]})
    ob.save_step(user, 'ids', {'pan': '123456789', 'ssfId': '20012345', 'citizenshipNo': '27-01-75-01234'})
    ob.save_step(user, 'bank', {'bankCode': 'NABIL', 'bankAccount': '0101017500123'})
    from empora.documents.services import add_document
    add_document(user, user.employee_id, {'categoryId': citizenship_category(w), 'title': 'Citizenship',
                                          'fileId': uploaded(user, photo_bytes((800, 600)))})
    ob.save_photo(user, {'fileId': uploaded(user, photo_bytes())})


# ---------------------------------------------------------------- the gate

def test_the_gate_holds_a_new_employee_to_the_onboarding_steps(world, joiner):
    u = joiner['user']
    assert u.must_complete_onboarding
    api = Api(u)
    me = api.get('/auth/me').json()['user']
    assert me['mustCompleteOnboarding'] is True
    refused = api.get('/people/directory')
    assert refused.status_code == 403 and refused.json()['error'] == 'onboarding_required'
    assert api.get('/leave/balances').status_code == 403
    # The allowlist: the steps, their own documents and profile, uploads and the reference lists.
    assert api.get('/people/me/onboarding').status_code == 200
    assert api.get('/documents/categories').status_code == 200
    assert api.get('/documents/mine').status_code == 200
    assert api.get(f"/people/{joiner['emp']}/profile").status_code == 200
    assert api.get('/shifts/bs-calendar').status_code == 200
    # The address and ID steps choose the district and local body from Nepal's list.
    places = api.get('/reference/nepal-divisions')
    assert places.status_code == 200 and places.json()


def test_after_submitting_the_gate_opens(world, joiner):
    u = joiner['user']
    fill_everything(world, u)
    assert ob.submit(u)['status'] == 'submitted'
    again = auth.resolve_session(auth.login('nabin@test.local', PW).token)
    assert not again.must_complete_onboarding
    assert Api(again).get('/people/directory').status_code == 200


def test_accounts_without_an_employee_and_hr_are_never_held(world, joiner):
    w = world
    admin = joiner['admin']
    users.admin_create_user(admin, {'email': 'it@test.local', 'name': 'IT', 'password': PW, 'roles': ['admin']})
    execute("UPDATE app_user SET must_change_password = false WHERE email = 'it@test.local'")
    it = auth.resolve_session(auth.login('it@test.local', PW).token)
    assert not it.must_complete_onboarding and EmployeeOnboarding.objects.count() == 1
    # An HR person who is also a new employee keeps working, and is told (the app shows a banner).
    emp = make_employee(w.company, code='E101', name='Hira HR')
    users.admin_create_user(admin, {'email': 'hira@test.local', 'name': 'Hira', 'password': PW, 'roles': ['hr'],
                                    'employeeId': str(emp.id)})
    execute("UPDATE app_user SET must_change_password = false WHERE email = 'hira@test.local'")
    hira = auth.resolve_session(auth.login('hira@test.local', PW).token)
    assert hira.must_complete_onboarding
    assert Api(hira).get('/people/directory').status_code == 200


def test_switching_onboarding_off_opens_the_gate(world, joiner):
    ob.put_policy(world.hr, {'enabled': False})
    u = auth.resolve_session(auth.login('nabin@test.local', PW).token)
    assert not u.must_complete_onboarding


def test_no_one_is_gated_before_hr_asks(world):
    # The migration made no rows: the existing staff (made without the admin page) are never held.
    assert EmployeeOnboarding.objects.count() == 0
    assert not world.sita.must_complete_onboarding


# ---------------------------------------------------------------- settings

def test_the_defaults(world, joiner):
    pol = ob.policy(str(world.company.id))
    assert pol == {'enabled': True, 'applyTo': 'new', 'photoRequired': True,
                   'requiredFields': ['dob', 'gender', 'address', 'emergency', 'pan', 'ssf_id', 'citizenship', 'bank']}
    got = ob.get_policy(world.hr)
    assert got['policy']['requiredDocumentCategoryIds'] == [citizenship_category(world)]
    keys = set(items(joiner['user']))
    assert keys == {'dob', 'gender', 'address', 'emergency', 'pan', 'ssf_id', 'citizenship', 'bank',
                    f'doc:{citizenship_category(world)}', 'photo'}
    # The SSF number only for SSF-regime staff.
    execute("UPDATE employee SET regime = 'pf' WHERE id = %s", [joiner['emp']])
    assert 'ssf_id' not in items(joiner['user'])


def test_hr_chooses_what_is_required(world, joiner):
    w = world
    passport = str(one("SELECT id FROM document_category WHERE company_id = %s AND code = 'passport'", [w.company.id])['id'])
    ob.put_policy(w.hr, {'requiredFields': ['dob', 'blood_group'], 'photoRequired': False,
                         'requiredDocumentCategoryIds': [passport]})
    assert set(items(joiner['user'])) == {'dob', 'blood_group', f'doc:{passport}'}
    assert one('SELECT required FROM document_category WHERE id = %s', [citizenship_category(w)])['required'] is False
    with pytest.raises(BadRequestError):
        ob.put_policy(w.hr, {'requiredDocumentCategoryIds': [str(w.company.id)]})


def test_an_existing_company_reads_citizenship_as_required_without_writing_it(world, joiner):
    """A company set up before self-onboarding: its citizenship certificate is not a required category. Until HR saves
    the settings, onboarding asks for it anyway, and nothing is written; HR's first save writes it."""
    w = world
    execute("UPDATE document_category SET required = false WHERE company_id = %s", [w.company.id])
    cit = citizenship_category(w)
    assert ob.get_policy(w.hr)['policy']['requiredDocumentCategoryIds'] == [cit]
    assert f'doc:{cit}' in items(joiner['user'])
    assert one('SELECT required FROM document_category WHERE id = %s', [cit])['required'] is False
    ob.put_policy(w.hr, {'photoRequired': False})            # a first save without the document list keeps the default
    assert one('SELECT required FROM document_category WHERE id = %s', [cit])['required'] is True
    ob.put_policy(w.hr, {'requiredDocumentCategoryIds': []})
    assert f'doc:{cit}' not in items(joiner['user'])         # saved: the stored flags alone from now on


def test_the_migration_leaves_every_required_flag_as_it_was(world):
    import importlib
    m = importlib.import_module('empora.db.migrations.0077_employee_onboarding')
    assert 'document_category' not in m.FORWARD
    execute("UPDATE document_category SET required = (code = 'passport') WHERE company_id = %s", [world.company.id])
    before = rows('SELECT id, required FROM document_category ORDER BY id')
    execute('DROP TABLE employee_onboarding')                 # rolled back with the test
    execute(m.FORWARD)
    assert rows('SELECT id, required FROM document_category ORDER BY id') == before


def test_apply_to_new_employees_or_everyone(world):
    w = world
    # New employees only (the default): saving the settings asks nobody.
    assert ob.put_policy(w.hr, {'applyTo': 'new'})['asked'] == 0
    assert EmployeeOnboarding.objects.count() == 0
    # Everyone: each signed-up employee with something required missing, at their next sign-in.
    execute("""UPDATE employee SET dob = '1990-01-01', gender = 'female' WHERE id = %s""", [w.peer_id])
    r = ob.put_policy(w.hr, {'applyTo': 'everyone', 'requiredFields': ['dob', 'gender'], 'photoRequired': False,
                             'requiredDocumentCategoryIds': []})
    pending = {str(x) for x in EmployeeOnboarding.objects.filter(status='pending').values_list('employee_id', flat=True)}
    assert r['asked'] == 2 and pending == {w.sita_id, w.ram_id}
    sita = auth.resolve_session(auth.login(w.sita.email, PW).token)
    assert sita.must_complete_onboarding
    # They complete only what is missing.
    assert set(items(sita)) == {'dob', 'gender'}


# ---------------------------------------------------------------- the steps

def test_steps_save_as_you_go_and_resume(world, joiner):
    u = joiner['user']
    assert items(u)['dob'] == 'missing'
    ob.save_step(u, 'personal', {'dob': '1998-05-01', 'gender': 'male'})
    ob.save_step(u, 'ids', {'pan': '123456789', 'ssfId': '20012345'})
    ob.save_step(u, 'ids', {'citizenshipNo': '27-01-75-01234'})       # a blank PAN keeps the one saved before
    s = ob.state(u)
    got = {i['key']: i['state'] for i in s['items']}
    assert (got['dob'], got['pan'], got['ssf_id'], got['citizenship'], got['bank']) == ('draft', 'draft', 'draft', 'draft', 'missing')
    assert s['draft']['ids']['pan'] == '•••• 6789' and s['draft']['personal']['dob'] == '1998-05-01'
    # Nothing reached the profile or HR yet.
    assert one('SELECT pan_enc FROM employee WHERE id = %s', [joiner['emp']])['pan_enc'] is None
    assert not rows('SELECT 1 FROM profile_change_request WHERE employee_id = %s', [joiner['emp']])
    # The draft is encrypted.
    blob = bytes(one('SELECT draft_enc FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])['draft_enc'])
    assert b'123456789' not in blob


def test_pan_and_ssf_are_checked_on_the_step(world, joiner):
    u = joiner['user']
    execute("UPDATE employee SET pan_bidx = NULL WHERE id = %s", [world.sita_id])
    from empora.people import service as ppl
    ppl.save_section(world.hr, world.sita_id, 'ids', {'pan': '987654321'})
    with pytest.raises(ConflictError, match='already used by another employee'):
        ob.save_step(u, 'ids', {'pan': '987654321'})
    with pytest.raises(ValidationError):
        ob.save_step(u, 'ids', {'pan': '12345'})
    with pytest.raises(BadRequestError, match='digits only'):
        ob.save_step(u, 'ids', {'ssfId': 'SSF-12'})


def test_the_passport_photo_is_checked_kept_for_hr_and_becomes_the_profile_photo(world, joiner):
    u = joiner['user']
    with pytest.raises(BadRequestError, match='too small'):
        ob.save_photo(u, {'fileId': uploaded(u, photo_bytes((280, 360)))})
    with pytest.raises(BadRequestError, match='35 x 45'):
        ob.save_photo(u, {'fileId': uploaded(u, photo_bytes((700, 700)))})
    ob.save_photo(u, {'fileId': uploaded(u, photo_bytes())})
    assert items(u)['photo'] == 'waiting'
    doc = one("""SELECT d.title, d.status FROM employee_document d JOIN document_category c ON c.id = d.category_id
                 WHERE d.employee_id = %s AND c.code = 'photo'""", [joiner['emp']])
    assert (doc['title'], doc['status']) == ('Passport-size photo', 'pending')
    assert one('SELECT avatar_file_id FROM employee WHERE id = %s', [joiner['emp']])['avatar_file_id'] is not None


def test_submit_needs_everything_required(world, joiner):
    u = joiner['user']
    ob.save_step(u, 'personal', {'dob': '1998-05-01', 'gender': 'male'})
    with pytest.raises(BadRequestError, match='Still missing: Permanent address'):
        ob.submit(u)


def test_submitting_makes_the_change_requests_and_tells_hr_once(world, joiner):
    w, u = world, joiner['user']
    case = one("""INSERT INTO lifecycle_case (company_id, employee_id, kind, anchor_date) VALUES (%s, %s, 'onboarding', current_date)
                  RETURNING id""", [w.company.id, joiner['emp']])['id']
    for title, link in (('Complete your profile and bank details', '/me/profile'),
                        ('Upload your citizenship, PAN and academic certificates', '/me/profile/documents')):
        execute("""INSERT INTO lifecycle_task (case_id, company_id, employee_id, title, assignee_type, link)
                   VALUES (%s, %s, %s, %s, 'employee', %s)""", [case, w.company.id, joiner['emp'], title, link])
    fill_everything(w, u)
    before = one('SELECT count(*)::int AS n FROM notification_outbox')['n']
    assert ob.submit(u)['status'] == 'submitted'
    sections = {r['section'] for r in rows('SELECT section FROM profile_change_request WHERE employee_id = %s', [joiner['emp']])}
    assert sections == {'personal', 'contact', 'emergency', 'ids', 'bank'}
    hr_notices = rows("SELECT channel, payload FROM notification_outbox WHERE template = 'onboarding.submitted'")
    assert hr_notices and {n['channel'] for n in hr_notices} == {'in_app'}
    assert hr_notices[0]['payload']['link'] == '/employees/onboarding?tab=self'
    # One notice per HR user and nothing else: none of the per-request pushes or per-upload notices, and no mail.
    hr_users = len(rows("SELECT 1 FROM app_user WHERE company_id = %s AND (roles && ARRAY['hr','admin'])", [w.company.id]))
    assert len(hr_notices) == hr_users
    assert not rows("SELECT 1 FROM notification_outbox WHERE template IN ('profile_change.pending', 'document.uploaded')")
    assert one('SELECT count(*)::int AS n FROM notification_outbox')['n'] == before + hr_users
    # The two employee tasks of the onboarding checklist are done, and the requests wait in HR's approvals.
    assert {r['status'] for r in rows('SELECT status FROM lifecycle_task WHERE case_id = %s', [case])} == {'done'}
    assert one('SELECT status FROM lifecycle_case WHERE id = %s', [case])['status'] == 'completed'
    inbox = {i['objectType'] for i in wf.inbox_for(w.hr)}
    assert 'profile_change' in inbox


def test_hr_approving_every_request_completes_it_and_a_rejection_reopens_it(world, joiner):
    w, u = world, joiner['user']
    fill_everything(w, u)
    ob.submit(u)
    ids = [str(r['id']) for r in rows('SELECT id FROM profile_change_request WHERE employee_id = %s ORDER BY section', [joiner['emp']])]
    inbox = {i['objectId']: i['instanceId'] for i in wf.inbox_for(w.hr)}
    *approve, last = ids
    for rid in approve:
        assert wf.decide(w.hr, inbox[rid], 'approve') == 'approved'
    assert one('SELECT status FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])['status'] == 'submitted'
    section = one('SELECT section FROM profile_change_request WHERE id = %s', [last])['section']
    wf.decide(w.hr, inbox[last], 'reject', reason='Please check the number')
    # Something required was turned down: the employee is asked again.
    assert one('SELECT status FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])['status'] == 'pending'
    assert section in ('personal', 'contact', 'emergency', 'ids', 'bank')
    assert auth.resolve_session(auth.login('nabin@test.local', PW).token).must_complete_onboarding


def test_approving_everything_completes_it(world, joiner):
    w, u = world, joiner['user']
    fill_everything(w, u)
    ob.submit(u)
    for i in [i for i in wf.inbox_for(w.hr) if i['objectType'] == 'profile_change']:
        wf.decide(w.hr, i['instanceId'], 'approve')
    row = one('SELECT status, completed_at FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])
    assert row['status'] == 'complete' and row['completed_at'] is not None
    assert one('SELECT dob FROM employee WHERE id = %s', [joiner['emp']])['dob'].isoformat() == '1998-05-01'


def test_nothing_left_to_give_completes_on_opening(world, joiner):
    ob.put_policy(world.hr, {'requiredFields': [], 'photoRequired': False, 'requiredDocumentCategoryIds': []})
    assert ob.state(joiner['user'])['status'] == 'complete'
    assert not auth.resolve_session(auth.login('nabin@test.local', PW).token).must_complete_onboarding


def test_the_audit_trail(world, joiner):
    fill_everything(world, joiner['user'])
    ob.submit(joiner['user'])
    actions = [r['action'] for r in rows("SELECT action FROM audit_log WHERE table_name = 'employee_onboarding' ORDER BY id")]
    assert actions == ['start', 'submit']
    assert json.dumps(actions)


# ---------------------------------------------------------------- HR: the list, reminders, asking, excusing

def test_hr_sees_who_is_onboarding_and_what_is_missing(world, joiner):
    w = world
    got = ob.hr_list(w.hr, {})
    assert got['counts']['pending'] == 1 and got['policy'] == {'enabled': True, 'applyTo': 'new'}
    [row] = got['rows']
    assert (row['employeeId'], row['name'], row['status'], row['waitingDays'], row['hasAccount']) == (
        joiner['emp'], 'Nabin Thapa', 'pending', 0, True)
    assert {'Date of birth', 'PAN', 'Citizenship certificate', 'Passport-size photo'} <= set(row['missing'])
    assert row['lastRemindedAt'] is None and row['waitingForHr'] == []
    # Submitted: it waits for HR now, and what waits is listed.
    fill_everything(w, joiner['user'])
    ob.submit(joiner['user'])
    [row] = ob.hr_list(w.hr, {})['rows']
    assert row['status'] == 'submitted' and row['missing'] == [] and 'Citizenship certificate' in row['waitingForHr']
    assert ob.hr_list(w.hr, {'show': 'complete'})['rows'] == []
    assert Api(w.hr).get('/people/onboarding?show=all').status_code == 200
    with pytest.raises(ForbiddenError):
        ob.hr_list(w.sita, {})


def test_reminders_say_what_is_missing_once_in_20_hours(world, joiner):
    w = world
    before = one('SELECT count(*)::int AS n FROM notification_outbox')['n']
    r = ob.remind(w.hr, {'employeeIds': [joiner['emp'], w.sita_id]})
    assert (r['reminded'], r['complete'], r['skipped']) == (1, 1, 1)      # Sita is not onboarding
    sent = one("SELECT channel, body, payload FROM notification_outbox WHERE template = 'onboarding.reminder'")
    assert sent['channel'] == 'in_app' and sent['payload']['link'] == '/onboarding'
    assert 'Date of birth' in sent['body'] and 'Date of birth' in sent['payload']['missing']
    assert one('SELECT count(*)::int AS n FROM notification_outbox')['n'] == before + 1     # no mail, SMS or push queued
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'remind' AND table_name = 'employee_onboarding'")['n'] == 1
    assert ob.hr_list(w.hr, {})['rows'][0]['lastRemindedAt'] is not None
    # Again within 20 hours: skipped.
    assert ob.remind(w.hr, {'employeeIds': [joiner['emp']]})['recent'] == 1
    with pytest.raises(NotFoundError):
        ob.remind(w.hr, {'employeeIds': [str(w.company.id)]})


def test_a_record_reminder_counts_towards_the_20_hours(world, joiner):
    from empora.reports.people import remind as remind_records
    assert remind_records(world.hr, {'employeeIds': [joiner['emp']], 'kind': 'records'})['reminded'] == 1
    assert ob.remind(world.hr, {'employeeIds': [joiner['emp']]})['recent'] == 1


def test_everything_filled_in_but_not_sent_is_reminded_to_submit(world, joiner):
    w, u = world, joiner['user']
    ob.put_policy(w.hr, {'requiredFields': ['dob'], 'photoRequired': False, 'requiredDocumentCategoryIds': []})
    ob.save_step(u, 'personal', {'dob': '1998-05-01'})
    assert ob.remind(w.hr, {'employeeIds': [joiner['emp']]})['reminded'] == 1
    assert 'review and submit' in one("SELECT body FROM notification_outbox WHERE template = 'onboarding.reminder'")['body']


def test_hr_asks_people_to_complete_their_details(world, joiner):
    w = world
    sita = w.sita_id
    r = ob.ask(w.hr, {'employeeIds': [sita, joiner['emp']]})
    assert (r['asked'], r['alreadyOpen']) == (1, 1)
    assert auth.resolve_session(auth.login(w.sita.email, PW).token).must_complete_onboarding
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'start' AND actor_id = %s", [w.hr.id])['n'] == 1
    # A finished onboarding opens again when HR asks.
    execute("UPDATE employee_onboarding SET status = 'complete' WHERE employee_id = %s", [sita])
    assert ob.ask(w.hr, {'employeeIds': [sita]})['asked'] == 1
    # Nothing missing: nobody is asked.
    execute("UPDATE employee_onboarding SET status = 'complete' WHERE employee_id = %s", [sita])
    ob.put_policy(w.hr, {'requiredFields': [], 'photoRequired': False, 'requiredDocumentCategoryIds': []})
    assert ob.ask(w.hr, {'employeeIds': [sita]}) == {'asked': 0, 'alreadyOpen': 0, 'complete': 1, 'noAccount': 0}
    ob.put_policy(w.hr, {'enabled': False})
    with pytest.raises(BadRequestError):
        ob.ask(w.hr, {'employeeIds': [sita]})
    with pytest.raises(ForbiddenError):
        ob.ask(w.sita, {'employeeIds': [sita]})


def test_hr_waives_an_item_with_a_reason(world, joiner):
    w, u = world, joiner['user']
    with pytest.raises(ValidationError):
        ob.waive(w.hr, joiner['emp'], {'item': 'pan'})
    with pytest.raises(BadRequestError):
        ob.waive(w.hr, joiner['emp'], {'item': 'passport', 'reason': 'Not asked of this person'})
    ob.waive(w.hr, joiner['emp'], {'item': 'pan', 'reason': 'Applying for a PAN; will add it later'})
    assert items(u)['pan'] == 'waived'
    [row] = ob.hr_list(w.hr, {})['rows']
    pan = next(i for i in row['items'] if i['key'] == 'pan')
    assert pan['waived']['reason'] == 'Applying for a PAN; will add it later' and 'PAN' not in row['missing']
    audit = one("SELECT actor_id, after FROM audit_log WHERE action = 'waive_item'")
    assert str(audit['actor_id']) == str(w.hr.id) and audit['after']['reason'].startswith('Applying')
    with pytest.raises(ForbiddenError):
        ob.waive(u, joiner['emp'], {'item': 'dob', 'reason': 'Mine'})


def test_waiving_the_last_missing_item_completes_it(world, joiner):
    ob.put_policy(world.hr, {'requiredFields': ['dob'], 'photoRequired': False, 'requiredDocumentCategoryIds': []})
    assert ob.waive(world.hr, joiner['emp'], {'item': 'dob', 'reason': 'Records lost; HR will add it'}) == {'status': 'complete'}
    assert not auth.resolve_session(auth.login('nabin@test.local', PW).token).must_complete_onboarding


def test_hr_waives_the_whole_onboarding(world, joiner):
    w, u = world, joiner['user']
    ob.save_step(u, 'personal', {'dob': '1998-05-01'})
    assert ob.waive(w.hr, joiner['emp'], {'reason': 'Short contract; HR keeps the papers'}) == {'status': 'waived'}
    row = one('SELECT status, waive_reason, waived_by, draft_enc FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])
    assert (row['status'], row['waive_reason'], str(row['waived_by']), row['draft_enc']) == (
        'waived', 'Short contract; HR keeps the papers', str(w.hr.id), None)
    assert not auth.resolve_session(auth.login('nabin@test.local', PW).token).must_complete_onboarding
    assert one("SELECT after FROM audit_log WHERE action = 'waive'")['after']['reason'] == 'Short contract; HR keeps the papers'
    with pytest.raises(ConflictError):
        ob.waive(w.hr, joiner['emp'], {'reason': 'Again'})
    # Excused people stay excused when HR switches to everyone; asking them opens it again.
    ob.put_policy(w.hr, {'applyTo': 'everyone'})
    assert one('SELECT status FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])['status'] == 'waived'
    assert ob.ask(w.hr, {'employeeIds': [joiner['emp']]})['asked'] == 1
    assert one('SELECT status FROM employee_onboarding WHERE employee_id = %s', [joiner['emp']])['status'] == 'pending'


def test_the_hr_endpoints(world, joiner):
    api = Api(world.hr)
    assert api.post('/people/onboarding/remind', {'employeeIds': [joiner['emp']]}).json()['reminded'] == 1
    assert api.post('/people/onboarding/ask', {'employeeIds': [joiner['emp']]}).json()['alreadyOpen'] == 1
    r = api.post(f"/people/onboarding/{joiner['emp']}/waive", {'item': 'dob', 'reason': 'HR has it on paper'})
    assert r.status_code == 200 and r.json() == {'status': 'pending'}
    assert api.post('/people/onboarding/not-an-id/waive', {'reason': 'x'}).status_code == 400
    assert Api(joiner['user']).get('/people/onboarding').status_code == 403
