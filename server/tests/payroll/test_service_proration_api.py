"""PS-2 through the API: "Prorate for days employed" apart from "Deduct unpaid leave", and the double-proration
warning on a formula head."""
from __future__ import annotations

from .helpers import get, patch, post
from .test_payroll_exceptions import w  # noqa: F401  (the fixture)


def _components(w):
    return {c['code']: c for c in get(w['hr'], '/components').body['components']}


def test_seeded_heads_keep_their_proration_and_new_heads_follow_unpaid_leave_unless_told(w):
    c = _components(w)
    assert (c['BASIC']['depends_on_payment_days'], c['BASIC']['prorate_service']) == (True, True)
    assert (c['OT']['depends_on_payment_days'], c['OT']['prorate_service']) == (False, False)
    assert post(w['hr'], '/components', {'code': 'COMM', 'nameEn': 'Communication', 'type': 'earning', 'prorateService': True}).status == 201
    assert post(w['hr'], '/components', {'code': 'RETAIN', 'nameEn': 'Retention', 'type': 'earning'}).status == 201
    c = _components(w)
    assert (c['COMM']['depends_on_payment_days'], c['COMM']['prorate_service']) == (False, True)
    assert (c['RETAIN']['depends_on_payment_days'], c['RETAIN']['prorate_service']) == (False, False)
    assert patch(w['hr'], '/components/RETAIN', {'nameEn': 'Retention amount'}).body == {'ok': True}
    assert _components(w)['RETAIN']['prorate_service'] is False  # left out of the edit: kept


def test_a_prorated_formula_on_a_prorated_head_is_flagged(w):
    r = post(w['hr'], '/components', {'code': 'HOUSING', 'nameEn': 'Housing', 'type': 'earning', 'formula': 'BASIC * 0.2',
                                      'dependsOnPaymentDays': True})
    assert r.status == 201
    assert r.body['warnings'] == ['BASIC is already prorated, so HOUSING = BASIC * 0.2 is prorated twice. Turn off proration on '
                                  'HOUSING, or refer to an unprorated head.']
    fixed = patch(w['hr'], '/components/HOUSING', {'dependsOnPaymentDays': False, 'prorateService': False})
    assert fixed.status == 200 and 'warnings' not in fixed.body
