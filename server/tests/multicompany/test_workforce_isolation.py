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


def _call(client, method, url, body):
    if method in ('get', 'delete'):
        return getattr(client, method)(url)
    return getattr(client, method)(url, body or {}, content_type=J)


@pytest.mark.parametrize('case', CASES, ids=[c[0] for c in CASES])
def test_workforce_ids_of_another_company_are_not_found(world, case):
    name, method, url, maker, body = case
    target = url.format(id=maker(world).id)
    for outsider in (world.signed_in(world.admin_c), world.signed_in(world.admin_a)):
        r = _call(outsider, method, target, body)
        assert r.status_code == 404, f'{name}: got {r.status_code} {r.content[:200]}'
    r = _call(world.signed_in(world.admin_b), method, target, body)
    assert r.status_code != 404 and r.status_code < 500, f'{name}: Beta admin got {r.status_code} {r.content[:200]}'


def test_the_control_employee_exists(world):
    assert admin_b_employee(world).company_id == world.beta.id
