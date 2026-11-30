"""Attendance history import tables (attendance_tools/history_import.py)."""
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet


class AttendanceImportBatch(models.Model):
    """One run of the attendance history import: who loaded which file and what it wrote. The days it wrote carry its id."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('Company', models.DO_NOTHING, related_name='attendance_import_batches')
    filename = models.TextField(blank=True, null=True)
    reason = models.TextField()
    people = models.IntegerField()
    days = models.IntegerField()
    replaced = models.IntegerField(db_default=0)
    date_from = models.DateField()
    date_to = models.DateField()
    imported_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='+', db_column='imported_by',
                                    blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'attendance_import_batch'

    def __str__(self):
        return f'AttendanceImportBatch {self.id}'


class ImportedAttendanceDay(models.Model):
    """A past day's attendance result loaded from another system (RigoHR's day code): the code as given and its shares
    of the day. It is a result, not an input: no punch, penalty, deduction, leave posting, approval or notification comes
    from it, and payroll never reads it (the dates of a calculated or locked period are refused)."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    employee = models.ForeignKey('Employee', models.DO_NOTHING, related_name='imported_attendance_days')
    local_date = models.DateField()
    code = models.TextField()
    present = models.DecimalField(max_digits=4, decimal_places=3, db_default=0)
    leave = models.DecimalField(max_digits=4, decimal_places=3, db_default=0)
    absent = models.DecimalField(max_digits=4, decimal_places=3, db_default=0)
    upl = models.DecimalField(max_digits=4, decimal_places=3, db_default=0)
    travel = models.DecimalField(max_digits=4, decimal_places=3, db_default=0)
    batch = models.ForeignKey(AttendanceImportBatch, models.DO_NOTHING, related_name='imported_days')
    created_at = models.DateTimeField(db_default=Now())

    company_scope = 'employee__company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'imported_attendance_day'
        unique_together = (('employee', 'local_date'),)

    def __str__(self):
        return f'ImportedAttendanceDay {self.employee_id} {self.local_date} {self.code}'
