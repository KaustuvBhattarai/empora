"""
Defaults for companies that existed before loans, advances and pay changes (PS-8, PS-10, PS-19): the migrations write
no company's data, so a company with none gets Rigo's heads and reasons on first use, once, audited; and SST on its own
payslip line is an explicit opt-in that changes no amount (PR-2).
"""
from __future__ import annotations

import json

from django.test import Client

from engines.payroll.numeric import D

from .helpers import attendance_for, execute, get, one, post, rows
from .test_payroll_exceptions import P5, P6, computed, period, regular, w  # noqa: F401 (w is the fixture)

ME = '/api/v1/me/advance-requests'


def _as_before_the_migrations(cid):
    """The company as one created before loans and pay changes: no heads, schemes or reasons."""
    execute('DELETE FROM loan_scheme WHERE company_id = %s', [cid])
    execute("DELETE FROM salary_component WHERE company_id = %s AND code IN ('SALA', 'OYVS', 'ADVAN')", [cid])
    execute('DELETE FROM pay_change_reason WHERE company_id = %s', [cid])


def _audits(table, cid) -> int:
    return one("SELECT count(*) AS n FROM audit_log WHERE action = 'seed_defaults' AND table_name = %s AND row_id = %s",
               [table, cid])['n']


def test_loan_heads_come_on_the_first_get_once(w):
    cid = w['demo']['company_id']
    _as_before_the_migrations(cid)
    first = get(w['hr'], '/loan-schemes')
    assert first.status == 200, first
    assert [s['code'] for s in first.body['schemes']] == ['SALA', 'OYVS', 'ADVAN']
    assert _audits('loan_scheme', cid) == 1
    second = get(w['hr'], '/loan-schemes')
    assert [s['id'] for s in second.body['schemes']] == [s['id'] for s in first.body['schemes']]
    assert get(w['hr'], '/advance-rule').status == 200 and get(w['hr'], '/loans').status == 200
    assert _audits('loan_scheme', cid) == 1
    assert one("SELECT count(*) AS n FROM salary_component WHERE company_id = %s AND code IN ('SALA', 'OYVS', 'ADVAN')",
               [cid])['n'] == 3


def test_a_company_with_its_own_heads_keeps_them(w):
    cid = w['demo']['company_id']
    _as_before_the_migrations(cid)
    assert post(w['hr'], '/loan-schemes', {'code': 'CAR', 'name': 'Car loan', 'kind': 'loan'}).status in (200, 201)
    assert [s['code'] for s in get(w['hr'], '/loan-schemes').body['schemes']] == ['CAR']
    assert _audits('loan_scheme', cid) == 0


def test_pay_change_reasons_come_on_the_first_get_once(w):
    cid, sita = w['demo']['company_id'], w['demo']['sita']
    _as_before_the_migrations(cid)
    first = get(w['hr'], f'/employees/{sita}/pay')
    assert first.status == 200, first
    assert len(first.body['reasons']) == 15 and first.body['reasons'][0] == {'code': 'CONFIRMATION', 'name': 'Confirmation'}
    assert len(get(w['hr'], f'/employees/{sita}/pay').body['reasons']) == 15
    assert get(w['hr'], '/pay-change-batches').status == 200
    assert one('SELECT count(*) AS n FROM pay_change_reason WHERE company_id = %s', [cid])['n'] == 15
    assert _audits('pay_change_reason', cid) == 1


