"""System access register (docs/rigo-parity/02-core-hr-events.md EV-28), as Rigo's Systems and Access: the company's
systems with their owners and roles, access groups (roles granted together), and every access change asked for one
employee, decided by the system's owner.

Foreign keys use DO_NOTHING: the database enforces ON DELETE (cascade, set null or restrict) itself.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['AccessSystem', 'AccessSystemRole', 'AccessGroup', 'EmployeeAccess']


class AccessSystem(models.Model):
    """A system people get access to (email, the accounting package, the ERP), and its owner, who approves access."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    name = models.TextField()
    description = models.TextField(blank=True, null=True)
    owner_user = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='+', blank=True, null=True)
    active = models.BooleanField(db_default=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'access_system'

    def __str__(self):
        return str(self.name)


class AccessSystemRole(models.Model):
    """A role inside a system (user, approver, administrator)."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    system = models.ForeignKey(AccessSystem, models.DO_NOTHING, related_name='+')
    name = models.TextField()
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'access_system_role'

    def __str__(self):
        return str(self.name)


class AccessGroup(models.Model):
    """Roles granted together (a new accountant gets email, the accounting package as user and the bank portal)."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    name = models.TextField()
    description = models.TextField(blank=True, null=True)
    role_ids = ArrayField(models.UUIDField(), db_default=[])
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'access_group'

    def __str__(self):
        return str(self.name)


class EmployeeAccess(models.Model):
    """One access change for one employee: give or remove a system (and role). It waits for the system's owner; what
    a person holds is their approved changes, the latest per system and role."""

    class Action(models.TextChoices):
        GRANT = 'grant', 'Give access'
        REVOKE = 'revoke', 'Remove access'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='+')
    system = models.ForeignKey(AccessSystem, models.DO_NOTHING, related_name='+')
    role = models.ForeignKey(AccessSystemRole, models.DO_NOTHING, related_name='+', blank=True, null=True)
    group = models.ForeignKey(AccessGroup, models.DO_NOTHING, related_name='+', blank=True, null=True)
    action = models.TextField(choices=Action)
    status = models.TextField(choices=Status, db_default='pending')
    reason = models.TextField(blank=True, null=True)
    requested_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='+', blank=True, null=True)
    decided_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='+', blank=True, null=True)
    decided_at = models.DateTimeField(blank=True, null=True)
    decision_note = models.TextField(blank=True, null=True)
    workflow_instance = models.ForeignKey('empora.WorkflowInstance', models.DO_NOTHING, related_name='+', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'employee_access'
