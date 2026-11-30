"""
Several approvers in one step (AD-5, Rigo's "Level N Approvers: one or more users or positions"): a step of kind 'any'
is decided by the first of its members to act; a step of kind 'all' waits for each member. Absence, delegation and HR
fall back as for one approver; preview and checks show every name; other companies' people cannot be named.
"""
import pytest

from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError, ValidationError
from empora.db.models import ApprovalFlow, ApproverDelegate, LeaveRequest, UserGroup, WorkflowDefinition
from empora.workflow import approver_update, flow_admin, service
from empora.workflow.flows import parse_steps, step_label

from .helpers import emp, leave_type, new_object_id, unit


@pytest.fixture
def world(demo, login_as):
    service.register_handler('letter_request', lambda *a: None)
    c = demo['company_id']
    head = emp(c, branch=demo['branch_id'])
    dept = unit(c, 'OPS', None, head)
    mgr = emp(c, org_unit=dept, manager=head, branch=demo['branch_id'])
    worker = emp(c, org_unit=dept, manager=mgr, branch=demo['branch_id'])
    a_emp, b_emp, d_emp = (emp(c, branch=demo['branch_id']) for _ in range(3))
    w = {'c': c, 'worker': worker, 'mgr': mgr, 'head': head,
         'hr': login_as(['hr']), 'admin': login_as(['admin']),
         'a': login_as(['employee'], a_emp), 'b': login_as(['employee'], b_emp), 'd': login_as(['employee'], d_emp),
         'mgr_l': login_as(['manager'], mgr), 'worker_l': login_as(['employee'], worker),
         'a_emp': a_emp, 'b_emp': b_emp}
    yield w
    service.unregister_handler('letter_request')


def _default(w, steps):
    return flow_admin.set_default(w['hr'].user, 'letter_request', {'steps': steps})


def _start(w):
    return service.start_workflow(company_id=w['c'], object_type='letter_request', object_id=new_object_id(),
                                  employee_id=w['worker'], title='t', body='b')


def _inbox(login):
    return [i['instanceId'] for i in service.inbox_for(login.user)]


def _decide(login, iid, decision='approve', reason=None):
    return service.decide(login.user, iid, decision, reason=reason)


def _both(w, kind='any'):
    return {'kind': kind, 'members': [{'kind': 'user', 'userId': w['a'].user_id}, {'kind': 'user', 'userId': w['b'].user_id}]}


def _away_today(company_id, employee_id):
    day = npt_today()
    LeaveRequest.objects.create(employee_id=employee_id, leave_type_id=leave_type(company_id, 'LWP'), from_date=day, to_date=day,
                                days_requested=1, status=LeaveRequest.Status.APPROVED)


def test_any_step_reaches_both_and_the_first_decision_closes_it(world):
    w = world
    saved = _default(w, [_both(w), {'kind': 'role', 'role': 'hr'}])
    assert saved['steps'][0]['kind'] == 'any' and len(saved['steps'][0]['members']) == 2
    inst = _start(w)
    assert inst['id'] in _inbox(w['a']) and inst['id'] in _inbox(w['b'])
    assert _decide(w['a'], inst['id']) == 'pending'
    # It left B's inbox and the next step (HR) started.
    assert inst['id'] not in _inbox(w['b'])
    assert inst['id'] in _inbox(w['hr'])
    with pytest.raises(ForbiddenError):
        _decide(w['b'], inst['id'])
    assert _decide(w['hr'], inst['id']) == 'approved'


def test_any_step_with_both_away_goes_to_delegates_or_hr(world):
    w = world
    _default(w, [_both(w)])
    _away_today(w['c'], w['a_emp'])
    _away_today(w['c'], w['b_emp'])
    inst = _start(w)
    # Nobody of the step is left: HR decides, as with one approver.
    assert inst['id'] not in _inbox(w['a']) and inst['id'] not in _inbox(w['b'])
    assert inst['id'] in _inbox(w['hr'])
    # A delegate for one of them takes the request instead.
    ApproverDelegate.objects.create(company_id=w['c'], user_id=w['a'].user_id, delegate_id=w['d'].user_id, from_date=npt_today(),
                                    to_date=npt_today(), created_by_id=w['hr'].user_id)
    assert inst['id'] in _inbox(w['d'])
    assert _decide(w['d'], inst['id']) == 'approved'


def test_preview_and_label_show_every_name(world):
    w = world
    _default(w, [_both(w)])
    p = flow_admin.preview(w['hr'].user, {'objectType': 'letter_request', 'employeeId': w['worker']})
    names = {a['id'] for a in p['steps'][0]['approvers']}
    assert names == {w['a'].user_id, w['b'].user_id}
    assert p['steps'][0]['label'] == f"{w['a'].user.name} or {w['b'].user.name}"
    assert ' and ' in step_label(_both(w, 'all'))


def test_positions_and_people_mix_in_one_step(world):
    w = world
    _default(w, [{'kind': 'any', 'members': [{'kind': 'manager'}, {'kind': 'user', 'userId': w['a'].user_id}]}])
    inst = _start(w)
    assert inst['id'] in _inbox(w['mgr_l']) and inst['id'] in _inbox(w['a'])
    assert _decide(w['mgr_l'], inst['id']) == 'approved'


