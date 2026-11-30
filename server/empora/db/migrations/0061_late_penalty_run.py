"""
The stored late penalty calculation (AT-3), for the Progressive and the Direct Cut-Off penalty policies as Rigo has
them:

* late_penalty_run: one per company and BS month: the policy it used, the last day it covers ("calculated till"), who
  calculated it and when, and when it was last sent to payroll.
* late_penalty_line: one per employee of a run: the late and early minutes of each day, the totals, grace and net
  minutes, the check-in and check-out penalty days, the Direct Cut-Off counts and days (breakdown), the days
  calculated, HR's edited total with its note, and the status (not sent, sent, reversed) with the late_penalty row
  that carries the sent days to payroll.

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.late_penalty_run (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    bs_year smallint NOT NULL,
    bs_month smallint NOT NULL,
    style text NOT NULL,
    rule jsonb DEFAULT '{}'::jsonb NOT NULL,
    calculated_till date NOT NULL,
    calculated_at timestamp with time zone DEFAULT now() NOT NULL,
    calculated_by uuid,
    sent_at timestamp with time zone,
    sent_by uuid,
    CONSTRAINT late_penalty_run_pkey PRIMARY KEY (id),
    CONSTRAINT late_penalty_run_month_key UNIQUE (company_id, bs_year, bs_month),
    CONSTRAINT late_penalty_run_style_check CHECK ((style = ANY (ARRAY['progressive'::text, 'cutoff'::text]))),
    CONSTRAINT late_penalty_run_month_check CHECK ((bs_month BETWEEN 1 AND 12)),
    CONSTRAINT late_penalty_run_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT late_penalty_run_calculated_by_fkey FOREIGN KEY (calculated_by) REFERENCES public.app_user(id),
    CONSTRAINT late_penalty_run_sent_by_fkey FOREIGN KEY (sent_by) REFERENCES public.app_user(id)
);

CREATE TABLE public.late_penalty_line (
    id uuid DEFAULT uuidv7() NOT NULL,
    run_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    day_minutes jsonb DEFAULT '[]'::jsonb NOT NULL,
    present_days numeric(5,2) DEFAULT 0 NOT NULL,
    worked_min integer DEFAULT 0 NOT NULL,
    expected_min integer DEFAULT 0 NOT NULL,
    total_late integer DEFAULT 0 NOT NULL,
    total_early integer DEFAULT 0 NOT NULL,
    grace_in integer DEFAULT 0 NOT NULL,
    grace_out integer DEFAULT 0 NOT NULL,
    net_late integer DEFAULT 0 NOT NULL,
    net_early integer DEFAULT 0 NOT NULL,
    in_days numeric(5,2) DEFAULT 0 NOT NULL,
    out_days numeric(5,2) DEFAULT 0 NOT NULL,
    breakdown jsonb DEFAULT '{}'::jsonb NOT NULL,
    calculated_days numeric(5,2) DEFAULT 0 NOT NULL,
    override_days numeric(5,2),
    override_note text,
    override_by uuid,
    override_at timestamp with time zone,
    status text DEFAULT 'not_sent'::text NOT NULL,
    late_penalty_id uuid,
    sent_at timestamp with time zone,
    sent_by uuid,
    CONSTRAINT late_penalty_line_pkey PRIMARY KEY (id),
    CONSTRAINT late_penalty_line_employee_key UNIQUE (run_id, employee_id),
    CONSTRAINT late_penalty_line_status_check CHECK ((status = ANY (ARRAY['not_sent'::text, 'sent'::text, 'reversed'::text]))),
    CONSTRAINT late_penalty_line_days_check CHECK ((calculated_days >= 0 AND (override_days IS NULL OR override_days >= 0))),
    CONSTRAINT late_penalty_line_override_note_check CHECK ((override_days IS NULL OR override_note IS NOT NULL)),
    CONSTRAINT late_penalty_line_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.late_penalty_run(id) ON DELETE CASCADE,
    CONSTRAINT late_penalty_line_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT late_penalty_line_late_penalty_id_fkey FOREIGN KEY (late_penalty_id) REFERENCES public.late_penalty(id),
    CONSTRAINT late_penalty_line_override_by_fkey FOREIGN KEY (override_by) REFERENCES public.app_user(id),
    CONSTRAINT late_penalty_line_sent_by_fkey FOREIGN KEY (sent_by) REFERENCES public.app_user(id)
);
CREATE INDEX late_penalty_line_employee_idx ON public.late_penalty_line USING btree (employee_id);
"""

REVERSE = r"""
DROP TABLE public.late_penalty_line;
DROP TABLE public.late_penalty_run;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0060_employee_attendance_rule'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='LatePenaltyRun',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('bs_year', models.SmallIntegerField()),
                        ('bs_month', models.SmallIntegerField()),
                        ('style', models.TextField(choices=[('progressive', 'Progressive Penalty Policy'), ('cutoff', 'Direct Cut-Off Penalty Policy')])),
                        ('rule', models.JSONField(db_default={})),
                        ('calculated_till', models.DateField()),
                        ('calculated_at', models.DateTimeField(db_default=NOW())),
                        ('sent_at', models.DateTimeField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=FK, related_name='late_penalty_runs', to='empora.company')),
                        ('calculated_by', models.ForeignKey(blank=True, db_column='calculated_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                        ('sent_by', models.ForeignKey(blank=True, db_column='sent_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'late_penalty_run', 'unique_together': {('company', 'bs_year', 'bs_month')}},
                ),
                migrations.CreateModel(
                    name='LatePenaltyLine',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('day_minutes', models.JSONField(db_default=[])),
                        ('present_days', models.DecimalField(db_default=0, decimal_places=2, max_digits=5)),
                        ('worked_min', models.IntegerField(db_default=0)),
                        ('expected_min', models.IntegerField(db_default=0)),
                        ('total_late', models.IntegerField(db_default=0)),
                        ('total_early', models.IntegerField(db_default=0)),
                        ('grace_in', models.IntegerField(db_default=0)),
                        ('grace_out', models.IntegerField(db_default=0)),
                        ('net_late', models.IntegerField(db_default=0)),
                        ('net_early', models.IntegerField(db_default=0)),
                        ('in_days', models.DecimalField(db_default=0, decimal_places=2, max_digits=5)),
                        ('out_days', models.DecimalField(db_default=0, decimal_places=2, max_digits=5)),
                        ('breakdown', models.JSONField(db_default={})),
                        ('calculated_days', models.DecimalField(db_default=0, decimal_places=2, max_digits=5)),
                        ('override_days', models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                        ('override_note', models.TextField(blank=True, null=True)),
                        ('override_at', models.DateTimeField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('not_sent', 'Not sent'), ('sent', 'Sent'), ('reversed', 'Reversed')], db_default='not_sent')),
                        ('sent_at', models.DateTimeField(blank=True, null=True)),
                        ('run', models.ForeignKey(on_delete=FK, related_name='lines', to='empora.latepenaltyrun')),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='late_penalty_lines', to='empora.employee')),
                        ('late_penalty', models.ForeignKey(blank=True, null=True, on_delete=FK, related_name='lines', to='empora.latepenalty')),
                        ('override_by', models.ForeignKey(blank=True, db_column='override_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                        ('sent_by', models.ForeignKey(blank=True, db_column='sent_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'late_penalty_line', 'unique_together': {('run', 'employee')}},
                ),
            ],
        ),
    ]
