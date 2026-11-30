"""
Calibration overrides under maker-checker (audit 04 §1 "Control", SEC-C-03): with people.policy.makerChecker on, HR's
override of a final rating waits for a different HR user; the cycle cannot be released while one waits.
"""
import pytest

from empora.core.errors import ConflictError, ForbiddenError
from empora.performance import services as perf
from empora.workflow import service as wf
from tests.support.sql import one
from tests.web.factories import make_user, set_safeguards

from .test_services import Cycle


def test_a_calibration_override_waits_for_a_second_hr_user_and_blocks_release(w):
    c = Cycle(w).setup().launch().self_review().peers().manager()
    assert perf.advance_cycle(w.hr, c.cycle) == 'calibration'
    set_safeguards(w.co, maker_checker=True)
    hr2 = make_user(w.co, roles=['hr'])
    before = one('SELECT final_rating FROM perf_review WHERE id = %s', [c.review])['final_rating']
    r = perf.calibrate(w.hr, c.review, {'finalRating': 2, 'reason': 'Bring in line with the team'})
    assert r['pending'] is True
    assert one('SELECT final_rating FROM perf_review WHERE id = %s', [c.review])['final_rating'] == before
    detail = perf.review_detail(hr2, c.review)
    waiting = detail['pendingCalibration']
    assert waiting['requestId'] == r['requestId'] and waiting['requestedById'] == w.hr.id
    assert {'field': 'finalRating', 'label': 'Final rating', 'from': waiting['changes'][1]['from'], 'to': '2'} == waiting['changes'][1]
    with pytest.raises(ConflictError, match='already waiting for approval'):
        perf.calibrate(hr2, c.review, {'finalRating': 3, 'reason': 'Second opinion'})
    with pytest.raises(ConflictError, match='1 calibration override waits for a second HR approval'):
        perf.advance_cycle(w.hr, c.cycle)
    inst = waiting['instanceId']
    with pytest.raises(ForbiddenError, match='you made this request'):
        wf.decide(w.hr, inst, 'approve')
    assert wf.decide(hr2, inst, 'approve') == 'approved'
    row = one('SELECT final_rating, calibrated_by, calibration_reason FROM perf_review WHERE id = %s', [c.review])
    assert float(row['final_rating']) == 2 and str(row['calibrated_by']) == hr2.id
    trail = one("SELECT after FROM audit_log WHERE table_name = 'perf_review' AND action = 'calibrate' AND row_id = %s", [c.review])
    assert trail['after']['requestedBy'] == w.hr.id
    assert perf.review_detail(hr2, c.review)['pendingCalibration'] is None
    assert perf.advance_cycle(w.hr, c.cycle) == 'released'


def test_an_override_approved_after_the_cycle_left_calibration_is_refused(w):
    c = Cycle(w).setup().launch().self_review().peers().manager()
    assert perf.advance_cycle(w.hr, c.cycle) == 'calibration'
    set_safeguards(w.co, maker_checker=True)
    hr2 = make_user(w.co, roles=['hr'])
    r = perf.calibrate(w.hr, c.review, {'finalRating': 5, 'reason': 'Exceptional year'})
    from tests.support.sql import execute
    execute("UPDATE perf_cycle SET status = 'released' WHERE id = %s", [c.cycle])
    inst = perf.review_detail(hr2, c.review)['pendingCalibration']['instanceId']
    with pytest.raises(ConflictError, match='the cycle has left calibration'):
        wf.decide(hr2, inst, 'approve')
    assert one("SELECT status FROM profile_change_request WHERE id = %s", [r['requestId']])['status'] == 'pending'
