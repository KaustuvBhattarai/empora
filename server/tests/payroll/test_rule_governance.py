"""
Statutory rule versions are install-wide, so only a platform administrator adds or approves them, never alone, and
payroll uses approved versions only (SEC-A-01, SEC-A-27 note 8, SEC-C-01 for the model scope).
"""
from __future__ import annotations

import importlib
import json

import pytest
from django.core.management import call_command
from django.db import connection

from hajiri.core.clock import npt_today
from hajiri.db.models import Company, RuleVersion
from hajiri.payroll.rules import pending_in_force, resolve_rules
from tests.web.factories import make_platform_admin

from .helpers import get, one, patch, post, rows

SSF = {'employee': '0.12', 'employer': '0.20', 'allocation': {'medical': '0.01', 'accident': '0.014', 'dependent': '0.0027',
                                                             'old_age': '0.2933'}}


def _body(**kw):
    today = npt_today().isoformat()
    return {'ruleKey': 'ssf.rates', 'validFromAd': today, 'validFromBs': '2083-07-29', 'value': SSF,
            'sourceUrl': 'https://ssf.gov.np/circular', **kw}


@pytest.fixture
def w(demo, login_as):
    other = Company.objects.create(code='SIS', name_en='Sister Pvt. Ltd.')
    other_admin = login_as(['admin'], company_id=str(other.id))
    other_hr = login_as(['hr'], company_id=str(other.id))
    a_tok, a = make_platform_admin(demo['company_id'])
    b_tok, b = make_platform_admin(demo['company_id'])
    return {'demo': demo, 'admin': login_as(['admin']), 'hr': login_as(['hr']), 'other': other, 'other_admin': other_admin,
            'other_hr': other_hr, 'pa': a_tok, 'pa_user': a, 'pb': b_tok, 'pb_user': b, 'login_as': login_as}


def test_a_company_admin_or_hr_cannot_add_or_approve_install_wide_rules(w):
    for who in ('admin', 'hr', 'other_admin', 'other_hr'):
        r = post(w[who].token, '/rules', _body())
        assert r.status == 403, who
        assert 'platform administrator' in r.body['error']
    created = post(w['pa'], '/rules', _body())
    assert created.status == 201 and created.body['status'] == 'pending'
    for who in ('admin', 'hr', 'other_admin'):
        assert post(w[who].token, f"/rules/{created.body['id']}/approve").status == 403, who
    assert one('SELECT approved_at FROM rule_version WHERE id = %s', [created.body['id']])['approved_at'] is None


def test_payroll_uses_only_approved_versions_and_the_creator_cannot_approve(w):
    today = npt_today().isoformat()
    before, _ = resolve_rules(today)
    assert before['ssf.rates']['employee'] == '0.11'
    created = post(w['pa'], '/rules', _body())
    rid = created.body['id']
    # Pending: every company's payroll still uses the approved version, and preflight would say why.
    assert resolve_rules(today)[0]['ssf.rates']['employee'] == '0.11'
    assert [str(r['id']) for r in pending_in_force(today)] == [rid]
    own = post(w['pa'], f'/rules/{rid}/approve')
    assert own.status == 403 and own.body['error'] == 'a different platform administrator must approve a rule version you added'
    ok = post(w['pb'], f'/rules/{rid}/approve')
    assert ok.status == 200
    rules, ids = resolve_rules(today)
    assert rules['ssf.rates']['employee'] == '0.12' and rid in ids
    row = one('SELECT approved_by, approval_source, created_by FROM rule_version WHERE id = %s', [rid])
    assert (str(row['approved_by']), row['approval_source'], str(row['created_by'])) == (w['pb_user'].id, 'user', w['pa_user'].id)
    assert post(w['pb'], f'/rules/{rid}/approve').status == 409
    assert {'create', 'approve'} <= {r['action'] for r in rows('SELECT action FROM audit_log WHERE row_id = %s', [rid])}


