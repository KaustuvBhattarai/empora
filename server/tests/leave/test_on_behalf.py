"""
"Request for…" on My team (CH-16): a manager files leave for a direct report, and the request follows the report's
own approval chain, exactly as if the report had filed it.
"""
from tests.support.sql import one

L = '/api/v1/leave'


def test_a_manager_files_leave_for_a_direct_report_through_the_reports_chain(world):
    r = world.hr.post(f'{L}/adjust', {'employeeId': world.demo['sita'], 'leaveTypeId': world.t('HOME'), 'deltaDays': 10,
                                      'reason': 'opening balance', 'kind': 'allocation'})
    assert r.status_code == 201, r.json()
    team = world.ram.get('/api/v1/people/my-team').json()
    assert [p['id'] for p in team['people']] == [world.demo['sita']]

    own = world.sita.post(f'{L}/requests', {'leaveTypeId': world.t('HOME'), 'from': '2026-09-21', 'to': '2026-09-21', 'reason': 'family'})
    assert own.status_code == 201, own.json()
    for_her = world.ram.post(f'{L}/requests', {'employeeId': world.demo['sita'], 'leaveTypeId': world.t('HOME'),
                                               'from': '2026-09-24', 'to': '2026-09-24', 'reason': 'asked by phone'})
    assert for_her.status_code == 201, for_her.json()

    def chain(request_id):
        return one("""SELECT w.employee_id, w.steps, w.flow_id, l.employee_id AS subject, l.created_by FROM leave_request l
                      JOIN workflow_instance w ON w.id = l.workflow_instance_id WHERE l.id = %s""", [request_id])

    a, b = chain(own.json()['id']), chain(for_her.json()['id'])
    assert str(b['subject']) == str(b['employee_id']) == world.demo['sita']
    assert (b['steps'], b['flow_id']) == (a['steps'], a['flow_id'])
    assert str(b['created_by']) == world.ram_user_id

    # The other way round is refused: Sita manages no one.
    up = world.sita.post(f'{L}/requests', {'employeeId': world.demo['ram'], 'leaveTypeId': world.t('HOME'),
                                           'from': '2026-09-25', 'to': '2026-09-25', 'reason': 'x'})
    assert up.status_code == 403
