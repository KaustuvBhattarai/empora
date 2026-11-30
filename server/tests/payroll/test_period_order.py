"""Pay periods in order and "Start next month" (docs/rigo-parity/07-payroll-processing.md PP-2; empora/payroll/period_order.py)."""
from __future__ import annotations

import pytest

from .helpers import attendance_for, execute, get, master_data, post


@pytest.fixture
def hr(demo, login_as):
    return login_as(['hr']).token


def _period(tok, y, m) -> str:
    r = post(tok, '/periods', {'bsYear': y, 'bsMonth': m})
    assert r.status == 201, r
    return r.body['period']['id']


def _close(run_id):
    execute("UPDATE payroll_run SET status = 'locked', locked_at = now() WHERE id = %s", [run_id])


def test_regular_runs_open_one_month_at_a_time(hr):
    # The company's first regular run may be for any month.
    first = get(hr, '/periods/next')
    assert first.status == 200 and first.body['ready'] is True and first.body['first'] is True
    kartik = post(hr, '/runs', {'periodId': _period(hr, 2083, 7)})
    assert kartik.status == 201, kartik

    # While Kartik is open, Mangsir's regular run is refused and the answer names Kartik.
    mangsir_period = _period(hr, 2083, 8)
    refused = post(hr, '/runs', {'periodId': mangsir_period})
    assert refused.status == 409
    assert 'Kartik' in refused.body['error']
    assert refused.body['details']['code'] == 'earlier_period_open'
    assert (refused.body['details']['bsYear'], refused.body['details']['bsMonth']) == (2083, 7)
    waiting = get(hr, '/periods/next').body
    assert waiting['ready'] is False and (waiting['bsYear'], waiting['bsMonth']) == (2083, 7) and waiting['runId'] == kartik.body['id']
    assert 'Kartik' in waiting['reason']

    # Other run types are never blocked by the order.
    assert post(hr, '/runs', {'periodId': mangsir_period, 'runType': 'off_cycle'}).status == 201

    # Once Kartik is closed, the next month is Mangsir and its regular run starts in one call.
    _close(kartik.body['id'])
    nxt = get(hr, '/periods/next').body
    assert nxt['ready'] is True and (nxt['bsYear'], nxt['bsMonth']) == (2083, 8) and nxt['label'] == 'Mangsir 2083'
    assert post(hr, '/runs', {'periodId': mangsir_period}).status == 201

    # A month before a closed one gets no regular run: corrections go in a supplementary or arrears run.
    late = post(hr, '/runs', {'periodId': _period(hr, 2083, 6)})
    assert late.status == 409 and late.body['details']['code'] == 'later_period_locked'


def test_a_cancelled_run_does_not_hold_the_next_month(hr):
    shrawan = post(hr, '/runs', {'periodId': _period(hr, 2083, 4)}).body['id']
    assert post(hr, f'/runs/{shrawan}/cancel', {'reason': 'opened by mistake'}).status == 200
    assert post(hr, '/runs', {'periodId': _period(hr, 2083, 5)}).status == 201


def test_runs_listed_in_rigo_states(hr):
    run = post(hr, '/runs', {'periodId': _period(hr, 2083, 7)}).body['id']
    listed = next(r for r in get(hr, '/runs').body['runs'] if r['id'] == run)
    assert listed['state']['state'] == 'open' and listed['state']['label'] == 'Open' and listed['state']['saved'] == 0
    execute("UPDATE payroll_run SET status = 'reviewed' WHERE id = %s", [run])
    assert get(hr, f'/runs/{run}').body['run']['state']['label'] == 'Submitted'
    _close(run)
    closed = get(hr, f'/runs/{run}').body['run']['state']
    assert closed['state'] == 'closed' and closed['label'] == 'Closed'


def _calculate_and_lock(tok, run_id, *, expect=200):
    assert post(tok, f'/runs/{run_id}/compute').status == 200
    assert post(tok, f'/runs/{run_id}/review').status == 200
    assert post(tok, f'/runs/{run_id}/approve').status == 200
    return post(tok, f'/runs/{run_id}/lock')


def test_two_runs_of_one_month_never_miss_each_others_tax(demo, hr):
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
        attendance_for(emp, '2026-08-17', '2026-09-16')
    period = _period(hr, 2083, 5)
    regular = post(hr, '/runs', {'periodId': period}).body['id']
    extra = post(hr, '/runs', {'periodId': period, 'runType': 'off_cycle'}).body['id']
    assert post(hr, f'/runs/{extra}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'BONUS',
                                                          'amount': '5000.00'}]}).status == 201
    assert post(hr, f'/runs/{extra}/compute').status == 200

    # The off-cycle run is calculated but not locked: the regular run's pre-flight says so.
    pf = post(hr, f'/runs/{regular}/preflight').body
    assert 'other_run_open' in [w['code'] for w in pf['warnings']]

    # The regular run locks first; the off-cycle run, calculated before that, must be calculated again.
    assert _calculate_and_lock(hr, regular).status == 200
    assert post(hr, f'/runs/{extra}/review').status == 200
    assert post(hr, f'/runs/{extra}/approve').status == 200
    refused = post(hr, f'/runs/{extra}/lock')
    assert refused.status == 409 and refused.body['details']['code'] == 'recalculate_after_other_lock'
    assert post(hr, f'/runs/{extra}/reopen', {'reason': 'recalculate after the regular run'}).status == 200
    assert _calculate_and_lock(hr, extra).status == 200


def test_a_month_closes_only_after_the_months_before_it(demo, hr):
    from empora.core.errors import ConflictError
    from empora.payroll import period_order
    from empora.payroll.runs import get_run
    cid = demo['company_id']
    # Kartik's run was started first (any month may be the first); Ashwin's, earlier, is allowed while Kartik is open.
    kartik = post(hr, '/runs', {'periodId': _period(hr, 2083, 7)}).body['id']
    ashwin = post(hr, '/runs', {'periodId': _period(hr, 2083, 6)})
    assert ashwin.status == 201, ashwin
    # Closing Kartik while Ashwin is open is refused, naming Ashwin, as Rigo closes months in order.
    with pytest.raises(ConflictError) as refused:
        period_order.assert_earlier_closed(cid, get_run(cid, kartik))
    assert refused.value.details['code'] == 'earlier_period_open' and 'Ashwin' in str(refused.value)
    # Other run types are not held by the order.
    off = post(hr, '/runs', {'periodId': _period(hr, 2083, 8), 'runType': 'off_cycle'}).body['id']
    period_order.assert_earlier_closed(cid, get_run(cid, off))
    # Once Ashwin is closed, Kartik may close.
    _close(ashwin.body['id'])
    period_order.assert_earlier_closed(cid, get_run(cid, kartik))
