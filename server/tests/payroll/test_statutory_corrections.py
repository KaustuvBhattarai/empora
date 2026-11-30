"""
Statutory corrections (B9, B11; audit 07 §3.3, §3.5, §4.2; docs/payroll-corrections.md §4):

- new installs ship the SST reading of 07 and the Finance Act 2083 donation cap as approved seed rule versions;
- an existing install gets them as PENDING proposals (migration 0015) that change nothing until a platform
  administrator approves them, and pre-flight lists them meanwhile;
- a period in a projected BS year (2084 onwards) gets a pre-flight warning naming the source;
- labour rules (§5): a final settlement shows when the dues are due (Labour Act Sec 148) and warns when late.
"""
from __future__ import annotations

import importlib
from datetime import date

from django.apps import apps

from empora.db.models import RuleVersion
from empora.lifecycle.service import settlement_status
from empora.payroll import settlement
from empora.payroll.rules import resolve_rules
from empora.payroll.services import approve_rule_version

from .helpers import execute, get, master_data, one, post

proposals = importlib.import_module('empora.db.migrations.0015_statutory_corrections_proposed')


def versions(key):
    return list(RuleVersion.objects.filter(rule_key=key).order_by('valid_from_ad').values(
        'id', 'valid_from_ad', 'valid_to_ad', 'approved_at', 'approval_source', 'supersedes_id', 'value'))


def test_new_installs_ship_the_corrections_approved(demo):
    sst = versions('tax.sst_exemptions')
    assert [(v['valid_from_ad'], v['approval_source'], v['value']) for v in sst] == [
        (date(2025, 7, 17), 'seed', {'regimes': ['ssf'], 'retirementContributors': False})]
    ded = versions('tax.deductions')
    assert [(v['valid_from_ad'], v['valid_to_ad'], v['value']['donationCap'], v['approval_source']) for v in ded] == [
        (date(2025, 7, 17), date(2026, 7, 16), '100000', 'seed'), (date(2026, 7, 17), None, '300000', 'seed')]
    rules, _ = resolve_rules('2026-08-01')
    assert rules['tax.sst_exemptions']['regimes'] == ['ssf'] and rules['tax.deductions']['donationCap'] == '300000'
    assert resolve_rules('2026-01-01')[0]['tax.deductions']['donationCap'] == '100000'


def as_before_the_upgrade():
    """An install seeded before this version: no SST or labour rules, one open-ended tax.deductions version."""
    execute("DELETE FROM rule_version WHERE rule_key IN ('tax.sst_exemptions', 'labour.final_settlement_days', 'labour.deduction_caps') "
            "OR (rule_key = 'tax.deductions' AND valid_from_ad = '2026-07-17')")
    execute("UPDATE rule_version SET valid_to_ad = NULL, valid_to_bs = NULL WHERE rule_key = 'tax.deductions'")


