"""The Calculate & review views of a pay run (docs/rigo-parity/07-payroll-processing.md PP-7; empora/payroll/review.py)."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from .helpers import attendance_for, execute, get, master_data, one, post

BHADRA = ('2026-08-17', '2026-09-16')


@pytest.fixture
def run(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    attendance_for(demo['sita'], *BHADRA, absent=('2026-08-20', '2026-08-21', '2026-08-24'))
    attendance_for(demo['ram'], *BHADRA)
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run_id = post(hr, '/runs', {'periodId': period}).body['id']
    assert post(hr, f'/runs/{run_id}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'BONUS', 'amount': '5000.00',
                                                           'note': 'spot bonus'}]}).status == 201
    assert post(hr, f'/runs/{run_id}/compute').status == 200
    return {'hr': hr, 'demo': demo, 'id': run_id}


def test_views_filters_and_flags_in_words(run):
    hr, demo, rid = run['hr'], run['demo'], run['id']
    total = get(hr, f'/runs/{rid}/payslips').body
    assert total['view'] == 'total' and total['totals']['count'] == 2
    codes = [c['code'] for c in total['columns']]
    assert 'BASIC' in codes and 'SSF_EE' in codes and 'ROUNDING' not in codes
    for r in total['rows']:
        # Every flag reads as words, never only the code.
        assert all(f['text'] and f['text'] != f['code'] for f in r['flags'])
    # The totals are the sums of the rows and agree with the run.
    assert D(total['totals']['net']) == sum(D(r['net']) for r in total['rows'])
    assert D(total['totals']['net']) == D(get(hr, f'/runs/{rid}').body['run']['totals']['net'])

    # Adjustments: exactly the people with one-time inputs; Arrears: nobody in a regular run.
    adjusted = get(hr, f'/runs/{rid}/payslips', {'view': 'adjusted'}).body
    assert [r['empCode'] for r in adjusted['rows']] == ['E001'] and adjusted['rows'][0]['heads'] == {'BONUS': '5000.00'}
    assert get(hr, f'/runs/{rid}/payslips', {'view': 'arrears'}).body['rows'] == []
    # Structure: the full monthly amounts; Regular: earnings without the one-time input.
    structure = get(hr, f'/runs/{rid}/payslips', {'view': 'structure'}).body
    assert {r['empCode']: r['heads']['BASIC'] for r in structure['rows']} == {'E001': '40000.00', 'E002': '40000.00'}
    regular = get(hr, f'/runs/{rid}/payslips', {'view': 'regular'}).body
    sita = next(r for r in regular['rows'] if r['empCode'] == 'E001')
    assert 'BONUS' not in sita['heads'] or D(sita['heads']['BONUS']) == 0

    # A branch filter keeps that branch only, and the totals follow it.
    branch = one('SELECT id FROM branch WHERE company_id = %s LIMIT 1', [demo['company_id']])['id']
    execute("UPDATE payslip SET inputs_snapshot = jsonb_set(inputs_snapshot, '{placement}', %s::jsonb) WHERE run_id = %s AND employee_id = %s",
            [f'{{"branchId": "{branch}"}}', rid, demo['ram']])
    execute("UPDATE payslip SET inputs_snapshot = jsonb_set(inputs_snapshot, '{placement}', '{\"branchId\": null}'::jsonb) "
            "WHERE run_id = %s AND employee_id = %s", [rid, demo['sita']])
    only = get(hr, f'/runs/{rid}/payslips', {'branchId': str(branch)}).body
    assert [r['empCode'] for r in only['rows']] == ['E002'] and only['totals']['net'] == only['rows'][0]['net']

    # A flag picked from Warnings keeps the payslips that have it.
    warnings = total['warnings']
    if warnings:
        w = warnings[0]
        picked = get(hr, f'/runs/{rid}/payslips', {'flag': w['code']}).body
        assert picked['totals']['count'] == w['count']

    # The CSV has the screen's rows and totals.
    csv = get(hr, f'/runs/{rid}/payslips', {'format': 'csv'})
    lines = csv.text.lstrip('﻿').strip().split('\r\n')
    assert len(lines) == 1 + 2 + 1 and lines[-1].startswith('Total')
    assert total['totals']['net'] in lines[-1]


def test_the_calculation_adds_up_for_every_head(run):
    hr, demo, rid = run['hr'], run['demo'], run['id']
    sita = one('SELECT id, lop_days, net FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, demo['sita']])
    c = get(hr, f"/runs/{rid}/payslips/{sita['id']}/calculation").body
    assert D(c['unpaidDays']) + D(c['penaltyDays']) == sita['lop_days'] and c['monthDays'] == 31
    basic = next(h for h in c['heads'] if h['code'] == 'BASIC')
    assert basic['full'] == '40000.00' and D(basic['unpaid']) > 0
    bonus = next(h for h in c['heads'] if h['code'] == 'BONUS')
    assert D(bonus['adjustment']) == D('5000.00')
    for h in c['heads']:
        assert D(h['full']) - D(h['unpaid']) - D(h['penalty']) + D(h['adjustment']) + D(h['arrears']) == D(h['net']), h
    assert D(c['net']) == sita['net']
