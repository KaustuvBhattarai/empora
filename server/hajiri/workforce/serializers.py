"""Request bodies of the workforce API (strict: unknown keys are refused, as the people API does)."""
from __future__ import annotations

from rest_framework import serializers

from hajiri.core.validation import IsoDateField
from hajiri.people.serializers import StrictSerializer, nullish, nullish_text, text


class _Strict(StrictSerializer):
    """`from` and `to` are Python keywords: subclasses list such fields in `keyword_fields`."""
    keyword_fields: dict = {}

    def get_fields(self):
        fields = super().get_fields()
        for name, make in self.keyword_fields.items():
            fields[name] = make()
        return fields


class CostCentreIn(_Strict):
    code = text(20)
    nameEn = text(120)
    nameNe = nullish_text(120)
    parentId = nullish(serializers.UUIDField)
    active = serializers.BooleanField(required=False)
    note = nullish_text(500)


class PlacementIn(_Strict):
    """Workforce fields of the dated assignment, from a date. A key left out keeps its value; null clears it."""
    costCentreId = nullish(serializers.UUIDField)
    keyword_fields = {'from': IsoDateField}
