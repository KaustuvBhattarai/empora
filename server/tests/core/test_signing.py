"""
SEC-B-16 (WP7): payroll and workflow approvals are signed with a key held outside the database (Ed25519, derived from
the data key) and verified before a pay run is locked, which settles its payouts.
"""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from empora.core import crypto, signing
from empora.core.audit import audit
from empora.core.errors import ConflictError
from empora.db.models import PayrollRun, SecurityAlert
from empora.payroll.runs import approve_run, ensure_period, lock_run
from tests.core.fixtures import demo, login_as  # noqa: F401
from tests.support.migrations import migration_module
from tests.support.sql import execute

RUNTIME_ROLE_RUN = bool(os.environ.get('EMPORA_TEST_FLUSH_DATABASE_URL'))
superuser_only = pytest.mark.skipif(RUNTIME_ROLE_RUN, reason='records a cut-over as the migration (owner) does')


def test_a_signature_names_its_key_version_and_checks_with_the_public_key_alone(db):
    sig = signing.sign_approval('payroll_run', '{"runId":"r1"}')
    assert signing.SIGNATURE_RE.match(sig) and sig.startswith('ed25519:k1:')
    assert signing.approval_status('payroll_run', '{"runId":"r1"}', sig) == 'valid'
    assert signing.approval_status('payroll_run', '{"runId":"r2"}', sig) == 'invalid'
    assert signing.approval_status('workflow_action', '{"runId":"r1"}', sig) == 'invalid'      # bound to its kind
    pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(signing.public_key()))
    pub.verify(base64.b64decode(sig.split(':', 2)[2]), signing._message('payroll_run', '{"runId":"r1"}'))


def test_a_retired_key_version_leaves_its_signatures_unverifiable_not_invalid(db, settings):
    settings.DATA_ENCRYPTION_KEYS = f'2:{base64.b64encode(os.urandom(32)).decode()}'
    crypto.field_cipher.cache_clear()
    sig = signing.sign_approval('payroll_run', 'p')
    assert sig.startswith('ed25519:k2:')
    settings.DATA_ENCRYPTION_KEYS = ''
    crypto.field_cipher.cache_clear()
    assert signing.approval_status('payroll_run', 'p', sig) == 'unverifiable'


def test_unkeyed_hashes_count_only_from_before_the_cut_over(db):
    legacy = 'sha256:' + hashlib.sha256(b'payload').hexdigest()
    assert signing.approval_status('payroll_run', 'payload', legacy, before_cutover=True) == 'legacy'
    assert signing.approval_status('payroll_run', 'payload', legacy) == 'invalid'
    assert signing.approval_status('payroll_run', 'other', legacy, before_cutover=True) == 'invalid'


def test_workflow_decisions_are_signed_and_checked(db):
    from empora.workflow.service import _iso_ms, signature_of
    at = datetime(2026, 11, 2, 4, 19, 0, 123000, tzinfo=timezone.utc)
    sig = signature_of('i-1', 0, 'u-1', 'approve', at)
    assert sig.startswith('ed25519:k1:') and sig == signature_of('i-1', 0, 'u-1', 'approve', at)   # deterministic
    assert signing.workflow_action_status('i-1', 0, 'u-1', 'approve', at, sig) == 'valid'
    assert signing.workflow_action_status('i-1', 0, 'u-1', 'reject', at, sig) == 'invalid'
    old = hashlib.sha256(f'i-1|0|u-1|approve|{_iso_ms(at)}'.encode()).hexdigest()
    cut = at + timedelta(days=1)
    assert signing.workflow_action_status('i-1', 0, 'u-1', 'approve', at, old, cutover_at=cut) == 'legacy'
    assert signing.workflow_action_status('i-1', 0, 'u-1', 'approve', at, old, cutover_at=at - timedelta(days=1)) == 'invalid'


@pytest.fixture
def approved(demo, login_as):  # noqa: F811
    """A reviewed run approved by a second HR user through approve_run, as the pay run page does."""
    cid = demo['company_id']
    maker, checker = login_as(['hr']), login_as(['hr'])
    period = ensure_period(cid, 2083, 5)
    run = PayrollRun.objects.create(company_id=cid, period_id=period['id'], status='reviewed', maker_id=maker.user_id,
                                    totals={'gross': '100000.00', 'net': '88000.00', 'employees': 2})
    out = approve_run(cid, str(run.id), checker.user_id, ['hr'])
    return cid, str(run.id), out, checker


def test_an_approved_run_verifies_and_changed_totals_stop_the_lock(approved):
    cid, run_id, out, checker = approved
    assert out['signature'].startswith('ed25519:k1:')
    assert signing.payroll_approval(cid, run_id) == {'status': 'valid', 'reason': None}
    PayrollRun.objects.filter(pk=run_id).update(totals={'gross': '100000.00', 'net': '98000.00', 'employees': 2})
    got = signing.payroll_approval(cid, run_id)
    assert got['status'] == 'invalid' and 'totals changed' in got['reason']
    with pytest.raises(ConflictError, match='approval does not verify'):
        lock_run(cid, run_id, checker.user_id)
    assert PayrollRun.objects.get(pk=run_id).status == 'approved'
    assert SecurityAlert.objects.filter(kind='approval_signature').exists()


