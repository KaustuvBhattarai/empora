"""HR data imports (empora.imports): an uploaded sheet kept as a job, one row per line of the sheet with its issues."""
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['ImportJob', 'ImportRow']


class ImportJob(models.Model):
    """One upload of one kind of import. Only one job per company and kind is open (uploaded, verified or submitted) at a
    time; it ends imported or cancelled. The sheet itself is not kept: its rows are (import_row), with PAN and bank
    account numbers encrypted."""

    class Kind(models.TextChoices):
        BASIC = 'basic', 'Employee basic info'
        ACCOUNTS = 'accounts', 'Employee account & codes'
        SELECTIVE = 'selective', 'Selective data import'
        PAY = 'pay', 'Pay information'
        TRANSFER_HISTORY = 'transfer_history', 'Transfer history'
        STATUS_HISTORY = 'status_history', 'Status change history'
        LEVEL_HISTORY = 'level_history', 'Level change history'
        GRADE_HISTORY = 'grade_history', 'Employee grade change'
        PAY_HISTORY = 'pay_history', 'Pay change history'
        FAMILY = 'family', 'Employee family'
        BRANCH = 'branch', 'Branch'
        DEPARTMENT = 'department', 'Department'
        JOB_TITLE = 'job_title', 'Job title'
        LEVEL = 'level', 'Level'
        ADDRESS = 'address', 'Employee address'

    class Status(models.TextChoices):
        UPLOADED = 'uploaded', 'Uploaded'
        VERIFIED = 'verified', 'Verified'
        SUBMITTED = 'submitted', 'Waiting for approval'
        IMPORTED = 'imported', 'Imported'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='import_jobs')
    kind = models.TextField(choices=Kind)
    status = models.TextField(choices=Status, db_default='verified')
    options = models.JSONField(db_default=models.Value({}, output_field=models.JSONField()))
    filename = models.TextField()
    file_bytes = models.IntegerField()
    file_sha256 = models.TextField()
    # File-level notes: columns of the sheet that were not imported, and the like.
    notes = models.JSONField(db_default=models.Value([], output_field=models.JSONField()))
    total = models.IntegerField(db_default=0)
    ok = models.IntegerField(db_default=0)
    unchanged = models.IntegerField(db_default=0)
    issues = models.IntegerField(db_default=0)
    applied = models.IntegerField(db_default=0)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='import_jobs_created', db_column='created_by',
                                   blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    submitted_at = models.DateTimeField(blank=True, null=True)
    decided_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='import_jobs_decided', db_column='decided_by',
                                   blank=True, null=True)
    applied_at = models.DateTimeField(blank=True, null=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'import_job'

    def __str__(self):
        return f'ImportJob {self.kind} {self.id}'


class ImportRow(models.Model):
    """A line of the sheet: what it said (data; secrets in secret_enc), what is wrong with it, what it changes."""

    class Status(models.TextChoices):
        OK = 'ok', 'Ready'
        ISSUE = 'issue', 'Issue'
        UNCHANGED = 'unchanged', 'No change'
        APPLIED = 'applied', 'Imported'
        SKIPPED = 'skipped', 'Not imported'

    id = models.BigAutoField(primary_key=True)
    job = models.ForeignKey(ImportJob, models.CASCADE, related_name='rows')
    row_no = models.IntegerField()
    status = models.TextField(choices=Status)
    data = models.JSONField(db_default=models.Value({}, output_field=models.JSONField()))
    secret_enc = models.BinaryField(blank=True, null=True)
    issues = models.JSONField(db_default=models.Value([], output_field=models.JSONField()))
    warnings = models.JSONField(db_default=models.Value([], output_field=models.JSONField()))
    changes = models.JSONField(db_default=models.Value([], output_field=models.JSONField()))
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='import_rows', blank=True, null=True)
    applied_at = models.DateTimeField(blank=True, null=True)

    company_scope = 'job__company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'import_row'
        unique_together = (('job', 'row_no'),)

    def __str__(self):
        return f'ImportRow {self.job_id}:{self.row_no}'
