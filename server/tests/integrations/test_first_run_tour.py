"""The web app's first-run tour: who is sent through it (mustSeeTour on the signed-in user) and POST /auth/me/tour,
which marks it finished or skipped."""
import importlib
import json

from django.db import connection
from django.test import Client

from empora.db.models import AppUser, AuditLog
from tests.web.factories import make_company, make_employee, make_user, sign_in

migration = importlib.import_module('empora.db.migrations.0160_app_user_tour_seen')
SAME_SITE = {'HTTP_ORIGIN': 'http://testserver'}


def signed_in(user) -> Client:
    c = Client()
    sign_in(c, user)
    return c


def me(c: Client) -> dict:
    r = c.get('/api/v1/auth/me')
    assert r.status_code == 200
    return r.json()['user']


def finish(c: Client, result: str = 'done'):
    return c.post('/api/v1/auth/me/tour', json.dumps({'result': result}), content_type='application/json', **SAME_SITE)


def tour_audits(user_id) -> int:
    return AuditLog.objects.filter(action='tour_seen', table_name='app_user', row_id=str(user_id)).count()


def test_the_migration_marks_every_existing_account_as_having_seen_the_tour(db):
    co = make_company()
    people = [make_user(co, employee=make_employee(co)), make_user(co, roles=('admin',))]
    assert AppUser.objects.filter(pk__in=[u.id for u in people], tour_seen_at__isnull=True).count() == 2
    with connection.cursor() as cur:              # run the migration again over accounts that exist already
        cur.execute(migration.REVERSE)
        cur.execute(migration.FORWARD)
    assert AppUser.objects.filter(pk__in=[u.id for u in people], tour_seen_at__isnull=False).count() == 2
    assert me(signed_in(people[0]))['mustSeeTour'] is False
    # An account made afterwards has not seen it.
    newcomer = make_user(co, employee=make_employee(co))
    assert AppUser.objects.get(pk=newcomer.id).tour_seen_at is None


def test_a_new_employee_account_is_sent_through_the_tour(db):
    co = make_company()
    user = make_user(co, employee=make_employee(co))
    c = Client()
    r = c.post('/api/v1/auth/login', json.dumps({'email': user.email, 'password': 'correct-horse-battery-staple'}),
               content_type='application/json')
    assert r.status_code == 200 and r.json()['user']['mustSeeTour'] is True
    assert me(c)['mustSeeTour'] is True


def test_an_account_without_an_employee_record_is_not(db):
    co = make_company()
    admin = make_user(co, roles=('admin',))
    assert AppUser.objects.get(pk=admin.id).tour_seen_at is None
    assert me(signed_in(admin))['mustSeeTour'] is False


def test_finishing_or_skipping_clears_it_once_and_a_second_call_is_harmless(db):
    co = make_company()
    user = make_user(co, employee=make_employee(co))
    c = signed_in(user)
    r = finish(c, 'skipped')
    assert r.status_code == 200 and r.json()['user']['mustSeeTour'] is False
    assert r.json()['user']['id'] == user.id
    assert me(c)['mustSeeTour'] is False
    stamped = AppUser.objects.get(pk=user.id).tour_seen_at
    assert stamped is not None and tour_audits(user.id) == 1
    entry = AuditLog.objects.get(action='tour_seen', row_id=str(user.id))
    assert str(entry.actor_id) == user.id and entry.after == {'result': 'skipped'}
    again = finish(c, 'done')                       # a replay from the menu
    assert again.status_code == 200 and again.json()['user']['mustSeeTour'] is False
    assert AppUser.objects.get(pk=user.id).tour_seen_at == stamped and tour_audits(user.id) == 1


def test_the_call_checks_its_body_and_needs_a_session(db):
    co = make_company()
    user = make_user(co, employee=make_employee(co))
    c = signed_in(user)
    assert finish(c, 'later').status_code == 400
    assert c.post('/api/v1/auth/me/tour', '{}', content_type='application/json', **SAME_SITE).status_code == 400
    assert finish(Client()).status_code == 401
    assert c.get('/api/v1/auth/me/tour').status_code == 404
    assert me(c)['mustSeeTour'] is True and tour_audits(user.id) == 0


def test_it_waits_until_the_password_is_changed(db):
    co = make_company()
    user = make_user(co, employee=make_employee(co), must_change_password=True)
    c = signed_in(user)
    assert finish(c).status_code == 403
    assert AppUser.objects.get(pk=user.id).tour_seen_at is None


def test_another_companys_account_is_unaffected(db):
    ours, theirs = make_company(), make_company()
    mine = make_user(ours, employee=make_employee(ours))
    other = make_user(theirs, employee=make_employee(theirs))
    colleague = make_user(ours, employee=make_employee(ours))
    assert finish(signed_in(mine)).status_code == 200
    assert me(signed_in(other))['mustSeeTour'] is True
    assert me(signed_in(colleague))['mustSeeTour'] is True
    seen = AppUser.objects.filter(pk__in=[mine.id, other.id, colleague.id], tour_seen_at__isnull=False)
    assert [str(pk) for pk in seen.values_list('id', flat=True)] == [mine.id]


def test_it_waits_while_the_onboarding_steps_hold_the_person(db):
    # The tour starts after self-onboarding is submitted, never on top of it (it points at pages the gate keeps closed).
    from empora.db.models import EmployeeOnboarding
    co = make_company()
    emp = make_employee(co)
    user = make_user(co, employee=emp)
    row = EmployeeOnboarding.objects.create(company_id=co.id, employee_id=emp.id, status='pending')
    u = me(signed_in(user))
    assert u['mustCompleteOnboarding'] is True and u['mustSeeTour'] is False
    EmployeeOnboarding.objects.filter(pk=row.pk).update(status='submitted')
    u = me(signed_in(user))
    assert u['mustCompleteOnboarding'] is False and u['mustSeeTour'] is True
