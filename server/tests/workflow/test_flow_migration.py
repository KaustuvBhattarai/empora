"""
AD-4: approval chains brought over from Rigo's export and checked. The plan turns per-employee chains into a default
chain plus flows by department or people; apply is all or nothing and runs twice without duplicates; the check has a
row per employee and type with a state (OK, Falls back to HR, Nobody, Tie) and a CSV; compare puts Rigo's levels next
to Empora's; flows can be found by person. HR only, and only within the company.
"""
import pytest

from empora.core.errors import BadRequestError, ForbiddenError
from empora.db.models import ApprovalFlow, AuditLog, WorkflowDefinition
from empora.workflow import flow_admin, migration
from tests.web.factories import make_company

from .helpers import api, emp, unit

HEADER = 'emp_code,request_type,l1,l2,l3\n'


@pytest.fixture
def org(demo, login_as):
    c, b = demo['company_id'], demo['branch_id']
    boss = emp(c, branch=b, code='B01', name='Boss')
    sales = unit(c, 'SALES', None, boss)
    plant = unit(c, 'PLANT', None, boss)
    lead = emp(c, org_unit=sales, manager=boss, branch=b, code='L01', name='Lead')
    s1 = emp(c, org_unit=sales, manager=lead, branch=b, code='S01', name='Sales One')
    s2 = emp(c, org_unit=sales, manager=lead, branch=b, code='S02', name='Sales Two')
    p1 = emp(c, org_unit=plant, manager=boss, branch=b, code='P01', name='Plant One')
    p2 = emp(c, org_unit=plant, manager=boss, branch=b, code='P02', name='Plant Two')
    q = emp(c, branch=b, code='Q01', name='Quality')
    logins = {'hr': login_as(['hr']), 'emp': login_as(['employee'], s1), 'boss': login_as(['manager'], boss),
              'lead': login_as(['manager'], lead), 'q': login_as(['employee'], q)}
    return {'c': c, 'sales': sales, 'plant': plant, 'ids': {'S01': s1, 'S02': s2, 'P01': p1, 'P02': p2, 'L01': lead, 'Q01': q},
            **logins}


# Sales people: line manager then department head; plant people: Q01 (a named person) and the line manager together;
# the lead: line manager only.
EXPORT = HEADER + '\n'.join([
    'S01,Leave,L01,B01,', 'S02,Leave,L01,B01,', 'L01,Leave,B01,,',
    'P01,Leave,Q01|B01,,', 'P02,Leave,Q01;B01,,',
]) + '\n'


def test_the_plan_makes_a_default_chain_and_flows_by_department(org):
    p = migration.plan(org['hr'].user, EXPORT)
    assert p['errors'] == []
    leave = next(t for t in p['types'] if t['objectType'] == 'leave_request')
    # Line manager → manager's manager is what S01 and S02 share (L01 is their manager, B01 his manager).
    assert [s['kind'] for s in leave['defaultSteps']] == ['manager', 'manager2'] and leave['onDefault'] == 2
    by = {f['by']: f for f in leave['flows']}
    assert by['department']['conditions']['orgUnitIds'] == [org['plant']]
    plant_step = by['department']['steps'][0]
    assert plant_step['kind'] == 'any' and {m['kind'] for m in plant_step['members']} == {'user', 'manager'}
    assert by['people']['conditions']['employeeIds'] == [org['ids']['L01']]
    assert not ApprovalFlow.objects.for_company(org['c']).exists()          # the preview posts nothing


def test_apply_is_audited_all_or_nothing_and_twice_adds_nothing(org):
    out = migration.apply(org['hr'].user, EXPORT)
    assert out == {'defaults': 1, 'created': 2, 'updated': 0}
    assert WorkflowDefinition.objects.for_company(org['c']).get(object_type='leave_request').steps[0]['kind'] == 'manager'
    again = migration.apply(org['hr'].user, EXPORT)
    assert again['created'] == 0 and ApprovalFlow.objects.for_company(org['c']).count() == 2
    assert AuditLog.objects.filter(table_name='approval_flow', action='import').count() == 2
    with pytest.raises(BadRequestError):
        migration.apply(org['hr'].user, EXPORT + 'NOPE,Leave,B01,,\n')
    assert ApprovalFlow.objects.for_company(org['c']).count() == 2


