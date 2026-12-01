"""Request bodies of the e-signature API (strict: unknown keys are refused)."""
from __future__ import annotations

import re

from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from empora.core.validation import IsoDateField
from empora.people.serializers import StrictSerializer, nullish_text, text


class _Fraction(serializers.FloatField):
    def __init__(self, **kw):
        super().__init__(min_value=0.0, max_value=1.0, **kw)


#: Field types a box can be (what the signer does there).
KINDS = ('signature', 'initials', 'name', 'email', 'date', 'text', 'number', 'checkbox', 'select')
#: Boxes per person on one document (initials on every page of a long contract fit).
MAX_FIELDS = 200
MAX_SIGNERS = 20


@extend_schema_serializer(component_name='SignaturePlacementIn')
class PlacementIn(StrictSerializer):
    """A field box: page (0-based, -1 = the audit-trail page) and x, y, w, h as fractions of the page, origin top
    left. kind is what the signer does there; label names the field; options are the choices of a dropdown."""
    page = serializers.IntegerField(min_value=-1, max_value=9999)
    kind = serializers.ChoiceField(KINDS, default='signature')
    label = nullish_text(60)
    required = serializers.BooleanField(default=True)
    options = serializers.ListField(child=serializers.CharField(max_length=60), required=False, max_length=30)
    #: For a date field: the calendar it is shown and filled in (AD by default, or BS).
    calendar = serializers.ChoiceField(('ad', 'bs'), required=False)
    x = _Fraction()
    y = _Fraction()
    w = _Fraction()
    h = _Fraction()

    def validate(self, attrs):
        if attrs['w'] < 0.015 or attrs['h'] < 0.008:
            raise serializers.ValidationError('The field box is too small.')
        if attrs['x'] + attrs['w'] > 1.0001 or attrs['y'] + attrs['h'] > 1.0001:
            raise serializers.ValidationError('The field box goes off the page.')
        if attrs['kind'] == 'select':
            opts = list(dict.fromkeys(o.strip() for o in attrs.get('options') or [] if o.strip()))
            if len(opts) < 2:
                raise serializers.ValidationError('A dropdown needs at least two options.')
            attrs['options'] = opts
        else:
            attrs.pop('options', None)
        if attrs['kind'] != 'date':
            attrs.pop('calendar', None)
        return attrs


@extend_schema_serializer(component_name='SignatureSignerIn')
class SignerIn(StrictSerializer):
    """A person on the document: 'sign' signs and fills in their fields; 'view' gets a copy (no fields)."""
    employeeId = serializers.UUIDField()
    role = serializers.ChoiceField(('sign', 'view'), default='sign')
    placements = PlacementIn(many=True, required=False, max_length=MAX_FIELDS)


@extend_schema_serializer(component_name='SignaturePrefilledIn')
class PrefilledIn(StrictSerializer):
    """A field HR fills before sending: text, date, a tick, or a picture (a PNG or JPEG data URL, e.g. a logo or stamp)."""
    page = serializers.IntegerField(min_value=0, max_value=9999)
    kind = serializers.ChoiceField(('text', 'date', 'name', 'checkbox', 'image'))
    label = nullish_text(60)
    value = serializers.CharField(max_length=400_000, allow_blank=True, trim_whitespace=False)
    #: For a date: the calendar HR filled it in (kept so a draft reopens the same way).
    calendar = serializers.ChoiceField(('ad', 'bs'), required=False)
    x = _Fraction()
    y = _Fraction()
    w = _Fraction()
    h = _Fraction()

    def validate(self, attrs):
        if attrs['x'] + attrs['w'] > 1.0001 or attrs['y'] + attrs['h'] > 1.0001:
            raise serializers.ValidationError('The field goes off the page.')
        v = attrs['value']
        if attrs['kind'] == 'image':
            if not re.match(r'^data:image/(png|jpeg);base64,[A-Za-z0-9+/=]+$', v):
                raise serializers.ValidationError('Add a PNG or JPEG picture.')
        elif attrs['kind'] == 'checkbox':
            attrs['value'] = 'true' if v == 'true' else ''
        else:
            attrs['value'] = ' '.join(v.split())[:200]
            if not attrs['value']:
                raise serializers.ValidationError(f"Fill in \"{attrs.get('label') or 'your field'}\" before sending.")
        if attrs['kind'] != 'date':
            attrs.pop('calendar', None)
        return attrs


@extend_schema_serializer(component_name='SignatureRequestIn')
class RequestIn(StrictSerializer):
    fileId = serializers.UUIDField(required=False)
    title = text(200)
    message = nullish_text(2000)
    sequential = serializers.BooleanField(default=False)
    dueOn = IsoDateField(as_string=False, required=False, allow_null=True)
    signers = SignerIn(many=True, min_length=1, max_length=MAX_SIGNERS)
    prefilled = PrefilledIn(many=True, required=False, max_length=MAX_FIELDS)
    send = serializers.BooleanField(default=False)


@extend_schema_serializer(component_name='SignatureFieldValueIn')
class FieldValueIn(StrictSerializer):
    """What the signer typed into the field at `index` of their placements."""
    index = serializers.IntegerField(min_value=0, max_value=MAX_FIELDS - 1)
    value = serializers.CharField(max_length=200, allow_blank=True)


@extend_schema_serializer(component_name='SignatureSignIn')
class SignIn(StrictSerializer):
    """The signature (and initials) as PNG data URLs (drawn, or typed and drawn by the page), consent, and the password
    again."""
    signature = serializers.CharField(max_length=800_000, trim_whitespace=False)
    consent = serializers.BooleanField()
    password = serializers.CharField(max_length=200, trim_whitespace=False)
    values = FieldValueIn(many=True, required=False, max_length=MAX_FIELDS)
    #: The initials as a PNG data URL, needed when the signer has an initials box.
    initials = serializers.CharField(max_length=300_000, trim_whitespace=False, required=False, allow_null=True)


@extend_schema_serializer(component_name='SignatureDeclineIn')
class DeclineIn(StrictSerializer):
    reason = text(500)


@extend_schema_serializer(component_name='SignatureVoidIn')
class VoidIn(StrictSerializer):
    reason = text(500)


@extend_schema_serializer(component_name='SavedSignatureIn')
class SavedSignatureIn(StrictSerializer):
    """The person's signature as a PNG data URL (drawn, typed or an uploaded photo with the paper removed)."""
    signature = serializers.CharField(max_length=800_000, trim_whitespace=False)