def test_a_run_whose_signature_was_replaced_or_approver_changed_is_refused(approved, login_as):  # noqa: F811
    cid, run_id, out, _ = approved
    forged = signing.sign_approval('payroll_run', json.dumps({'runId': run_id}))
    PayrollRun.objects.filter(pk=run_id).update(approval_signature=forged)
    assert 'not the one recorded' in signing.payroll_approval(cid, run_id)['reason']
    PayrollRun.objects.filter(pk=run_id).update(approval_signature=out['signature'], checker_id=login_as(['hr']).user_id)
    assert 'another approver' in signing.payroll_approval(cid, run_id)['reason']


@superuser_only
def test_a_run_approved_before_the_upgrade_keeps_its_unkeyed_hash(demo, login_as):  # noqa: F811
    cid = demo['company_id']
    checker = login_as(['hr'])
    period = ensure_period(cid, 2083, 6)
    totals = {'gross': '5000.00', 'net': '4500.00'}
    run = PayrollRun.objects.create(company_id=cid, period_id=period['id'], status='approved', totals=totals,
                                    checker_id=checker.user_id)
    payload = json.dumps({'runId': str(run.id), 'totals': totals, 'approverId': checker.user_id,
                          'at': '2026-10-01T00:00:00.000Z'}, separators=(',', ':'))
    old = 'sha256:' + hashlib.sha256(payload.encode()).hexdigest()       # what the TS-era approve_run wrote
    PayrollRun.objects.filter(pk=run.pk).update(approval_signature=old)
    execute("INSERT INTO audit_chain_checkpoint (kind, audit_id, row_hash) "
            "SELECT 'cutover', coalesce(max(id), 0), '' FROM audit_log")      # an upgrade before this approval
    audit('approve', 'payroll_run', actor_id=checker.user_id, row_id=str(run.id), after={'signature': old, 'payload': payload})
    assert signing.payroll_approval(cid, str(run.id))['status'] == 'invalid'          # written after the cut-over
    execute("INSERT INTO audit_chain_checkpoint (kind, audit_id, row_hash) "
            "SELECT 'cutover', max(id), '' FROM audit_log")                        # the upgrade happens after it
    assert signing.payroll_approval(cid, str(run.id)) == {'status': 'legacy', 'reason': None}


@superuser_only
def test_a_run_approved_before_the_upgrade_with_no_audit_record_stays_lockable_as_it_was(demo, login_as):  # noqa: F811
    cid = demo['company_id']
    checker = login_as(['hr'])
    period = ensure_period(cid, 2083, 7)
    run = PayrollRun.objects.create(company_id=cid, period_id=period['id'], status='approved', checker_id=checker.user_id,
                                    totals={'gross': '7000.00', 'net': '6300.00'}, approval_signature='sha256:' + '0' * 64)
    assert signing.payroll_approval(cid, str(run.id))['status'] == 'invalid'      # no audit record and no snapshot
    from django.db import connection
    with connection.cursor() as cur:                                            # what the upgrade records
        cur.execute(migration_module('punch_signatures').LEGACY_APPROVALS)
    assert signing.require_payroll_approval(cid, str(run.id)) == {'status': 'legacy', 'reason': None}
    PayrollRun.objects.filter(pk=run.pk).update(totals={'gross': '7000.00', 'net': '6900.00'})
    got = signing.payroll_approval(cid, str(run.id))
    assert got['status'] == 'invalid' and 'after the upgrade' in got['reason']


def test_the_nightly_check_alerts_on_an_approval_that_no_longer_verifies(approved):
    from django.core.management import call_command
    cid, run_id, _, _ = approved
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    assert signing.verify_recent(since)['payroll'] == {'valid': 1}
    PayrollRun.objects.filter(pk=run_id).update(totals={'gross': '1.00', 'net': '1.00', 'employees': 2})
    got = signing.verify_recent(since)
    assert got['payroll'] == {'invalid': 1} and got['problems'] >= 1
    alert = SecurityAlert.objects.filter(kind='signatures').latest('id')
    assert {'object': 'payroll_run', 'id': run_id} in [{k: b[k] for k in ('object', 'id')} for b in alert.detail['first']]
    with pytest.raises(SystemExit):
        call_command('verify_signatures', '--days', '1')


def test_check_deploy_asks_to_pin_the_gateway_signing_key(settings):
    from empora.core.checks import trusted_signing_keys
    settings.GATEWAY_TRUSTED_SIGNING_KEYS = ''
    assert [w.id for w in trusted_signing_keys(None)] == ['empora.W015']
    settings.GATEWAY_TRUSTED_SIGNING_KEYS = 'ed25519:' + 'f' * 32
    assert trusted_signing_keys(None) == []
