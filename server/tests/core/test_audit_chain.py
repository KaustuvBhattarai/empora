"""
SEC-B-08 (WP7): the audit log's keyed chain, its verifier, the anchor outside the database, the alerts, and the
TRUNCATE guards on the audit and punch tables. Tests marked superuser_only tamper with the log the way a database
superuser could; they are skipped in the run as the least-privileged runtime role, which cannot.
"""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from django.db import DatabaseError, connections, transaction

from empora.core import audit_chain as chain
from empora.core.audit import audit
from empora.db.models import AuditChainCheckpoint, AuditLog, NotificationOutbox, SecurityAlert
from tests.core.fixtures import demo, login_as  # noqa: F401
from tests.support.migrations import migration_module
from tests.support.sql import execute, one, rows

RUNTIME_ROLE_RUN = bool(os.environ.get('EMPORA_TEST_FLUSH_DATABASE_URL'))
superuser_only = pytest.mark.skipif(RUNTIME_ROLE_RUN, reason='tampers with the log as a database superuser')
CUTOVER = migration_module('audit_integrity').CUTOVER
NOW = datetime(2026, 11, 15, 6, 0, tzinfo=timezone.utc)


def cut_over() -> None:
    """What the upgrade did: record the head and the rows whose link or hash does not check out as accepted. The
    runtime role may not write checkpoints, so in its run the owner records the cut-over, as the migration does, over the
    owner's connection (test infrastructure, as for the flush). That connection sees only committed rows: the test's own
    rows then count as written after the cut-over, which they are (each carries its MAC)."""
    owner_url = os.environ.get('EMPORA_TEST_FLUSH_DATABASE_URL')
    if not owner_url:
        execute(CUTOVER)
        return
    import psycopg
    with psycopg.connect(owner_url) as owner:
        owner.execute("SET TIME ZONE 'UTC'")
        owner.execute(CUTOVER)


def problems(rep) -> list[tuple]:
    return [(p['id'], p['kind']) for p in rep.problems]


def test_rows_carry_a_keyed_mac_and_keep_the_unkeyed_hash_byte_for_byte(db):
    a = audit('create', 'employee', row_id='x', after={'a': 1})
    b = audit('update', 'employee', row_id='x', before={'a': 1}, after=None)
    r = rows(f'SELECT id, prev_hash, row_hash, row_mac, before IS NULL AS no_before, after::text AS after_text, '
             f'row_hash = {chain.UNKEYED_HASH_SQL} AS trigger_hash FROM audit_log WHERE id IN (%s, %s) ORDER BY id', [a, b])
    assert [x['id'] for x in r] == [a, b] and r[1]['prev_hash'] == r[0]['row_hash']
    assert all(x['trigger_hash'] for x in r)                      # the unkeyed hash is the trigger's, unchanged
    assert all(chain.MAC_RE.match(x['row_mac']) for x in r)
    assert (r[0]['no_before'], r[1]['after_text']) == (True, 'null')   # SQL NULL and the JSON null stay apart
    cut_over()
    assert chain.verify_chain().ok


def pg_utc_text(dt: datetime) -> str:
    """occurred_at::text as PostgreSQL prints a timestamptz in UTC (fractional seconds without trailing zeros)."""
    out = dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    return out + (f'.{dt.microsecond:06d}'.rstrip('0') if dt.microsecond else '') + '+00'


def test_the_legacy_hash_of_a_fixture_row_matches_an_independent_computation(db):
    """Byte compatibility of the unkeyed hash, computed here without the database (assessment 18.8)."""
    rid = audit('golden', 'fixture', row_id='1', after={'a': 1})
    row = AuditLog.objects.get(pk=rid)
    text = '|'.join([row.prev_hash, pg_utc_text(row.occurred_at), '', 'golden', 'fixture', '1', '', '{"a": 1}'])
    assert row.row_hash == hashlib.sha256(text.encode('utf-8')).hexdigest()


def test_the_mac_survives_what_jsonb_does_to_values(db):
    cut_over()
    audit('update', 'salary', row_id='7', before={'amount': Decimal('1.10'), 'rate': 2.0, 'big': 1e16, 'zero': -0.0},
          after={'nested': {'b': [1, 'x', None], 'a': True}, 'name': 'सीता शर्मा', 'when': NOW, 'tiny': 3e-7})
    rep = chain.verify_chain()
    assert rep.ok and rep.checked >= 1, rep.problems