def test_the_check_has_a_row_per_employee_and_type_with_states_ties_and_csv(org):
    migration.apply(org['hr'].user, EXPORT)
    hr = api(org['hr'].token)
    r = hr.get('/api/v1/workflow/verify?objectType=leave_request').json()
    rows = {x['empCode']: x for x in r['rows']}
    # Approvers by their account names (the test accounts are named after their e-mail).
    assert rows['S01']['state'] == 'ok' and rows['S01']['steps'][0]['approvers'] == [org['lead'].user.name]
    assert rows['P01']['flow'].startswith('Rigo: Leave')
    assert sorted(rows['P01']['steps'][0]['approvers']) == sorted([org['boss'].user.name, org['q'].user.name])
    assert r['checked'] == len(r['rows']) and sum(r['counts'].values()) == r['checked'] and 'problems' in r
    # Two flows equally specific for P01: a tie, named.
    flow_admin.create_flow(org['hr'].user, {'objectType': 'leave_request', 'name': 'Plant copy',
                                            'conditions': {'orgUnitIds': [org['plant']]}, 'steps': [{'kind': 'manager'}]})
    tie = {x['empCode']: x for x in hr.get('/api/v1/workflow/verify', {'objectType': 'leave_request', 'state': 'tie'})
           .json()['rows']}
    assert set(tie) == {'P01', 'P02'} and 'Plant copy' in tie['P01']['ties']
    only_plant = hr.get('/api/v1/workflow/verify', {'objectType': 'leave_request', 'orgUnitId': org['plant']}).json()
    assert {x['empCode'] for x in only_plant['rows']} == {'P01', 'P02'}
    csv = hr.get('/api/v1/workflow/verify', {'objectType': 'leave_request', 'orgUnitId': org['plant'], 'format': 'csv'})
    lines = csv.content.decode('utf-8-sig').strip().splitlines()
    assert lines[0].startswith('emp_code,name,request_type,flow,l1') and len(lines) == 3


def test_compare_shows_match_or_differs_per_row(org):
    migration.apply(org['hr'].user, EXPORT)
    out = migration.compare(org['hr'].user, EXPORT + 'S01,Overtime,B01,,\n')
    res = {(x['empCode'], x['objectType']): x for x in out['rows']}
    assert all(res[(c, 'leave_request')]['result'] == 'match' for c in ('S01', 'S02', 'L01', 'P01', 'P02'))
    assert res[('S01', 'ot_request')]['result'] == 'differs'
    assert out['counts'] == {'match': 5, 'differs': 1}
    bad = migration.compare(org['hr'].user, HEADER + 'S01,Bonus,B01,,\nZZ,Leave,B01,,\n')
    assert [e['row'] for e in bad['errors']] == [2, 3]


def test_flows_by_person(org):
    migration.apply(org['hr'].user, EXPORT)
    hr = api(org['hr'].token)
    as_starter = hr.get('/api/v1/workflow/flows', {'person': org['ids']['P01']}).json()['flows']
    assert [f['as'] for f in as_starter] == [['initiator']]
    quality = org['ids']['Q01']
    as_approver = hr.get('/api/v1/workflow/flows', {'person': quality}).json()['flows']
    assert [f['as'] for f in as_approver] == [['approver']]


def test_hr_only_and_never_another_companys_people(org, login_as):
    with pytest.raises(ForbiddenError):
        migration.plan(org['emp'].user, EXPORT)
    assert api(org['emp'].token).get('/api/v1/workflow/verify').status_code == 403
    assert api(org['emp'].token).post('/api/v1/workflow/migrate/apply', {'csv': EXPORT}).status_code == 403
    other = make_company('OTHER4', 'Other')
    them = login_as(['hr'], company_id=str(other.id))
    p = migration.plan(them.user, EXPORT)
    assert p['types'] == [] and len(p['errors']) == 5
    assert api(them.token).get('/api/v1/workflow/flows', {'person': org['ids']['P01']}).json()['flows'] == []
    assert migration.verification(them.user, {})['rows'] == []
