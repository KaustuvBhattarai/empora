"""
Nepal's 7 provinces, 77 districts and 753 local bodies (with their number of wards), for address forms and filters.

data.json comes from the local-states-nepal dataset by Sagar Gautam (MIT licence, LICENSE-data), with district
spellings as the government lists them (Achham, Panchthar, Parbat, Ramechhap, Tehrathum, Nawalparasi East and West,
Rukum East and West). Local bodies carry their type: "Birgunj Metropolitan City", "Thori Rural Municipality".

Addresses keep the text they were given (an import keeps Rigo's words); the list offers choices and lets a report
group by district or local body. It does not refuse an address it does not know.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def divisions() -> dict:
    """{'provinces': [{'name', 'districts': [{'name', 'localBodies': [{'name', 'wards'}]}]}]}"""
    with open(Path(__file__).with_name('data.json'), encoding='utf-8') as f:
        data = json.load(f)
    return {'provinces': data['provinces']}


def _key(s: str | None) -> str:
    return ' '.join(str(s or '').lower().split())


@lru_cache(maxsize=1)
def _districts() -> dict[str, tuple[str, dict]]:
    return {_key(d['name']): (p['name'], d) for p in divisions()['provinces'] for d in p['districts']}


def province_of(district: str | None) -> str | None:
    """The province a district is in (any case and spacing), or None when it is not a district of the list."""
    hit = _districts().get(_key(district))
    return hit[0] if hit else None


def wards_of(district: str | None, local_body: str | None) -> int | None:
    """How many wards a local body of that district has, or None when either is not in the list. A local body may be
    named with or without its type ("Birgunj" or "Birgunj Metropolitan City")."""
    hit = _districts().get(_key(district))
    if not hit:
        return None
    k = _key(local_body)
    for lb in hit[1]['localBodies']:
        full = _key(lb['name'])
        if k == full or (k and full.startswith(k + ' ') and full[len(k) + 1:] in _TYPES):
            return lb['wards']
    return None


_TYPES = {'metropolitan city', 'sub-metropolitan city', 'municipality', 'rural municipality'}
