"""
Office time versions, shift type, default shift and archive (AT-12, B5), as RigoHR's Office Time and Office Shifts have
them:

* shift_version: a shift's hours and rules from a date ("Starting from"): start and end, break, grace, the clock-in and
  clock-out windows, the half-day and absent thresholds, pairing, rounding and the half-day leave cut-off. A day is
  measured with the version valid on it (attendance/repo.py), so new hours from the 15th leave the 1st to the 14th as
  they were. Versions of one shift never overlap. A shift without versions (every shift before this migration, until
  its hours first change) is measured with its own columns, which then hold its only hours; the first change keeps
  those as the version up to the day before. The shift row's columns always mirror the version in force today.
* shift.kind: RigoHR's shift type, Regular (same day), Overnight (ends the next day) or Flexi. Existing shifts that end
  at or before their start are Overnight.
* shift.is_default: RigoHR's "Default Shift", given to a new employee who is created without a shift; one per company.
* shift.archived_at: an archived shift is hidden from pickers and cannot be assigned, and stays on the days it measured.
* shift.break_start / break_end: the optional break times (RigoHR "Regular break"); break_minutes stays the deduction.

Add-only, no day changes: every existing day keeps its inputs hash. Reversible: going back drops the table and columns.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.contrib.postgres.fields import DateRangeField
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.shift ADD COLUMN kind text DEFAULT 'regular'::text NOT NULL;
UPDATE public.shift SET kind = 'overnight' WHERE end_time <= start_time;
ALTER TABLE public.shift ADD CONSTRAINT shift_kind_check CHECK (kind = ANY (ARRAY['regular'::text, 'overnight'::text, 'flexi'::text]));
ALTER TABLE public.shift ADD COLUMN is_default boolean DEFAULT false NOT NULL;
CREATE UNIQUE INDEX shift_one_default ON public.shift USING btree (company_id) WHERE is_default;
ALTER TABLE public.shift ADD COLUMN archived_at timestamp with time zone;
ALTER TABLE public.shift ADD COLUMN break_start time;
ALTER TABLE public.shift ADD COLUMN break_end time;
ALTER TABLE public.shift ADD CONSTRAINT shift_default_not_archived CHECK (NOT (is_default AND archived_at IS NOT NULL));

CREATE TABLE public.shift_version (
    id uuid DEFAULT uuidv7() NOT NULL,
    shift_id uuid NOT NULL,
    valid daterange NOT NULL,
    start_time time NOT NULL,
    end_time time NOT NULL,
    break_start time,
    break_end time,
    break_minutes smallint NOT NULL,
    grace_in_min smallint NOT NULL,
    grace_out_min smallint NOT NULL,
    early_in_window_min smallint NOT NULL,
    late_out_window_min smallint NOT NULL,
    half_day_threshold_min smallint NOT NULL,
    absent_threshold_min smallint NOT NULL,
    pairing_mode text NOT NULL,
    rounding_min smallint NOT NULL,
    rounding_direction text NOT NULL,
    half_day_cutoff time,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid,
    CONSTRAINT shift_version_pkey PRIMARY KEY (id),
    CONSTRAINT shift_version_not_empty CHECK (NOT isempty(valid)),
    CONSTRAINT shift_version_pairing_mode_check
        CHECK (pairing_mode = ANY (ARRAY['alternating'::text, 'strict_log_type'::text, 'first_last'::text])),
    CONSTRAINT shift_version_rounding_direction_check
        CHECK (rounding_direction = ANY (ARRAY['nearest'::text, 'down'::text, 'up'::text])),
    CONSTRAINT shift_version_no_overlap EXCLUDE USING gist (shift_id WITH =, valid WITH &&),
    CONSTRAINT shift_version_shift_id_fkey FOREIGN KEY (shift_id) REFERENCES public.shift(id) ON DELETE CASCADE,
    CONSTRAINT shift_version_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
"""

REVERSE = r"""
DROP TABLE public.shift_version;
ALTER TABLE public.shift DROP CONSTRAINT shift_default_not_archived;
ALTER TABLE public.shift DROP COLUMN break_end;
ALTER TABLE public.shift DROP COLUMN break_start;
ALTER TABLE public.shift DROP COLUMN archived_at;
DROP INDEX public.shift_one_default;
ALTER TABLE public.shift DROP COLUMN is_default;
ALTER TABLE public.shift DROP CONSTRAINT shift_kind_check;
ALTER TABLE public.shift DROP COLUMN kind;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0050_shift_half_day_cutoff'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='shift', name='kind', field=models.TextField(
                    choices=[('regular', 'Regular'), ('overnight', 'Overnight'), ('flexi', 'Flexi')], db_default='regular')),
                migrations.AddField(model_name='shift', name='is_default', field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='shift', name='archived_at', field=models.DateTimeField(blank=True, null=True)),
                migrations.AddField(model_name='shift', name='break_start', field=models.TimeField(blank=True, null=True)),
                migrations.AddField(model_name='shift', name='break_end', field=models.TimeField(blank=True, null=True)),
                migrations.CreateModel(
                    name='ShiftVersion',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('valid', DateRangeField()),
                        ('start_time', models.TimeField()),
                        ('end_time', models.TimeField()),
                        ('break_start', models.TimeField(blank=True, null=True)),
                        ('break_end', models.TimeField(blank=True, null=True)),
                        ('break_minutes', models.SmallIntegerField()),
                        ('grace_in_min', models.SmallIntegerField()),
                        ('grace_out_min', models.SmallIntegerField()),
                        ('early_in_window_min', models.SmallIntegerField()),
                        ('late_out_window_min', models.SmallIntegerField()),
                        ('half_day_threshold_min', models.SmallIntegerField()),
                        ('absent_threshold_min', models.SmallIntegerField()),
                        ('pairing_mode', models.TextField(choices=[('alternating', 'Alternating'), ('strict_log_type', 'Strict log type'), ('first_last', 'First last')])),
                        ('rounding_min', models.SmallIntegerField()),
                        ('rounding_direction', models.TextField(choices=[('nearest', 'Nearest'), ('down', 'Down'), ('up', 'Up')])),
                        ('half_day_cutoff', models.TimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('shift', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='versions', to='empora.shift')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='shift_versions_as_created_by', to='empora.appuser')),
                    ],
                    options={
                        'db_table': 'shift_version',
                    },
                ),
            ],
        ),
    ]
