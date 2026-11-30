"""Company administration: custom roles (docs/rigo-parity/10-admin.md AD-10) and the request context of audit rows
(AD-8, the change log).

Foreign keys use DO_NOTHING: the database enforces ON DELETE (cascade, set null or restrict) itself.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['CompanyRole', 'CompanyRoleMember', 'AuditContext']


class CompanyRole(models.Model):
    """A role a company defines from the rights catalogue (empora.core.rights). Disabled instead of deleted: a disabled
    role gives nothing and cannot be given."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        DISABLED = 'disabled', 'Disabled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    name = models.TextField()
    description = models.TextField(blank=True, null=True)
    rights = ArrayField(models.TextField(), db_default=[])
    status = models.TextField(choices=Status, db_default='active')
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, db_column='created_by', related_name='+',
                                   blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'company_role'

    def __str__(self):
        return str(self.name)


class CompanyRoleMember(models.Model):
    """A person holds a custom role in the role's company (a home account or a member of the company). The database
    ties the row's company to the role's, so a role of one company can never be held in another."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+')
    role = models.ForeignKey(CompanyRole, models.DO_NOTHING, related_name='members')
    user = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='+')
    assigned_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, db_column='assigned_by', related_name='+',
                                    blank=True, null=True)
    assigned_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'company_role_member'
        unique_together = (('role', 'user'),)

    def __str__(self):
        return f'{self.user_id} holds {self.role_id}'


class AuditContext(models.Model):
    """Where an audit row was written from: the active company, the client address and device of the request
    (empora.core.audit_context). Written with the row, in the same transaction; read and added only, never changed."""

    class Channel(models.TextChoices):
        WEB = 'web', 'Web'
        MOBILE = 'mobile', 'Mobile'
        API = 'api', 'API'
        WORKER = 'worker', 'Worker'

    # No database foreign key: the audit log's TRUNCATE guards and chain tools stay exactly as they are.
    audit = models.OneToOneField('empora.AuditLog', models.DO_NOTHING, primary_key=True, db_column='audit_id',
                                 related_name='context', db_constraint=False)
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='+', blank=True, null=True)
    ip = models.TextField(blank=True, null=True)
    user_agent = models.TextField(blank=True, null=True)
    channel = models.TextField(choices=Channel)

    class Meta:
        db_table = 'audit_context'

    def __str__(self):
        return f'context of audit {self.audit_id}'