def test_all_step_waits_for_each_member(world):
    w = world
    _default(w, [_both(w, 'all')])
    inst = _start(w)
    assert inst['id'] in _inbox(w['a']) and inst['id'] in _inbox(w['b'])
    assert _decide(w['a'], inst['id']) == 'pending'
    # A has approved: not asked again and cannot approve twice; B still has it, with a note on the card.
    assert inst['id'] not in _inbox(w['a'])
    with pytest.raises(ForbiddenError):
        _decide(w['a'], inst['id'])
    card = next(i for i in service.inbox_for(w['b'].user) if i['instanceId'] == inst['id'])
    assert any('waiting for' in n for n in card['routing'])
    assert service.get_instance(inst['id'])['current_step'] == 0
    assert _decide(w['b'], inst['id']) == 'approved'


def test_all_step_one_rejection_ends_it(world):
    w = world
    _default(w, [_both(w, 'all')])
    inst = _start(w)
    assert _decide(w['a'], inst['id']) == 'pending'
    assert _decide(w['b'], inst['id'], 'reject', reason='not needed') == 'rejected'


def test_an_override_decides_the_whole_all_step(world):
    w = world
    _default(w, [_both(w, 'all')])
    inst = _start(w)
    with pytest.raises(BadRequestError):
        _decide(w['admin'], inst['id'])         # someone else's step: a reason is needed
    assert _decide(w['admin'], inst['id'], reason='both away this week') == 'approved'


def test_requester_is_never_an_approver_of_their_own_step(world):
    w = world
    _default(w, [{'kind': 'any', 'members': [{'kind': 'user', 'userId': w['worker_l'].user_id},
                                             {'kind': 'user', 'userId': w['a'].user_id}]}])
    inst = _start(w)
    assert inst['id'] not in _inbox(w['worker_l'])
    with pytest.raises(ForbiddenError):
        _decide(w['worker_l'], inst['id'])
    assert _decide(w['a'], inst['id']) == 'approved'


def test_validation(world):
    w = world
    with pytest.raises(ValidationError):
        parse_steps([{'kind': 'any', 'members': [{'kind': 'user', 'userId': w['a'].user_id}]}])
    with pytest.raises(ValidationError):
        parse_steps([{'kind': 'any', 'members': [{'kind': 'role'}, {'kind': 'manager'}]}])       # role needs a role
    with pytest.raises(ValidationError):
        parse_steps([{'kind': 'manager', 'members': [{'kind': 'manager'}, {'kind': 'branch_head'}]}])
    with pytest.raises(ValidationError):
        parse_steps([{'kind': 'any', 'members': [{'kind': 'any'}, {'kind': 'manager'}]}])       # no nesting
    # The same approver twice is one approver, so the step is too small.
    with pytest.raises(ValidationError):
        parse_steps([{'kind': 'any', 'members': [{'kind': 'manager'}, {'kind': 'manager'}]}])


def test_members_from_another_company_are_refused(world, db):
    from tests.web.factories import make_company, make_user
    w = world
    other = make_company('OTHR', 'Other Ltd')
    stranger = make_user(other, roles=['hr'])
    with pytest.raises(BadRequestError):
        _default(w, [{'kind': 'any', 'members': [{'kind': 'user', 'userId': stranger.id},
                                                 {'kind': 'user', 'userId': w['a'].user_id}]}])
    g = UserGroup.objects.create(company_id=str(other.id), name='Theirs')
    with pytest.raises(BadRequestError):
        flow_admin.create_flow(w['hr'].user, {'objectType': 'letter_request', 'name': 'x',
                                              'steps': [{'kind': 'all', 'members': [{'kind': 'group', 'groupId': str(g.id)},
                                                                                    {'kind': 'manager'}]}]})


def test_only_hr_sets_flows_with_several_approvers(world):
    w = world
    with pytest.raises(ForbiddenError):
        flow_admin.set_default(w['mgr_l'].user, 'letter_request', {'steps': [_both(w)]})


def test_group_in_a_step_cannot_be_deleted_and_approver_update_reaches_members(world):
    w = world
    g = flow_admin.create_group(w['hr'].user, {'name': 'Plant', 'userIds': [w['d'].user_id]})['id']
    flow_admin.create_flow(w['hr'].user, {'objectType': 'letter_request', 'name': 'Plant flow',
                                          'conditions': {'employeeIds': [w['worker']]},
                                          'steps': [{'kind': 'any', 'members': [{'kind': 'group', 'groupId': g},
                                                                                {'kind': 'user', 'userId': w['a'].user_id}]}]})
    with pytest.raises(BadRequestError):
        flow_admin.delete_group(w['hr'].user, g)
    approver_update.replace_approver(w['hr'].user, {'fromUserId': w['a'].user_id, 'toUserId': w['b'].user_id,
                                                    'note': 'A moved to sales'})
    steps = ApprovalFlow.objects.get(name='Plant flow').steps
    assert {m.get('userId') for m in steps[0]['members']} == {None, w['b'].user_id}


def test_existing_single_approver_steps_are_unchanged(world):
    w = world
    _default(w, [{'kind': 'manager'}])
    assert WorkflowDefinition.objects.get(company_id=w['c'], object_type='letter_request').steps == [
        {'kind': 'manager', 'role': 'manager'}]
    inst = _start(w)
    assert _decide(w['mgr_l'], inst['id']) == 'approved'
