"""Per-step sign-off in the pay run (docs/rigo-parity/07-payroll-processing.md PP-22; empora/payroll/run_steps.py)."""
from __future__ import annotations

from django.test import Client

from .helpers import attendance_for, get, post, set_policy
from .test_payroll_exceptions import P5, period, w  # noqa: F401  (w is the fixture)


def _done(tok, rid, step, method='post'):
    c = Client()
    h = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    url = f'/api/v1/payroll/runs/{rid}/steps/{step}/done'
    return c.post(url, **h) if method == 'post' else c.delete(url, **h)


def test_sign_off_each_step_and_clear_later_ones(w):
    demo, hr = w['demo'], w['hr']
    for emp in (demo['sita'], demo['ram']):
        attendance_for(emp, P5[2], P5[3])
    rid = post(hr, '/runs', {'periodId': period(w, P5)}).body['id']
    assert get(hr, f'/runs/{rid}/steps').body == {'steps': {'preflight': None, 'inputs': None, 'review': None}, 'required': False}
    # The review cannot be signed off before calculating; an unknown step is refused.
    assert _done(hr, rid, 'review').status_code == 409
    assert _done(hr, rid, 'approve').status_code == 400

    s = _done(hr, rid, 'preflight').json()['steps']
    assert s['preflight']['by'] == str(w['hr_id']) and s['preflight']['at'] and s['preflight']['byName']
    _done(hr, rid, 'inputs')
    assert post(hr, f'/runs/{rid}/compute').status == 200
    s = _done(hr, rid, 'review').json()['steps']
    assert all(s[k] for k in ('preflight', 'inputs', 'review'))

    # Adding an input clears the Inputs and Review sign-offs, not Pre-flight.
    assert post(hr, f'/runs/{rid}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'BONUS',
                                                        'amount': '1000.00'}]}).status == 201
    s = get(hr, f'/runs/{rid}/steps').body['steps']
    assert s['preflight'] and s['inputs'] is None and s['review'] is None
    _done(hr, rid, 'inputs')
    _done(hr, rid, 'review')
    # Calculating again clears the Review sign-off only.
    assert post(hr, f'/runs/{rid}/compute').status == 200
    s = get(hr, f'/runs/{rid}/steps').body['steps']
    assert s['inputs'] and s['review'] is None
    # "Needs another look" removes that step and the later ones.
    _done(hr, rid, 'review')
    s = _done(hr, rid, 'inputs', 'delete').json()['steps']
    assert s['preflight'] and s['inputs'] is None and s['review'] is None

    # With the policy on, Mark reviewed waits for every step.
    set_policy(demo['company_id'], stepSignOff=True)
    assert get(hr, f'/runs/{rid}/steps').body['required'] is True
    refused = post(hr, f'/runs/{rid}/review')
    assert refused.status == 409 and 'Inputs' in refused.body['error']
    _done(hr, rid, 'inputs')
    _done(hr, rid, 'review')
    assert post(hr, f'/runs/{rid}/review').status == 200
    # A reviewed run's steps can still be reopened; an approved one's cannot.
    assert post(w['hr2'], f'/runs/{rid}/approve').status == 200
    assert _done(hr, rid, 'inputs', 'delete').status_code == 409
