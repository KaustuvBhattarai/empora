"""PS-22: Rigo's Tax Certificate Income Groups. Heads in one group print as one line with their total; ungrouped heads
print on their own."""
from __future__ import annotations

from decimal import Decimal

from empora.payroll.compliance import annual_summaries

from .helpers import get, patch
from .test_payroll_exceptions import P5, regular, w  # noqa: F401  (w is the fixture)


def test_heads_in_a_group_print_as_one_line(w):
    ram, sita = w['demo']['ram'], w['demo']['sita']
    # Ram has BASIC and DA, Sita BASIC and ALLOWANCE: put DA and ALLOWANCE in one group.
    for code in ('DA', 'ALLOWANCE'):
        r = patch(w['hr'], f'/components/{code}', {'certificateGroup': ' Allowances '})
        assert r.status == 200, r
    comps = {c['code']: c for c in get(w['hr'], '/components').body['components']}
    assert comps['DA']['certificate_group'] == 'Allowances' and comps['BASIC']['certificate_group'] is None
    regular(w, P5)
    by = {s['employee']['id']: s for s in annual_summaries(w['demo']['company_id'], 2083, [ram, sita])}
    heads = {h['name']: h for h in by[str(sita)]['incomeHeads']}
    assert set(heads) == {'Basic salary', 'Allowances'}
    assert heads['Allowances']['amount'] == '20000.00' and heads['Allowances']['code'] == 'group:Allowances'
    ram_heads = {h['name']: h for h in by[str(ram)]['incomeHeads']}
    assert Decimal(ram_heads['Allowances']['amount']) == Decimal('7380.00')
    # Clearing the group puts the head back on its own line.
    assert patch(w['hr'], '/components/DA', {'certificateGroup': None}).status == 200
    ram_heads = {h['name'] for h in annual_summaries(w['demo']['company_id'], 2083, [ram])[0]['incomeHeads']}
    assert ram_heads == {'Basic salary', 'Dearness allowance'}
