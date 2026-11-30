"""
Attendance history import: attendance_import_batch (one row per file loaded) and imported_attendance_day (one row per
employee and past date: RigoHR's day code and its shares of the day). Add-only and reversible; no existing data changes.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.attendance_import_batch (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    filename text,
    reason text NOT NULL,
    people integer NOT NULL,
    days integer NOT NULL,
    replaced integer DEFAULT 0 NOT NULL,
    date_from date NOT NULL,
    date_to date NOT NULL,
    imported_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT attendance_import_batch_pkey PRIMARY KEY (id),
    CONSTRAINT attendance_import_batch_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT attendance_import_batch_imported_by_fkey FOREIGN KEY (imported_by) REFERENCES public.app_user(id)
);
CREATE INDEX attendance_import_batch_company_idx ON public.attendance_import_batch (company_id, created_at DESC);
CREATE TABLE public.imported_attendance_day (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    local_date date NOT NULL,
    code text NOT NULL,
    present numeric(4,3) DEFAULT 0 NOT NULL,
    leave numeric(4,3) DEFAULT 0 NOT NULL,
    absent numeric(4,3) DEFAULT 0 NOT NULL,
    upl numeric(4,3) DEFAULT 0 NOT NULL,
    travel numeric(4,3) DEFAULT 0 NOT NULL,
    batch_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT imported_attendance_day_pkey PRIMARY KEY (id),
    CONSTRAINT imported_attendance_day_key UNIQUE (employee_id, local_date),
    CONSTRAINT imported_attendance_day_shares_check CHECK (
        present >= 0 AND leave >= 0 AND absent >= 0 AND upl >= 0 AND travel >= 0
        AND present + leave + absent + upl + travel <= 1),
    CONSTRAINT imported_attendance_day_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT imported_attendance_day_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES public.attendance_import_batch(id)
);
CREATE INDEX imported_attendance_day_date_idx ON public.imported_attendance_day (local_date);
"""

REVERSE = r"""
DROP TABLE public.imported_attendance_day;
DROP TABLE public.attendance_import_batch;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING


def _share():
    return models.DecimalField(db_default=0, decimal_places=3, max_digits=4)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='AttendanceImportBatch',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('filename', models.TextField(blank=True, null=True)),
                        ('reason', models.TextField()),
                        ('people', models.IntegerField()),
                        ('days', models.IntegerField()),
                        ('replaced', models.IntegerField(db_default=0)),
                        ('date_from', models.DateField()),
                        ('date_to', models.DateField()),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='attendance_import_batches', to='empora.company')),
                        ('imported_by', models.ForeignKey(blank=True, db_column='imported_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'attendance_import_batch'},
                ),
                migrations.CreateModel(
                    name='ImportedAttendanceDay',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('local_date', models.DateField()),
                        ('code', models.TextField()),
                        ('present', _share()),
                        ('leave', _share()),
                        ('absent', _share()),
                        ('upl', _share()),
                        ('travel', _share()),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('batch', models.ForeignKey(on_delete=FK, related_name='imported_days', to='empora.attendanceimportbatch')),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='imported_attendance_days', to='empora.employee')),
                    ],
                    options={'db_table': 'imported_attendance_day', 'unique_together': {('employee', 'local_date')}},
                ),
            ],
        ),
    ]
