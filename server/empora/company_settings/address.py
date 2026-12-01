"""The company's postal address as printed on certificates, letters and statutory reports (AD-26)."""
from __future__ import annotations


def full_address(profile: dict | None) -> str | None:
    """The address line, the second line, the city, the district and the province, joined with commas; the plain
    `address` alone when none of the structured parts is filled in."""
    p = profile or {}
    parts = [str(p[k]).strip() for k in ('address', 'addressLine2', 'city', 'district', 'province') if p.get(k) and str(p[k]).strip()]
    return ', '.join(parts) or None
