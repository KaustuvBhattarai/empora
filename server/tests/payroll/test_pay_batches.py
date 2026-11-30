"""
Pay changes for many employees under one approval: PS-9 (docs/rigo-parity/08-payroll-setup.md), Rigo's "Assign this
income to similar other employees, too" with Status (worker category), Level and Check; PP-14
(07-payroll-processing.md), Rigo's Mass Increment with drafts, resume, Download and Upload, linked heads and one approval.
"""
from __future__ import annotations

import pytest
from django.test import Client

from tests.support.sql import rows
from tests.web.factories import set_safeguards

from .helpers import attendance_for, execute, get, line, master_data, one, patch, post, post_text


@pytest.fixture
def w(demo, login_as):
    hr, hr2 = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    cid = demo['company_id']
    assert post(hr.token, '/components', {'code': 'MOBILE', 'nameEn': 'Mobile', 'type': 'earning'}).status == 201
    assert post(hr.token, '/components', {'code': 'CANTEEN', 'nameEn': 'Canteen', 'type': 'deduction'}).status == 201
    assert post(hr.token, '/components', {'code': 'TRANSPORT', 'nameEn': 'Transport', 'type': 'earning', 'formula': 'BASIC * 0.1'}).status == 201
    made = post(hr.token, '/structures', {'code': 'MI', 'nameEn': 'Staff', 'components': [
        {'code': 'BASIC'}, {'code': 'ALLOWANCE'}, {'code': 'DA'}, {'code': 'ARREARS'}, {'code': 'TRANSPORT'}]})
    assert made.status == 201, made
    std = made.body['versionId']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    perm = one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'PERM', 'Permanent') RETURNING id::text", [cid])['id']
    temp = one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'TEMP', 'Temporary') RETURNING id::text", [cid])['id']
    for emp, cat, level in ((demo['sita'], perm, 'Officer'), (demo['ram'], perm, 'Assistant')):
        execute('UPDATE employee_assignment SET worker_category_id = %s WHERE employee_id = %s', [cat, emp])
        execute('UPDATE employee SET job_level = %s WHERE id = %s', [level, emp])
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'sita': demo['sita'], 'ram': demo['ram'], 'perm': perm, 'temp': temp}


def bulk(w, tok=None, **body):
    return post(tok or w['hr'], '/pay/assign-bulk', {'fromBsYear': 2083, 'fromBsMonth': 7, **body})


def own_lines(emp):
    return sorted((r['code'], r['amount'] and str(r['amount']))
                  for r in rows('SELECT code, amount FROM salary_assignment_line WHERE employee_id = %s', [emp]))


def test_check_lists_only_the_group_without_the_head_and_saving_assigns_it(w):
    opts = get(w['hr'], '/pay/assign-bulk').body
    assert {c['name'] for c in opts['categories']} == {'Permanent', 'Temporary'} and opts['levels'] == ['Assistant', 'Officer']
    # Sita already has Mobile (PS-8 Assign): she is skipped for it.
    assert post(w['hr'], f"/employees/{w['sita']}/pay/assign", {'codes': ['MOBILE'], 'fromBsYear': 2083, 'fromBsMonth': 6}).status == 201
    check = bulk(w, codes=['MOBILE'], categoryIds=[w['perm']], dryRun=True).body
    assert [p['empCode'] for p in check['people']] == ['E002'] and (check['count'], check['skipped']) == (1, 1)
    assert check['people'][0]['category'] == 'Permanent' and check['people'][0]['level'] == 'Assistant'
    # Level narrows; a category nobody is in finds nobody.
    assert bulk(w, codes=['CANTEEN'], levels=['Officer'], dryRun=True).body['count'] == 1
    assert bulk(w, codes=['CANTEEN'], categoryIds=[w['temp']], dryRun=True).body['count'] == 0
    # Everyone has Basic in their structure; tax is worked out by payroll, so it cannot be assigned.
    assert bulk(w, codes=['BASIC'], dryRun=True).body['skipped'] == 2
    assert bulk(w, codes=['TDS'], dryRun=True).status == 400
    # Saving without an amount gives the heads at once (nothing is paid until an amount is set).
    r = bulk(w, codes=['MOBILE', 'CANTEEN'], categoryIds=[w['perm']])
    assert r.status == 200 and (r.body['assigned'], r.body['pending']) == (2, False), r
    assert own_lines(w['ram']) == [('CANTEEN', None), ('MOBILE', None)]
    assert own_lines(w['sita']) == [('CANTEEN', None), ('MOBILE', None)]
    assert bulk(w, codes=['MOBILE']).status == 409