def test_the_value_is_checked_against_what_payroll_reads_and_null_is_refused(w):
    assert post(w['pa'], '/rules', _body(value=None)).body['issues'][0] == {'path': 'value', 'message': 'a rule version needs a value'}
    no_value = {k: v for k, v in _body().items() if k != 'value'}
    assert post(w['pa'], '/rules', no_value).status == 400
    bad = post(w['pa'], '/rules', _body(value={'employee': 'lots', 'employer': '0.2'}))
    assert bad.status == 400
    assert {'path': 'value.employee', 'message': 'must be a number'} in bad.body['issues']
    assert {'path': 'value.allocation', 'message': 'must be an object of fund to rate'} in bad.body['issues']
    tax = post(w['pa'], '/rules', _body(ruleKey='tax.schedule', value={'fiscalYearStart': 2084, 'nonResidentRate': '0.25',
                                                                       'bands': {'all': [{'upTo': '100', 'rate': '1.5'}]}}))
    assert tax.status == 400
    assert {i['path'] for i in tax.body['issues']} == {'value.bands.all.0.rate', 'value.bands.all.0.upTo'}
    # A key the engine does not know (a company formula may read it) only needs a value.
    assert post(w['pa'], '/rules', _body(ruleKey='company.custom', value={'x': 1})).status == 201
    assert RuleVersion.objects.filter(value__isnull=True).count() == 0


def test_a_version_supersedes_only_the_same_rule_and_closes_it_when_approved(w):
    pf = one("SELECT id FROM rule_version WHERE rule_key = 'pf.rates'")['id']
    ssf = one("SELECT id, valid_to_ad FROM rule_version WHERE rule_key = 'ssf.rates'")
    wrong = post(w['pa'], '/rules', _body(supersedesId=str(pf)))
    assert wrong.status == 400 and 'same rule' in wrong.body['error']
    created = post(w['pa'], '/rules', _body(supersedesId=str(ssf['id'])))
    assert created.status == 201
    # Nothing closes while the new version is pending (no gap in the rules payroll uses).
    assert one('SELECT valid_to_ad FROM rule_version WHERE id = %s', [ssf['id']])['valid_to_ad'] is None
    post(w['pb'], f"/rules/{created.body['id']}/approve")
    closed = one('SELECT valid_to_ad FROM rule_version WHERE id = %s', [ssf['id']])['valid_to_ad']
    assert closed is not None and closed.isoformat() < npt_today().isoformat()


def test_approval_tells_the_payroll_staff_of_every_company(w):
    rid = post(w['pa'], '/rules', _body()).body['id']
    post(w['pb'], f'/rules/{rid}/approve')
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'payroll.rule.approved'")}
    assert {w['hr'].user_id, w['other_hr'].user_id, w['admin'].user_id, w['other_admin'].user_id} <= told
    # The other platform administrator was asked to approve when it was added.
    asked = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'payroll.rule.pending'")}
    assert asked == {w['pb_user'].id}


def test_the_list_says_who_may_approve(w):
    rid = post(w['pa'], '/rules', _body()).body['id']
    mine = {r['id']: r for r in get(w['pa'], '/rules').body['rules']}
    theirs = get(w['pb'], '/rules').body
    hr = get(w['hr'].token, '/rules').body
    assert mine[rid]['status'] == 'pending' and mine[rid]['canApprove'] is False
    assert theirs['canManage'] is True and {r['id']: r for r in theirs['rules']}[rid]['canApprove'] is True
    assert hr['canManage'] is False and not any(r['canApprove'] for r in hr['rules'])
    assert {r['approval_source'] for r in hr['rules'] if r['id'] != rid} == {'seed'}


def test_an_install_with_a_standalone_company_has_no_platform_admin_in_the_app(w):
    # A company outside the group: nobody is a platform administrator any more (only the command line path is left).
    Company.objects.create(code='SOLO', name_en='Standalone Ltd.')
    r = post(w['pa'], '/rules', _body())
    assert r.status == 403


def test_statutory_components_lock_active_condition_and_taxable(w):
    hr = w['hr'].token
    for body in ({'active': False}, {'taxable': True}, {'condition': 'basic > 0'}):
        r = patch(hr, '/components/SSF_EE', body)
        assert r.status == 403 and r.body['error'] == 'statutory components are locked (plan §13.8)', body
    # Sending the current values back with a label change is fine.
    assert patch(hr, '/components/SSF_EE', {'nameEn': 'SSF (employee)', 'active': True, 'taxable': False}).status == 200
    assert patch(hr, '/components/ALLOWANCE', {'active': False}).status == 200


def test_rule_versions_are_not_company_data():
    assert not hasattr(RuleVersion, 'company_scope')
    assert not hasattr(RuleVersion.objects, 'for_company')


def _migration():
    return importlib.import_module('hajiri.db.migrations.0009_rule_version_platform_approval')