@superuser_only
def test_a_superuser_who_rewrites_a_row_and_recomputes_the_hashes_still_breaks_the_mac(db):
    cut_over()
    a = audit('approve', 'payroll_run', row_id='r1', after={'net': 100})
    b = audit('disburse', 'payroll_run', row_id='r1', after={'net': 100})
    execute('ALTER TABLE audit_log DISABLE TRIGGER audit_log_immutable')
    execute('''UPDATE audit_log SET after = '{"net": 900}' WHERE id = %s''', [a])
    execute(f'UPDATE audit_log SET row_hash = {chain.UNKEYED_HASH_SQL} WHERE id = %s', [a])
    execute('UPDATE audit_log SET prev_hash = (SELECT row_hash FROM audit_log WHERE id = %s) WHERE id = %s', [a, b])
    execute(f'UPDATE audit_log SET row_hash = {chain.UNKEYED_HASH_SQL} WHERE id = %s', [b])
    assert problems(chain.verify_chain()) == [(a, 'mac')]       # links and unkeyed hashes all check out again


@superuser_only
def test_a_row_written_around_hj_audit_append_is_reported(db):
    cut_over()
    audit('create', 'employee', row_id='y')
    execute("INSERT INTO audit_log (action, table_name, row_id, prev_hash, row_hash) VALUES ('sneak', 'x', 'y', '', '')")
    sneak = one("SELECT id FROM audit_log WHERE action = 'sneak'")['id']
    assert problems(chain.verify_chain()) == [(sneak, 'unsigned')]


@superuser_only
def test_forks_recorded_at_cut_over_are_accepted_and_later_ones_are_not(db):
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('old', 'x', '', '')")
    execute('ALTER TABLE audit_log DISABLE TRIGGER audit_log_chain_trg')
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('forked', 'x', %s, %s)",
            ['f' * 64, 'e' * 64])                                  # what the old race left behind
    execute('ALTER TABLE audit_log ENABLE TRIGGER audit_log_chain_trg')
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('old2', 'x', '', '')")
    forked = one("SELECT id FROM audit_log WHERE action = 'forked'")['id']
    cut_over()
    assert AuditChainCheckpoint.objects.filter(kind='fork', audit_id=forked).exists()
    rep = chain.verify_chain()
    assert rep.ok and rep.accepted >= 1, rep.problems
    audit('create', 'employee', row_id='z')
    execute('ALTER TABLE audit_log DISABLE TRIGGER audit_log_chain_trg')
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('late', 'x', %s, %s)",
            ['f' * 64, 'e' * 64])
    late = one("SELECT id FROM audit_log WHERE action = 'late'")['id']
    assert {k for i, k in problems(chain.verify_chain()) if i == late} == {'link', 'hash', 'unsigned'}


@pytest.mark.django_db(transaction=True)
def test_eight_concurrent_writers_never_fork_the_chain():
    start = one('SELECT coalesce(max(id), 0) AS m FROM audit_log')['m']
    barrier, errors = threading.Barrier(8), []

    def writer(n: int) -> None:
        try:
            barrier.wait()
            for i in range(150):
                with transaction.atomic():
                    audit('write', 'probe', row_id=f'{n}-{i}', after={'n': n, 'i': i})
        except Exception as e:  # noqa: BLE001  reported below
            errors.append(e)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors[:3]
    forks = one("SELECT count(*) AS n FROM (SELECT id, prev_hash, coalesce(lag(row_hash) OVER (ORDER BY id), "
                "repeat('0', 64)) AS before FROM audit_log) t WHERE id > %s AND prev_hash <> before", [start])['n']
    assert forks == 0
    rep = chain.verify_chain(from_id=start)
    assert (rep.ok, rep.checked) == (True, 1200), rep.problems


def test_truncate_is_refused_on_the_audit_and_punch_tables_and_new_partitions(db):
    name = one("SELECT public.hj_ensure_punch_partition('2036-02-01') AS n")['n']
    for table in ('audit_log', 'punch_event', name, 'audit_chain_checkpoint', 'security_alert'):
        with pytest.raises(DatabaseError), transaction.atomic():
            execute(f'TRUNCATE {table}')
    if not RUNTIME_ROLE_RUN:            # the owner (here a superuser) may, deliberately, for one transaction
        with transaction.atomic():
            execute("SELECT set_config('empora.maintenance_truncate', 'on', true)")
            execute(f'TRUNCATE {name}')


@superuser_only
def test_ddl_on_the_audit_and_punch_tables_raises_an_alert(db):
    execute('CREATE EVENT TRIGGER hj_ddl_alert_test ON ddl_command_end EXECUTE FUNCTION public.hj_record_ddl()')
    execute('CREATE EVENT TRIGGER hj_drop_alert_test ON sql_drop EXECUTE FUNCTION public.hj_record_drop()')
    execute('ALTER TABLE audit_log DISABLE TRIGGER audit_log_immutable')
    execute('CREATE TABLE public.zz_unwatched (id int)')
    execute("SELECT public.hj_ensure_punch_partition('2036-03-01')")          # the monthly partition is routine
    execute('DROP TRIGGER hj_no_truncate ON security_alert')
    got = list(SecurityAlert.objects.order_by('id').values_list('kind', 'command_tag', 'object_identity'))
    assert got == [('ddl', 'ALTER TABLE', 'public.audit_log'), ('ddl', 'DROP', 'hj_no_truncate on public.security_alert')]


