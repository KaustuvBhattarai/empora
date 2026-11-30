"""
Remote-area postings (docs/rigo-parity/09-payroll-reports.md PR-23; Rigo's Remote Area Employees): each stint an
employee works in a remote area, dated, with its class (A to E) and where it is (a branch, or the province, district
and local body). Stints of one employee never overlap. The tax deduction is worked out from them by fiscal year
(empora/payroll/remote_area.py); an employee with no posting keeps the class on their profile.

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.remote_area_posting (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    from_date date NOT NULL,
    to_date date,
    area_class text NOT NULL,
    branch_id uuid,
    province text,
    district text,
    local_body text,
    note text,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT remote_area_posting_pkey PRIMARY KEY (id),
    CONSTRAINT remote_area_posting_class_check CHECK ((area_class = ANY (ARRAY['A'::text, 'B'::text, 'C'::text, 'D'::text, 'E'::text]))),
    CONSTRAINT remote_area_posting_dates_check CHECK (((to_date IS NULL) OR (to_date >= from_date))),
    CONSTRAINT remote_area_posting_no_overlap EXCLUDE USING gist (employee_id WITH =, daterange(from_date, to_date, '[]'::text) WITH &&),
    CONSTRAINT remote_area_posting_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT remote_area_posting_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT remote_area_posting_branch_id_fkey FOREIGN KEY (branch_id) REFERENCES public.branch(id),
    CONSTRAINT remote_area_posting_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX remote_area_posting_company_idx ON public.remote_area_posting USING btree (company_id, from_date);
"""

REVERSE = """
DROP TABLE public.remote_area_posting;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0123_bank_file_history'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='RemoteAreaPosting',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('from_date', models.DateField()),
                        ('to_date', models.DateField(blank=True, null=True)),
                        ('area_class', models.TextField(choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D'), ('E', 'E')])),
                        ('province', models.TextField(blank=True, null=True)),
                        ('district', models.TextField(blank=True, null=True)),
                        ('local_body', models.TextField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='remote_area_postings', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='remote_area_postings', to='empora.employee')),
                        ('branch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='remote_area_postings', to='empora.branch')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='remote_area_postings_created', to='empora.appuser')),
                    ],
                    options={
                        'db_table': 'remote_area_posting',
                    },
                ),
            ],
        ),
    ]
