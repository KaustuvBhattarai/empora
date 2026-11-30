"""
Pay records beside the salary structure, as Rigo keeps them (docs/rigo-parity/07-payroll-processing.md):
- Additional SSF (PP-3): a voluntary monthly amount an employee pays into SSF on top of the 11%, from a BS month, and
  the employee's requests to start or change it.
"""
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['SsfAdditional', 'SsfAdditionalRequest']


class SsfAdditionalRequest(models.Model):
    """An employee's request to start, change or stop (amount 0) their additional SSF from a BS month."""
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='ssf_additional_requests')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='ssf_additional_requests')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    from_bs_year = models.SmallIntegerField()
    from_bs_month = models.SmallIntegerField()
    note = models.TextField(blank=True, null=True)
    status = models.TextField(choices=Status, db_default='pending')
    workflow_instance_id = models.UUIDField(blank=True, null=True)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additional_requests_as_created_by',
                                   db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    decided_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additional_requests_as_decided_by',
                                   db_column='decided_by', blank=True, null=True)
    decided_at = models.DateTimeField(blank=True, null=True)
    decision_note = models.TextField(blank=True, null=True)

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'ssf_additional_request'

    def __str__(self):
        return f'SsfAdditionalRequest {self.id}'


class SsfAdditional(models.Model):
    """A monthly additional SSF amount from a BS month until a later month (open-ended when to_* is null)."""
    class State(models.TextChoices):
        ACTIVE = 'active', 'Active'
        STOPPED = 'stopped', 'Stopped'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='ssf_additionals')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='ssf_additionals')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    from_bs_year = models.SmallIntegerField()
    from_bs_month = models.SmallIntegerField()
    to_bs_year = models.SmallIntegerField(blank=True, null=True)
    to_bs_month = models.SmallIntegerField(blank=True, null=True)
    state = models.TextField(choices=State, db_default='active')
    request = models.ForeignKey(SsfAdditionalRequest, models.DO_NOTHING, related_name='ssf_additionals', blank=True, null=True)
    note = models.TextField(blank=True, null=True)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additionals_as_created_by',
                                   db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'ssf_additional'

    def __str__(self):
        return f'SsfAdditional {self.id}'