def test_the_migration_keeps_pay_unchanged_and_leaves_future_versions_pending(demo, login_as):
    """Old-shape data: unapproved versions in force (payroll used them), a future one, one approved by HR."""
    hr = login_as(['hr'])
    m = _migration()
    execute = connection.cursor().execute
    RuleVersion.objects.update(approved_at=None, approval_source=None, approval_note=None)
    old = RuleVersion.objects.filter(rule_key='pf.rates').values_list('id', flat=True).first()
    RuleVersion.objects.filter(pk=old).update(approved_by_id=hr.user_id, approved_at='2026-01-01T00:00:00Z')
    future = RuleVersion.objects.create(rule_key='min_wage', valid_from_ad='2099-07-17', valid_from_bs='2156-04-01',
                                        value={'basic': '1', 'dearness': '1', 'total': '2', 'daily': '1', 'hourly': '1',
                                               'partTimeHourly': '1'})
    connection.cursor().execute("""INSERT INTO audit_log (actor_id, action, table_name, row_id, prev_hash, row_hash)
                                   VALUES (%s, 'create', 'rule_version', %s, '', '')""", [hr.user_id, str(future.pk)])
    for sql in m.FORWARD:
        execute(sql)
    by_key = {(r['rule_key'], str(r['valid_from_ad'])): r for r in
              rows('SELECT rule_key, valid_from_ad, approved_at, approval_source, approval_note, created_by FROM rule_version')}
    assert by_key[('pf.rates', '2017-09-04')]['approval_source'] == 'legacy'
    assert by_key[('ssf.rates', '2019-07-17')]['approval_source'] == 'migration'
    assert 'Not used by any payroll run yet' in by_key[('ssf.rates', '2019-07-17')]['approval_note']
    assert by_key[('min_wage', '2099-07-17')]['approved_at'] is None
    assert str(by_key[('min_wage', '2099-07-17')]['created_by']) == hr.user_id
    # Resolution is what it was: every required rule is still there.
    rules, _ = resolve_rules(npt_today().isoformat())
    assert rules['ssf.rates']['employee'] == '0.11'
    approved = one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'rule_version' AND action = 'approve' AND actor_id IS NULL")['n']
    assert approved == RuleVersion.objects.filter(approval_source='migration').count() > 0
    # Idempotent, and reversible.
    for sql in m.FORWARD:
        execute(sql)
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'rule_version' AND action = 'approve' AND actor_id IS NULL")['n'] == approved
    for sql in m.BACKWARD:
        execute(sql)
    assert RuleVersion.objects.filter(approval_source='migration', approved_at__isnull=False).count() == 0
    assert RuleVersion.objects.filter(pk=old, approved_at__isnull=False).exists()


def test_the_inventory_and_the_command_line_path(demo, login_as, capsys, tmp_path):
    hr = login_as(['hr'])
    ops = login_as(['admin'])
    RuleVersion.objects.create(rule_key='ssf.rates', valid_from_ad='2099-01-01', valid_from_bs='2155-09-17', value={'employee': 'x'})
    call_command('statutory_rules', 'inventory', '--json')
    inv = json.loads(capsys.readouterr().out)
    bad = next(r for r in inv if r['validFromAd'] == '2099-01-01')
    assert bad['status'] == 'pending' and bad['valueOk'] is False and bad['inForceToday'] is False
    assert {r['approvalSource'] for r in inv if r['status'] == 'approved'} == {'seed'}
    value = tmp_path / 'ssf.json'
    value.write_text(json.dumps(SSF))
    call_command('statutory_rules', 'add', '--key', 'ssf.rates', '--from-ad', '2098-07-17', '--from-bs', '2155-04-01',
                 '--value-file', str(value), '--by', hr.email)
    rid = capsys.readouterr().out.split()[1]
    from django.core.management.base import CommandError
    with pytest.raises(CommandError, match='a different platform administrator'):
        call_command('statutory_rules', 'approve', rid, '--by', hr.email)
    call_command('statutory_rules', 'approve', rid, '--by', ops.email, '--note', 'checked against the gazette')
    row = one('SELECT approval_source, approval_note, approved_by FROM rule_version WHERE id = %s', [rid])
    assert (row['approval_source'], row['approval_note'], str(row['approved_by'])) == ('cli', 'checked against the gazette', ops.user_id)
    with pytest.raises(CommandError, match='needs a value|must be'):
        bad_value = tmp_path / 'bad.json'
        bad_value.write_text('null')
        call_command('statutory_rules', 'add', '--key', 'ssf.rates', '--from-ad', '2097-07-17', '--from-bs', '2154-04-01',
                     '--value-file', str(bad_value), '--by', hr.email)