def test_without_the_advance_head_an_advance_is_refused_with_409(w, login_as):
    cid, sita = w['demo']['company_id'], w['demo']['sita']
    get(w['hr'], '/loan-schemes')
    # HR removed the advance heads and kept the vehicle scheme: nothing puts them back.
    execute("DELETE FROM loan_scheme WHERE company_id = %s AND code IN ('SALA', 'ADVAN')", [cid])
    me = login_as(['employee'], employee_id=sita).token
    r = Client().get(ME, HTTP_AUTHORIZATION=f'Bearer {me}')
    assert r.status_code == 200 and r.json()['eligibility']['reason'] == 'Set up the advance head first'
    r = Client().post(ME, json.dumps({'amount': '1000.00', 'installments': 2, 'startBsYear': 2083, 'startBsMonth': 8,
                                      'reason': 'school fees'}), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {me}')
    assert r.status_code == 409 and 'Set up the advance head first' in r.content.decode()
    r = Client().put('/api/v1/payroll/advance-rule', json.dumps({
        'schemeId': None, 'maxInstallments': 6, 'maxStartDeferral': 2, 'baseCodes': ['BASIC'], 'serviceFrom': 'join',
        'requestsEnabled': True, 'categories': []}), content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert r.status_code == 409 and 'Set up the advance head first' in r.content.decode()


def _tax_lines(run_id) -> dict[str, dict[str, D]]:
    out: dict[str, dict[str, D]] = {}
    for r in rows("""SELECT p.employee_id::text AS e, l.component_code AS c, l.amount::text AS a
                       FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                      WHERE p.run_id = %s AND l.component_code IN ('TDS', 'SST')""", [run_id]):
        out.setdefault(r['e'], {})[r['c']] = D(r['a'])
    return out


def _snapshot(run_id):
    return rows("""SELECT p.id::text, p.tds::text, p.net::text, p.inputs_snapshot::text AS snap,
                          (SELECT json_agg(json_build_object('c', l.component_code, 'a', l.amount::text) ORDER BY l.component_code)
                             FROM payslip_line l WHERE l.payslip_id = p.id)::text AS lines
                     FROM payslip p WHERE p.run_id = %s ORDER BY p.id""", [run_id])


def test_sst_on_its_own_line_is_an_opt_in_that_keeps_the_tax(w):
    demo, cid = w['demo'], w['demo']['company_id']
    # A company from before the SST split, its people outside SSF (so the 1% band is SST): one TDS line.
    execute("DELETE FROM salary_component WHERE company_id = %s AND code = 'SST'", [cid])
    execute("UPDATE employee SET regime = 'none' WHERE company_id = %s", [cid])
    assert get(w['hr'], '/sst-split').body == {'separate': False}
    done = regular(w, P5)
    kept = _snapshot(done)
    assert all(set(v) == {'TDS'} for v in _tax_lines(done).values())
    # Sita's raise from Ashwin takes her into the 10% band, so her income tax and SST are both above 0.
    r = post(w['hr'], '/assignments', {'employeeId': demo['sita'], 'structureVersionId': w['std'], 'from': P6[2],
                                       'baseAmounts': {'BASIC': '150000.00', 'ALLOWANCE': '20000.00'}})
    assert r.status == 201, r
    attendance_for(demo['sita'], P6[2], P6[3])
    attendance_for(demo['ram'], P6[2], P6[3])
    nxt = computed(w, {'periodId': period(w, P6)})
    before = _tax_lines(nxt)
    assert before and all(set(v) == {'TDS'} for v in before.values())

    r = post(w['hr'], '/sst-split')
    assert r.status == 200 and r.body == {'separate': True, 'changed': True}
    assert post(w['hr'], '/sst-split').body == {'separate': True, 'changed': False}
    assert one("""SELECT count(*) AS n FROM audit_log WHERE table_name = 'salary_component' AND row_id = 'SST'
                   AND action = 'create'""")['n'] == 1
    # The locked month keeps what payroll recorded.
    assert _snapshot(done) == kept

    # The next run splits SST from income tax, with the same total tax for each person.
    assert post(w['hr'], f'/runs/{nxt}/compute').status == 200
    after = _tax_lines(nxt)
    assert set(after) == set(before)
    zero = D(0)
    for emp, lines in after.items():
        assert lines.get('SST', zero) > 0
        assert lines.get('SST', zero) + lines.get('TDS', zero) == before[emp]['TDS']
    assert after[demo['sita']]['TDS'] > 0
