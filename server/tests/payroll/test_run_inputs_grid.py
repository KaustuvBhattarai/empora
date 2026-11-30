"""The pay run's inputs grid, upload and template (docs/rigo-parity/07-payroll-processing.md PP-8; empora/payroll/input_grid.py)."""
from __future__ import annotations

import io
import json
import zipfile

import pytest
from django.test import Client

from .helpers import attendance_for, get, master_data, one, post

BHADRA = ('2026-08-17', '2026-09-16')


@pytest.fixture
def run(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
        attendance_for(emp, *BHADRA)
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    return {'hr': hr, 'demo': demo, 'id': post(hr, '/runs', {'periodId': period}).body['id']}


def _put(tok, path, body):
    return Client().put(f'/api/v1/payroll{path}', json.dumps(body), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')


def _upload(tok, rid, name, data, dry=False):
    f = io.BytesIO(data)
    f.name = name
    return Client().post(f'/api/v1/payroll/runs/{rid}/inputs/import', {'file': f, 'dryRun': 'true' if dry else 'false'},
                         HTTP_AUTHORIZATION=f'Bearer {tok}')


def _xlsx(rows: list[list]) -> bytes:
    """A minimal workbook: one sheet, text as inline strings, numbers as numbers."""
    def cell(r, c, v):
        ref = f'{chr(65 + c)}{r}'
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>' + ''.join(f'<row r="{i}">' + ''.join(cell(i, j, v) for j, v in enumerate(r)) + '</row>'
                                     for i, r in enumerate(rows, start=1)) + '</sheetData></worksheet>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>')
        z.writestr('xl/worksheets/sheet1.xml', sheet)
    return buf.getvalue()


def test_grid_cells_template_and_upload(run):
    hr, demo, rid = run['hr'], run['demo'], run['id']
    g = get(hr, f'/runs/{rid}/inputs/grid', {'codes': 'BONUS'}).body
    assert [h['code'] for h in g['heads']] == ['BONUS'] and 'BONUS' in [h['code'] for h in g['available']]
    assert [r['empCode'] for r in g['rows']] == ['E001', 'E002'] and all(r['heads'] == ['BONUS'] for r in g['rows'])

    # Editing a cell sets its line; a second edit replaces it rather than adding another.
    assert _put(hr, f'/runs/{rid}/inputs/cells', {'cells': [{'employeeId': demo['sita'], 'code': 'BONUS', 'amount': '5000'}]}).json()['set'] == 1
    assert _put(hr, f'/runs/{rid}/inputs/cells', {'cells': [{'employeeId': demo['sita'], 'code': 'BONUS', 'amount': '5,500'}]}).status_code == 200
    assert one('SELECT count(*) AS n, sum(amount) AS s FROM payroll_input WHERE run_id = %s', [rid]) == {'n': 1, 's': 5500}
    # PS-3's checks still apply: a formula head is refused.
    bad = _put(hr, f'/runs/{rid}/inputs/cells', {'cells': [{'employeeId': demo['sita'], 'code': 'SSF_EE', 'amount': '10'}]})
    assert bad.status_code == 400

    # The template lists the employees the run pays with the chosen heads and what is entered.
    t = get(hr, f'/runs/{rid}/inputs/template', {'codes': 'BONUS'})
    lines = t.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0] == 'emp_code,name,branch,level,BONUS' and lines[1].startswith('E001') and lines[1].endswith('5500.00')
    assert len(lines) == 3

    # Upload: all rows or none, with row numbers; a dry run saves nothing.
    wrong = _upload(hr, rid, 'inputs.csv', b'emp_code,BONUS\nNOPE,1\nE001,abc\n')
    assert wrong.status_code == 400 and [e['row'] for e in wrong.json()['details']['errors']] == [2, 3]
    dry = _upload(hr, rid, 'inputs.csv', b'emp_code,name,BONUS\nE001,Sita,6000\nE002,Ram,1500\n', dry=True).json()
    assert dry['saved'] is False and dry['cells'] == 2 and dry['errors'] == []
    assert one('SELECT sum(amount) AS s FROM payroll_input WHERE run_id = %s', [rid])['s'] == 5500
    done = _upload(hr, rid, 'inputs.csv', b'emp_code,name,BONUS\nE001,Sita,6000\nE002,Ram,1500\n').json()
    assert done['saved'] is True and done['set'] == 2
    cells = {r['empCode']: r['cells'] for r in get(hr, f'/runs/{rid}/inputs/grid', {'codes': 'BONUS'}).body['rows']}
    assert cells == {'E001': {'BONUS': '6000.00'}, 'E002': {'BONUS': '1500.00'}}
    # An Excel file works the same; a blank cell leaves the head, 0 clears it.
    x = _upload(hr, rid, 'inputs.xlsx', _xlsx([['emp_code', 'BONUS'], ['E001', 7000], ['E002', 0]])).json()
    assert x['saved'] is True
    cells = {r['empCode']: r['cells'] for r in get(hr, f'/runs/{rid}/inputs/grid', {'codes': 'BONUS'}).body['rows']}
    assert cells == {'E001': {'BONUS': '7000.00'}, 'E002': {}}
    assert _upload(hr, rid, 'inputs.csv', b'emp_code,NOT_A_HEAD\nE001,1\n').status_code == 400

    # After calculating, Before is the head's amount (= the input here), and a change sends a reviewed run back.
    assert post(hr, f'/runs/{rid}/compute').status == 200
    g = get(hr, f'/runs/{rid}/inputs/grid', {'codes': 'BONUS'}).body
    assert g['calculated'] is True and next(r for r in g['rows'] if r['empCode'] == 'E001')['before'] == {'BONUS': '7000.00'}
    assert post(hr, f'/runs/{rid}/review').status == 200
    cleared = Client().delete(f'/api/v1/payroll/runs/{rid}/inputs?code=BONUS', HTTP_AUTHORIZATION=f'Bearer {hr}')
    assert cleared.status_code == 200 and cleared.json()['removed'] == 1
    assert one('SELECT status FROM payroll_run WHERE id = %s', [rid])['status'] == 'computed'