def test_with_an_amount_and_four_eyes_the_whole_group_waits_for_one_approval(w):
    set_safeguards(w['demo']['company_id'], maker_checker=True)
    r = bulk(w, codes=['MOBILE'], amount='1500.00', reasonCode='OTHER', note='phone allowance')
    assert r.status == 202 and r.body['pending'], r
    assert own_lines(w['sita']) == [] and own_lines(w['ram']) == []
    inst = one("SELECT id, steps FROM workflow_instance WHERE object_type = 'pay_change_batch' AND object_id = %s", [r.body['batchId']])
    assert one('SELECT count(*) AS n FROM workflow_instance WHERE object_type = %s', ['pay_change_batch'])['n'] == 1

    def decide(tok):
        return Client().post(f"/api/v1/workflow/{inst['id']}/approve", '{}', content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}').status_code
    assert decide(w['hr']) == 403
    assert decide(w['hr2']) == 200
    assert own_lines(w['sita']) == [('MOBILE', '1500.00')] and own_lines(w['ram']) == [('MOBILE', '1500.00')]
    assert one('SELECT status FROM pay_change_batch WHERE id = %s', [r.body['batchId']])['status'] == 'approved'
    # The register shows them as approved changes from Kartik.
    reg = get(w['hr'], '/pay-changes', {'period': '2083-07', 'code': 'MOBILE'}).body['rows']
    assert sorted((x['empCode'], x['before'], x['after']) for x in reg) == [('E001', None, '1500.00'), ('E002', None, '1500.00')]


def batch(w, path='', body=None, method='get'):
    url = f'/pay-change-batches{path}'
    if method == 'patch':
        return patch(w['hr'], url, body)
    if method == 'post' or body is not None:
        return post(w['hr'], url, body or {})
    return get(w['hr'], url)


