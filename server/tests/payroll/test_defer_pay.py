"""
Defer pay (docs/rigo-parity/07-payroll-processing.md PP-23), as Rigo's Defer Payment: a month's pay deferred before its
run exists is held when the run is calculated, released after lock and paid by the next run as released pay (not taxed
again); a deferral cancelled before the month locks pays the month normally.
"""
from __future__ import annotations

from .helpers import attendance_for, get, line, one, post
from .test_arrears_review import P8
from .test_payroll_exceptions import P7, computed, locked, period, slip, w  # noqa: F401 (fixture)


def defer(w, emp, p, note='pending clearance'):
    return post(w['hr'], '/holds', {'employeeId': emp, 'bsYear': p[0], 'bsMonth': p[1], 'note': note})


def test_a_deferred_month_is_held_when_calculated_and_paid_later_untaxed(w):
    demo = w['demo']
    sita, ram = demo['sita'], demo['ram']
    r = defer(w, sita, P7)
    assert r.status == 201 and r.body['deferred'] is True, r
    assert defer(w, sita, P7).status == 409
    held = get(w['hr'], '/holds', {'status': 'open'}).body['holds']
    assert [(h['emp_code'], h['run_id'], h['bs_year'], h['bs_month']) for h in held] == [('E001', None, 2083, 7)]
    # A deferral waiting for its run cannot be released yet.
    assert post(w['hr'], f"/holds/{r.body['id']}/release", {'mode': 'payroll'}).status == 409
    for emp in (sita, ram):
        attendance_for(emp, P7[2], P7[3])
    rid = computed(w, {'periodId': period(w, P7)})
    net = slip(w, rid, sita)['payslip']['net']
    h = one('SELECT run_id::text, amount::text, status FROM payroll_hold WHERE id = %s', [r.body['id']])
    assert (h['run_id'], h['amount'], h['status']) == (rid, net, 'held')
    locked(w, rid)
    assert defer(w, ram, P7).status == 409            # Kartik is locked
    assert post(w['hr'], f"/holds/{r.body['id']}/release", {'mode': 'payroll'}).status == 200
    # Ram's Mangsir deferral is cancelled before Mangsir locks: Mangsir pays him normally.
    d = defer(w, ram, P8)
    assert post(w['hr'], f"/holds/{d.body['id']}/cancel", {'reason': 'documents arrived'}).status == 200
    assert one('SELECT status, release_note FROM payroll_hold WHERE id = %s', [d.body['id']]) == {
        'status': 'cancelled', 'release_note': 'documents arrived'}
    for emp in (sita, ram):
        attendance_for(emp, P8[2], P8[3])
    r8 = computed(w, {'periodId': period(w, P8)})
    s8 = slip(w, r8, sita)
    assert line(s8['lines'], 'HELD_RELEASE') == net
    plain = slip(w, rid, sita)['payslip']['taxable']
    assert s8['payslip']['taxable'] == plain          # released pay is not taxed again
    assert one('SELECT count(*)::int AS n FROM payroll_hold WHERE run_id = %s', [r8])['n'] == 0
