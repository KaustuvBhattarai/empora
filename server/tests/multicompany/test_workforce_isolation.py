"""Industrial baseline endpoints that take an id: a Beta row is not found from Gamma, nor from Alpha by the group
administrator working there, and is found by Beta's own administrator (the control)."""
from __future__ import annotations

import pytest

from hajiri.db import models as m

from .test_isolation import admin_b_employee

pytestmark = pytest.mark.django_db
J = 'application/json'


def cost_centre(w):
    return m.CostCentre.objects.create(company=w.beta, code='BETA-CC', name_en='Beta plant')


def worker(w):
    from tests.web.factories import make_employee
    return make_employee(w.beta, name='Beta worker')


# (name, method, url with {id}, maker, body)
CASES = [
    ('cost centre update', 'patch', '/api/v1/workforce/cost-centres/{id}', cost_centre, {'nameEn': 'Renamed'}),
    ('cost centre delete', 'delete', '/api/v1/workforce/cost-centres/{id}', cost_centre, None),
    ('placement read', 'get', '/api/v1/workforce/employees/{id}/placement', worker, None),
    ('placement change', 'put', '/api/v1/workforce/employees/{id}/placement', worker,
     {'from': '2030-01-01', 'costCentreId': None}),
]


def worker_category(w):
    return m.WorkerCategory.objects.create(company=w.beta, code='BETA-CAS', name_en='Beta casual')


def contractor(w):
    return m.Contractor.objects.create(company=w.beta, code='BETA-S1', name='Beta supplier')


CASES += [
    ('worker category update', 'patch', '/api/v1/workforce/worker-categories/{id}', worker_category, {'nameEn': 'Renamed'}),
    ('worker category delete', 'delete', '/api/v1/workforce/worker-categories/{id}', worker_category, None),
    ('contractor update', 'patch', '/api/v1/workforce/contractors/{id}', contractor, {'name': 'Renamed'}),
    ('contractor delete', 'delete', '/api/v1/workforce/contractors/{id}', contractor, None),
]



def pattern(w):
    return m.ShiftPattern.objects.create(company=w.beta, code='BETA-P', name='Beta pattern', cycle_days=1)


def crew(w):
    from datetime import date
    return m.Crew.objects.create(company=w.beta, code='BETA-A', name='Beta crew', pattern=pattern(w),
                                 anchor_date=date(2030, 1, 1))


def crew_with_member(w):
    from datetime import date
    from django.db.backends.postgresql.psycopg_any import DateRange
    c = crew(w)
    m.CrewMember.objects.create(crew=c, employee_id=w.admin_b.employee_id, valid=DateRange(date(2030, 1, 1), None))
    return c


CASES += [
    ('pattern update', 'patch', '/api/v1/workforce/shift-patterns/{id}', pattern, {'name': 'Renamed'}),
    ('pattern delete', 'delete', '/api/v1/workforce/shift-patterns/{id}', pattern, None),
    ('crew update', 'patch', '/api/v1/workforce/crews/{id}', crew, {'name': 'Renamed'}),
    ('crew delete', 'delete', '/api/v1/workforce/crews/{id}', crew, None),
    ('crew members', 'get', '/api/v1/workforce/crews/{id}/members', crew, None),
    ('crew members add', 'post', '/api/v1/workforce/crews/{id}/members', crew,
     {'employeeIds': ['{emp}'], 'from': '2030-01-01'}),
    ('crew members remove', 'post', '/api/v1/workforce/crews/{id}/members/remove', crew_with_member,
     {'employeeIds': ['{emp}'], 'from': '2030-02-01'}),
]


def branch(w):
    return m.Branch.objects.create(company=w.beta, code='BETA-BR', name_en='Beta plant')


CASES += [
    ('working time by crew', 'get', '/api/v1/workforce/working-time?from=2030-01-01&to=2030-01-07&crewId={id}', crew, None),
    ('working time by branch', 'get', '/api/v1/workforce/working-time?from=2030-01-01&to=2030-01-07&branchId={id}', branch, None),
]


def worker_with_badge(w):
    e = worker(w)
    m.EmployeeBadge.objects.create(company=w.beta, employee=e, selector=str(e.id.int % 10 ** 8).zfill(8), secret_hash='x')
    return e


CASES += [
    ('shop floor read', 'get', '/api/v1/workforce/employees/{id}/shop-floor', worker, None),
    ('kiosk pin issue', 'post', '/api/v1/workforce/employees/{id}/kiosk-pin', worker, None),
    ('badge issue', 'post', '/api/v1/workforce/employees/{id}/badge', worker, None),
    ('badge revoke', 'delete', '/api/v1/workforce/employees/{id}/badge', worker_with_badge, None),
    ('sign-in pin issue', 'post', '/api/v1/workforce/employees/{id}/sign-in-pin', worker, None),
    ('sign-in pin remove', 'delete', '/api/v1/workforce/employees/{id}/sign-in-pin', worker, None),
    ('device pin set', 'put', '/api/v1/workforce/employees/{id}/device-pin', worker, {'branchId': 'not-a-branch'}),
    ('device pin end', 'post', '/api/v1/workforce/employees/{id}/device-pin/end', worker, {'branchId': 'not-a-branch'}),
]

def allowance_rule(w):
    from datetime import date

    from django.db.backends.postgresql.psycopg_any import DateRange
    return m.AllowanceRule.objects.create(company=w.beta, code='BETA_ALW', name='Beta night allowance', kind='night',
                                          amount='50.00', valid=DateRange(date(2030, 1, 1), None, '[)'))


def payroll_run(w):
    from datetime import date
    period = m.PayrollPeriod.objects.create(company=w.beta, bs_year=2086, bs_month=9, start_ad=date(2030, 1, 1),
                                            end_ad=date(2030, 1, 29), days=29)
    return m.PayrollRun.objects.create(company=w.beta, period=period)


CASES += [
    ('allowance rule end', 'post', '/api/v1/workforce/allowance-rules/{id}/end', allowance_rule, {'to': '2030-12-31'}),
    ('allowance rule delete', 'delete', '/api/v1/workforce/allowance-rules/{id}', allowance_rule, None),
    ('cost centre totals', 'get', '/api/v1/workforce/cost-centre-totals?runId={id}', payroll_run, None),
]


def _call(client, method, url, body):
    if method in ('get', 'delete'):
        return getattr(client, method)(url)
    return getattr(client, method)(url, body or {}, content_type=J)


@pytest.mark.parametrize('case', CASES, ids=[c[0] for c in CASES])
def test_workforce_ids_of_another_company_are_not_found(world, case):
    name, method, url, maker, body = case
    target = url.format(id=maker(world).id)
    emp = str(world.admin_b.employee_id)
    if body:
        body = {k: ([x.format(emp=emp) for x in v] if isinstance(v, list) else v) for k, v in body.items()}
    for outsider in (world.signed_in(world.admin_c), world.signed_in(world.admin_a)):
        r = _call(outsider, method, target, body)
        assert r.status_code == 404, f'{name}: got {r.status_code} {r.content[:200]}'
    r = _call(world.signed_in(world.admin_b), method, target, body)
    assert r.status_code != 404 and r.status_code < 500, f'{name}: Beta admin got {r.status_code} {r.content[:200]}'


def test_the_control_employee_exists(world):
    assert admin_b_employee(world).company_id == world.beta.id