def test_a_mass_increment_is_drafted_resumed_filled_from_a_file_and_approved_once(w):
    r = batch(w, '', {'code': 'BASIC'})
    assert r.status == 201 and r.body['status'] == 'draft', r
    bid = r.body['id']
    assert [x['code'] for x in r.body['linked']] == ['TRANSPORT']
    # A head worked out by formula is changed through the head it comes from.
    assert batch(w, '', {'code': 'TRANSPORT'}).status == 400
    found = batch(w, f'/{bid}/find', {'filters': {'categoryIds': [w['perm']]}}).body
    assert [(x['empCode'], x['before'], x['after']) for x in found['rows']] == [('E001', '40000.00', '40000.00'),
                                                                               ('E002', '30000.00', '30000.00')]
    # Download, fill After, upload; an unknown code refuses the whole file.
    csv = get(w['hr'], f'/pay-change-batches/{bid}', {'format': 'csv'})
    assert csv.text.lstrip('\ufeff').splitlines()[0] == 'Employee code,Employee,Before,After'
    assert post_text(w['hr'], f'/pay-change-batches/{bid}/rows/import', 'Employee code,After\nE001,44000\nE009,1\n').status == 422
    up = post_text(w['hr'], f'/pay-change-batches/{bid}/rows/import', 'Employee code,After\nE001,44000\nE002,33000\n')
    assert up.status == 200 and up.body['filled'] == 2, up
    # Save draft on step 3, leave and resume with every row.
    assert batch(w, f'/{bid}', {'effective': '2026-10-18', 'linkedMode': 'keep', 'reasonCode': 'SALARY_REVISED',
                                'note': 'annual review', 'step': 3}, method='patch').status == 200
    drafts = batch(w).body['batches']
    assert [(d['id'], d['rows'], d['step'], d['status']) for d in drafts] == [(bid, 2, 3, 'draft')]
    v = batch(w, f'/{bid}').body
    assert [(x['empCode'], x['after'], x['difference'], x['percent']) for x in v['rows']] == [
        ('E001', '44000.00', '4000.00', '10.00'), ('E002', '33000.00', '3000.00', '10.00')]
    edited = batch(w, f'/{bid}', {'rows': [{'employeeId': w['ram'], 'after': '33300.00'}]}, method='patch').body
    assert edited['totals']['after'] == '77300.00'
    # Four-eyes: one approval for the whole batch, listed under Mass increments while it waits.
    set_safeguards(w['demo']['company_id'], maker_checker=True)
    sub = batch(w, f'/{bid}/submit', method='post')
    assert sub.status == 202 and sub.body['pending'], sub
    assert [b['status'] for b in get(w['hr'], '/pay-changes', {'state': 'mass'}).body['batches']] == ['pending']
    assert batch(w, f'/{bid}', {'note': 'late'}, method='patch').status == 409
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'pay_change_batch' AND object_id = %s", [bid])['id']

    def decide(tok):
        return Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}').status_code
    assert decide(w['hr']) == 403
    assert decide(w['hr2']) == 200
    # Only Basic changed; Transport is held at its old amount (Keep).
    reg = get(w['hr'], '/pay-changes', {'period': '2083-07'}).body['rows']
    assert sorted((x['empCode'], x['code'], x['before'], x['after']) for x in reg) == [
        ('E001', 'BASIC', '40000.00', '44000.00'), ('E001', 'TRANSPORT', None, '4000.00'),
        ('E002', 'BASIC', '30000.00', '33300.00'), ('E002', 'TRANSPORT', None, '3000.00')]
    for emp in (w['sita'], w['ram']):
        attendance_for(emp, '2026-10-18', '2026-11-16')
    pid = post(w['hr'], '/periods', {'bsYear': 2083, 'bsMonth': 7}).body['period']['id']
    rid = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    assert post(w['hr'], f'/runs/{rid}/compute').status == 200
    slip = next(x for x in get(w['hr'], f'/runs/{rid}').body['payslips'] if x['employee_id'] == w['sita'])
    lines = get(w['hr'], f"/payslips/{slip['id']}").body['lines']
    assert (line(lines, 'BASIC'), line(lines, 'TRANSPORT'), line(lines, 'ALLOWANCE')) == ('44000.00', '4000.00', '20000.00')


def test_recalculate_lets_linked_heads_follow_and_a_draft_can_be_dropped(w):
    bid = batch(w, '', {'code': 'BASIC', 'linkedMode': 'recalculate', 'effective': '2026-10-18', 'reasonCode': 'SALARY_REVISED',
                        'note': 'review'}).body['id']
    batch(w, f'/{bid}/find', {'filters': {'levels': ['Officer']}})
    assert batch(w, f'/{bid}/submit', method='post').status == 400        # no amount changes yet
    batch(w, f'/{bid}', {'rows': [{'employeeId': w['sita'], 'after': '50000.00'}]}, method='patch')
    r = batch(w, f'/{bid}/submit', method='post')
    assert r.status == 200 and not r.body['pending'] and r.body['written'] == 1, r
    assert rows('SELECT code FROM salary_assignment_line WHERE employee_id = %s', [w['sita']]) == []
    other = batch(w, '', {'code': 'ALLOWANCE'}).body['id']
    assert batch(w, f'/{other}/cancel', method='post').status == 200
    assert batch(w).body['batches'] == []
