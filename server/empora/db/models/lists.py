"""Managed lists of a company's levels, units and locations (docs/rigo-parity CH-3), beside branches and departments.

A person's level, unit and location stay the text Rigo recorded (employee.job_level, business_unit, work_location);
employee.job_level_ref and the others point at the list item of that name (a trigger keeps them in step, migration 0082).
"""
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['JobLevel', 'BusinessUnit', 'WorkLocation']


class JobLevel(models.Model):
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='job_levels')
    code = models.TextField()
    name_en = models.TextField()
    # Orders levels in lists, filters and reports (1 first); none sort last.
    rank = models.SmallIntegerField(blank=True, null=True)
    active = models.BooleanField(db_default=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'job_level'

    def __str__(self):
        return str(self.name_en)


class BusinessUnit(models.Model):
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='business_units')
    code = models.TextField()
    name_en = models.TextField()
    active = models.BooleanField(db_default=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'business_unit'

    def __str__(self):
        return str(self.name_en)


class WorkLocation(models.Model):
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='work_locations')
    code = models.TextField()
    name_en = models.TextField()
    branch = models.ForeignKey('empora.Branch', models.DO_NOTHING, related_name='work_locations', blank=True, null=True)
    active = models.BooleanField(db_default=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'work_location'

    def __str__(self):
        return str(self.name_en)
