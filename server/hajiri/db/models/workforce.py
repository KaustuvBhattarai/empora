"""Industrial workforce tables (docs/industrial-baseline.md): cost centres, worker categories, labour suppliers
(contractors), rotation patterns and crews, shop-floor credentials and allowance rules.

Written by hand (not generated): the tables are created by the migrations 0017 onwards with raw SQL, as the other
tables are. Foreign keys use DO_NOTHING: the database enforces ON DELETE itself.
"""
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet


class CostCentre(models.Model):
    """A company's cost centre (a plant, a line, a service department...). Org units carry a default one and the dated
    employee assignment may name its own; payroll totals labour cost by the one in force (workforce/placement.py)."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('hajiri.Company', models.DO_NOTHING, related_name='cost_centres')
    code = models.TextField()
    name_en = models.TextField()
    name_ne = models.TextField(blank=True, null=True)
    parent = models.ForeignKey('self', models.DO_NOTHING, related_name='children', blank=True, null=True)
    active = models.BooleanField(db_default=True)
    note = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'cost_centre'
        unique_together = (('company', 'code'),)

    def __str__(self):
        return f'{self.code} {self.name_en}'
