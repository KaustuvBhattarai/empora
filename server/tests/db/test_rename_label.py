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
