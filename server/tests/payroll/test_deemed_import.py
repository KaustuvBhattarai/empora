"""PS-20: Rigo's Deemed Income Import. A month's non-cash income for many employees from one CSV into a pay run, as
Rigo's grid (a column per deemed head, by code or name) or one row per amount. All rows or none, with each wrong row
listed; an amount replaces the run's value, 0 clears it, a blank cell leaves it."""
from __future__ import annotations

from decimal import Decimal

from .helpers import Res, attendance_for, execute, get, one, post, post_text, rows
from .test_payroll_exceptions import P5, period, slip, w  # noqa: F401  (w is the fixture)


def _setup(w):
    demo = w['demo']
    for code, name in (('LOANB', 'Loan'), ('FLAT', 'Accommodation Facility')):
        r = post(w['hr'], '/components', {'code': code, 'nameEn': name, 'type': 'deemed'})
        assert r.status == 201, r
    execute("""UPDATE salary_structure_version SET components = components || '[{"code": "LOANB"}, {"code": "FLAT"}]'::jsonb
               WHERE id = %s""", [w['std']])
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    run = post(w['hr'], '/runs', {'periodId': period(w, P5)})
    assert run.status == 201, run
    codes = {r['id']: r['emp_code'] for r in rows('SELECT id::text, emp_code FROM employee WHERE id IN (%s, %s)',
                                                  [demo['sita'], demo['ram']])}
    return run.body['id'], codes[demo['sita']], codes[demo['ram']]


def _imp(w, run_id, text) -> Res:
    return post_text(w['hr'], f'/runs/{run_id}/deemed-import', text)


def test_rigo_grid_imports_all_rows_or_none(w):
    demo = w['demo']
    run_id, sita, ram = _setup(w)
    # A wrong row stops the whole file, and every wrong row is listed.
    bad = _imp(w, run_id, f'EIN,Name,Loan,Accommodation Facility\n{sita},Sita,1500,\nNOPE,X,10,\n{ram},Ram,abc,-5\n')
    assert bad.status == 400, bad
    errs = bad.body['details']['errors']
    assert {e['row'] for e in errs} == {3, 4}
    assert any('no employee with code NOPE' in e['message'] for e in errs)
    assert any('LOANB' in e['message'] and 'not a number' in e['message'] for e in errs)
    assert any('cannot be negative' in e['message'] for e in errs)
    assert not rows('SELECT 1 FROM payroll_input WHERE run_id = %s', [run_id])

    ok = _imp(w, run_id, f'﻿EIN,Name,Loan,Accommodation Facility\n{sita},Sita,"1,500",\n{ram},Ram,800,4000\n')
    assert ok.status == 200, ok
    assert ok.body == {'imported': 3, 'cleared': 0}
    got = {(r['emp_code'], r['component_code']): r['amount'] for r in rows(
        """SELECT e.emp_code, i.component_code, i.amount::text FROM payroll_input i JOIN employee e ON e.id = i.employee_id
           WHERE i.run_id = %s""", [run_id])}
    assert got == {(sita, 'LOANB'): '1500.00', (ram, 'LOANB'): '800.00', (ram, 'FLAT'): '4000.00'}

    # One row per amount: replaces the value; 0 clears it; the note is kept.
    again = _imp(w, run_id, f'emp_code,head,amount,note\n{ram},FLAT,4500,Flat in Lalitpur\n{sita},loan,0,\n')
    assert again.status == 200, again
    assert again.body == {'imported': 1, 'cleared': 1}
    got = {(r['emp_code'], r['component_code']): (r['amount'], r['note']) for r in rows(
        """SELECT e.emp_code, i.component_code, i.amount::text, i.note FROM payroll_input i JOIN employee e ON e.id = i.employee_id
           WHERE i.run_id = %s""", [run_id])}
    assert got == {(ram, 'LOANB'): ('800.00', 'Deemed income import'), (ram, 'FLAT'): ('4500.00', 'Flat in Lalitpur')}

    # Taxed, never paid.
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    s = slip(w, run_id, demo['ram'])
    deemed = {ln['code']: ln['amount'] for ln in s['lines'] if ln['type'] == 'deemed'}
    assert deemed == {'LOANB': '800.00', 'FLAT': '4500.00'}
    assert Decimal(s['payslip']['gross']) == sum(Decimal(ln['amount']) for ln in s['lines'] if ln['type'] == 'earning')


def test_the_import_refuses_what_the_run_would_ignore(w):
    run_id, sita, ram = _setup(w)
    assert _imp(w, run_id, 'Name,Loan\nSita,10\n').status == 400                       # no employee code column
    assert _imp(w, run_id, f'EIN,Basic\n{sita},10\n').status == 400                    # no deemed head in the header
    r = _imp(w, run_id, f'emp_code,head,amount\n{sita},BASIC,10\n{sita},LOANB,5\n{sita},LOANB,6\n')
    assert r.status == 400
    msgs = {e['row']: e['message'] for e in r.body['details']['errors']}
    assert 'not a deemed income head' in msgs[2] and 'twice' in msgs[4]
    # A head outside the employee's structure.
    other = post(w['hr'], '/components', {'code': 'GUEST', 'nameEn': 'Guest house', 'type': 'deemed'})
    assert other.status == 201
    r = _imp(w, run_id, f'EIN,Guest house\n{ram},100\n')
    assert r.status == 400 and "not in this employee's salary structure" in r.body['details']['errors'][0]['message']
    # A locked or approved run takes no inputs.
    execute("UPDATE payroll_run SET status = 'locked' WHERE id = %s", [run_id])
    assert _imp(w, run_id, f'EIN,Loan\n{sita},10\n').status == 409
    assert one('SELECT count(*) AS n FROM payroll_input WHERE run_id = %s', [run_id])['n'] == 0


def test_a_deemed_head_takes_a_one_time_input(w):
    run_id, _, _ = _setup(w)
    demo = w['demo']
    r = post(w['hr'], f'/runs/{run_id}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'FLAT', 'amount': '3000'}]})
    assert r.status == 201, r
    heads = get(w['hr'], f'/runs/{run_id}/input-heads', {'employeeId': demo['sita']})
    assert heads.status == 200 and 'FLAT' in heads.body['codes']