def test_the_upgrade_proposes_them_pending_and_nothing_changes_until_approval(demo, login_as):
    as_before_the_upgrade()
    old = versions('tax.deductions')[0]
    proposals.forward(apps, None)
    proposals.forward(apps, None)   # idempotent
    sst, ded = versions('tax.sst_exemptions'), versions('tax.deductions')
    assert len(sst) == 1 and sst[0]['approved_at'] is None and sst[0]['value']['regimes'] == ['ssf']
    assert len(ded) == 2 and ded[1]['approved_at'] is None and ded[1]['supersedes_id'] == old['id']
    assert ded[1]['value'] == {**old['value'], 'donationCap': '300000'}
    labour = [versions(k) for k in ('labour.final_settlement_days', 'labour.deduction_caps')]
    assert [(len(v), v[0]['approved_at']) for v in labour] == [(1, None), (1, None)]
    assert labour[0][0]['value'] == {'days': 15} and labour[1][0]['value']['recoveryRate'] == '0.33'
    trail = one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'rule_version' AND actor_id IS NULL "
                "AND after->>'source' = 'migration 0015'")
    assert trail['n'] == 4
    # Pending: payroll keeps the old waiver and cap, and pre-flight says what waits.
    rules, _ = resolve_rules('2026-08-01')
    assert 'tax.sst_exemptions' not in rules and 'labour.deduction_caps' not in rules
    assert rules['tax.deductions']['donationCap'] == '100000' and settlement.dues_deadline('2026-08-01') is None
    hr = login_as(['hr']).token
    master_data(demo)
    pid = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(hr, '/runs', {'periodId': pid}).body['id']
    pf = post(hr, f'/runs/{run}/preflight').body
    pending = next(x for x in pf['warnings'] if x['code'] == 'statutory_rules_pending')
    assert 'tax.sst_exemptions from 2025-07-17' in pending['rules'] and 'tax.deductions from 2026-07-17' in pending['rules']
    # Approved (here by the operator's command path): used from their start dates, and the old deductions version ends.
    for v in (sst[0], ded[1]):
        approve_rule_version(v['id'], actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    rules, _ = resolve_rules('2026-08-01')
    assert rules['tax.sst_exemptions']['regimes'] == ['ssf'] and rules['tax.deductions']['donationCap'] == '300000'
    assert versions('tax.deductions')[0]['valid_to_ad'] == date(2026, 7, 16)


def test_a_fresh_database_gets_no_proposals(demo):
    execute('DELETE FROM rule_version')
    proposals.forward(apps, None)
    assert RuleVersion.objects.count() == 0


def test_a_projected_bs_month_is_flagged_at_pre_flight(demo, login_as):
    # The month's own provenance decides (bs_calendar_month, empora/core/bs_months.py): Chaitra 2083's length is
    # unverified until the 2084 notice (audit 07 section 4.1), so it is projected like 2084; a projected month's period
    # and run need an explicit reason (tests/shifts/test_bs_calendar_months.py).
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': {'BASIC': '40000.00'}})
    why = {'projectedOverride': {'reason': 'Paying before the patro is out'}}
    for (y, m), flagged in (((2084, 1), True), ((2083, 12), True), ((2083, 11), False)):
        pid = post(hr, '/periods', {'bsYear': y, 'bsMonth': m, **(why if flagged else {})}).body['period']['id']
        run = post(hr, '/runs', {'periodId': pid, **(why if flagged else {})}).body['id']
        pf = post(hr, f'/runs/{run}/preflight').body
        warn = [x for x in pf['warnings'] if x['code'] == 'projected_calendar']
        assert bool(warn) is flagged
        if (y, m) == (2084, 1):
            assert 'BS 2084-01' in warn[0]['message'] and '2027-04-14' in warn[0]['message']
            assert 'audit 07 section 4.2' in warn[0]['message']


def test_a_final_settlement_shows_when_the_dues_are_due_and_warns_when_late(demo, login_as, monkeypatch):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    post(hr, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': {'BASIC': '30000.00'}})
    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [demo['ram']])
    post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 6})
    pid = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 7}).body['period']['id']
    run = post(hr, '/runs', {'periodId': pid, 'runType': 'final_settlement', 'employeeIds': [demo['ram']]}).body['id']

    def warning(today):
        monkeypatch.setattr(settlement, 'npt_today', lambda: today)
        pf = post(hr, f'/runs/{run}/preflight').body
        return [x for x in pf['warnings'] if x['code'] in ('settlement_due', 'settlement_late')]

    [due] = warning(date(2026, 10, 20))
    assert (due['code'], due['dueDate']) == ('settlement_due', '2026-10-25')
    assert 'within 15 days of the exit (2026-10-10)' in due['message'] and 'Labour Act Sec 148' in due['message']
    assert '5 days left' in due['message']
    [late] = warning(date(2026, 11, 1))
    assert late['code'] == 'settlement_late' and '7 days late' in late['message']
    # The leaver's exit shows it too, as the first payroll step.
    status = settlement_status(demo['company_id'], demo['ram'], date(2026, 10, 10))
    assert status['duesDeadline'] == {'dueDate': '2026-10-25', 'days': 15, 'daysLeft': -7}
    assert status['steps'][0].startswith('Pay the final dues by 2026-10-25') and '7 days late' in status['steps'][0]
    # No approved rule, no deadline (an existing install before approval).
    execute("DELETE FROM rule_version WHERE rule_key = 'labour.final_settlement_days'")
    assert warning(date(2026, 11, 1)) == []
