"""A database from before the rename to Empora: `manage.py migrate` moves its migration log and content types from the
app label 'hajiri' to 'empora' once, then migrates as usual; the TRUNCATE guard reads the renamed setting."""
import pytest
from django.db import connection

from empora.db.management.commands.migrate import relabel


def _counts():
    with connection.cursor() as cur:
        cur.execute("SELECT app, count(*) FROM django_migrations WHERE app IN ('hajiri', 'empora') GROUP BY app")
        migrations = dict(cur.fetchall())
        cur.execute("SELECT app_label, count(*) FROM django_content_type WHERE app_label IN ('hajiri', 'empora') "
                    'GROUP BY app_label')
        return migrations, dict(cur.fetchall())


@pytest.mark.django_db
def test_an_old_database_is_relabelled_once():
    before_migrations, before_types = _counts()
    assert set(before_migrations) == {'empora'}
    with connection.cursor() as cur:
        cur.execute("UPDATE django_migrations SET app = 'hajiri' WHERE app = 'empora'")
        cur.execute("UPDATE django_content_type SET app_label = 'hajiri' WHERE app_label = 'empora'")

    assert relabel() is True
    assert _counts() == (before_migrations, before_types)
    assert relabel() is False                      # once: a database that knows 'empora' is left alone
    assert _counts() == (before_migrations, before_types)


@pytest.mark.django_db
def test_a_database_with_both_labels_is_not_touched():
    with connection.cursor() as cur:
        cur.execute("INSERT INTO django_migrations (app, name, applied) VALUES ('hajiri', '0001_initial', now())")
    before = _counts()
    assert relabel() is False
    assert _counts() == before


@pytest.mark.django_db
def test_the_truncate_guard_reads_the_renamed_setting():
    with connection.cursor() as cur:
        cur.execute("SELECT prosrc FROM pg_proc WHERE proname = 'hj_forbid_truncate'")
        source = cur.fetchone()[0]
    assert "current_setting('empora.maintenance_truncate', true)" in source
    assert 'hajiri' not in source


@pytest.mark.django_db
def test_placeholder_sign_in_addresses_move_to_the_new_domain():
    from django.apps import apps

    from empora.db.models import AppUser, AuditLog
    from tests.support.migrations import migration_module
    step = migration_module('placeholder_sign_in_domain')
    a = AppUser.objects.create(email='admin@hajiri.local', name='Admin', password_hash='x', roles=['admin'])
    b = AppUser.objects.create(email='hr@hajiri.local', name='HR', password_hash='x', roles=['hr'])
    AppUser.objects.create(email='hr@empora.local', name='HR already', password_hash='x', roles=['hr'])
    keep = AppUser.objects.create(email='someone@example.com', name='Someone', password_hash='x')
    audits = AuditLog.objects.filter(table_name='app_user').count()

    with connection.schema_editor() as editor:
        step.forward(apps, editor)
    a.refresh_from_db(); b.refresh_from_db(); keep.refresh_from_db()
    assert (a.email, b.email, keep.email) == ('admin@empora.local', 'hr@hajiri.local', 'someone@example.com')
    assert a.password_hash == 'x' and a.roles == ['admin']
    assert AuditLog.objects.filter(table_name='app_user').count() == audits + 1

    with connection.schema_editor() as editor:
        step.backward(apps, editor)
    a.refresh_from_db()
    assert a.email == 'admin@hajiri.local'