def test_security_alerts_reach_the_administrators_once(login_as):  # noqa: F811
    admin = login_as(['admin'])
    chain.raise_alert('audit_chain', {'problemCount': 1})
    assert chain.notify_alerts(NOW) == 1 and chain.notify_alerts(NOW) == 0
    sent = NotificationOutbox.objects.filter(template='security.alert', user_id=admin.user_id)
    assert sorted(sent.values_list('channel', flat=True)) == ['email', 'in_app']
    assert 'audit_chain' in sent.first().body
    assert SecurityAlert.objects.get().notified_at is not None


def test_the_anchor_goes_outside_the_database_and_catches_a_log_cut_short(db, tmp_path, settings):
    settings.AUDIT_ANCHOR_FILE, settings.AUDIT_ANCHOR_EMAILS = str(tmp_path / 'anchors.jsonl'), ['audit@example.com']
    cut_over()
    last = audit('create', 'employee', row_id='a')
    a = chain.write_anchor(NOW)
    assert a['headId'] == last and chain.last_anchor(settings.AUDIT_ANCHOR_FILE)['rowMac'] == a['rowMac']
    assert NotificationOutbox.objects.filter(template='audit.anchor', to_email='audit@example.com').exists()
    assert chain.verify_chain().ok
    with open(settings.AUDIT_ANCHOR_FILE, 'a') as f:      # an anchor for a row the database no longer has
        f.write(json.dumps({**a, 'headId': last + 1000}) + '\n')
    assert problems(chain.verify_chain()) == [(last + 1000, 'anchor')]


def test_the_nightly_job_verifies_anchors_and_reports_privilege_drift(db, tmp_path, settings):
    settings.AUDIT_ANCHOR_FILE, settings.AUDIT_ANCHOR_EMAILS = str(tmp_path / 'a.jsonl'), []
    settings.DATABASE_SEPARATE_ROLES = {'owner': True, 'gateway': True}
    cut_over()
    audit('create', 'employee', row_id='n')
    out = chain.nightly(NOW)
    assert out['verified']['ok'] and out['anchor']['headId'] is not None
    if RUNTIME_ROLE_RUN:
        assert out['privilegeDrift'] == [] and not SecurityAlert.objects.filter(kind='privileges').exists()
    else:                                   # the suite normally runs as a superuser: exactly what the check is for
        assert out['privilegeDrift'][0] == 'the application serves as the schema owner or a superuser'
        assert SecurityAlert.objects.filter(kind='privileges').exists()


def test_check_deploy_asks_for_an_anchor(settings):
    from empora.core.checks import audit_anchor
    settings.AUDIT_ANCHOR_FILE, settings.AUDIT_ANCHOR_EMAILS = '', []
    assert [w.id for w in audit_anchor(None)] == ['empora.W014']
    settings.AUDIT_ANCHOR_EMAILS = ['admins']
    assert audit_anchor(None) == []


def test_audit_rows_keep_their_columns_for_existing_readers(db):
    rid = audit('create', 'employee', actor_id='0190A0B0-0000-7000-8000-000000000001', row_id=42, after={'k': 'v'})
    row = AuditLog.objects.get(pk=rid)
    assert (str(row.actor_id), row.row_id, row.after, row.before) == ('0190a0b0-0000-7000-8000-000000000001', '42',
                                                                     {'k': 'v'}, None)


def test_the_command_reports_and_an_explained_row_can_be_accepted(db, capsys):
    from django.core.management import call_command
    cut_over()
    audit('create', 'employee', row_id='c')
    call_command('verify_audit_chain')
    assert 'chain intact' in capsys.readouterr().out
    if RUNTIME_ROLE_RUN:
        return
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('old_version', 'x', '', '')")
    odd = one("SELECT id FROM audit_log WHERE action = 'old_version'")['id']
    with pytest.raises(SystemExit):
        call_command('verify_audit_chain')
    assert f'row {odd}: unsigned' in capsys.readouterr().out
    call_command('verify_audit_chain', accept=odd, reason='written by the old version during the upgrade')
    assert chain.verify_chain().ok
    assert AuditLog.objects.filter(action='accept_chain_fault', row_id=str(odd)).exists()
    assert SecurityAlert.objects.filter(kind='audit_accept').exists()


@superuser_only
def test_an_acceptance_without_its_mac_protected_confirmation_is_reported(db):
    cut_over()
    execute("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('forged', 'x', '', '')")
    forged = one("SELECT id FROM audit_log WHERE action = 'forged'")['id']
    execute("SELECT public.hj_accept_audit_row(%s, '{}')", [forged])      # what database access alone allows
    assert {k for _, k in problems(chain.verify_chain())} == {'unsigned', 'acceptance'}
    assert SecurityAlert.objects.filter(kind='audit_accept').exists()

