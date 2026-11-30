"""
Access authority (CH-15), as RigoHR's Profile › Access Authority has it: a named colleague who may file requests for an
employee.

* employee_proxy: the employee, the colleague (proxy_employee_id), what they may file (scopes: leave, attendance,
  overtime), the dates it holds (valid; no overlapping live rows for the same pair), who added it and when. Removing a
  proxy marks the row removed (removed_at, removed_by): access stops at once, and the row stays, so a request the proxy
  filed is still never put to them to decide.

Add-only. Reversible: going back drops the table.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.contrib.postgres.fields import ArrayField, DateRangeField
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.employee_proxy (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    proxy_employee_id uuid NOT NULL,
    scopes text[] DEFAULT '{leave,attendance,overtime}'::text[] NOT NULL,
    valid daterange NOT NULL,
    added_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    removed_at timestamp with time zone,
    removed_by uuid,
    CONSTRAINT employee_proxy_pkey PRIMARY KEY (id),
    CONSTRAINT employee_proxy_not_self CHECK (employee_id <> proxy_employee_id),
    CONSTRAINT employee_proxy_not_empty CHECK (NOT isempty(valid)),
    CONSTRAINT employee_proxy_scopes_check CHECK (scopes <@ ARRAY['leave'::text, 'attendance'::text, 'overtime'::text]
        AND cardinality(scopes) > 0),
    CONSTRAINT employee_proxy_no_overlap EXCLUDE USING gist (employee_id WITH =, proxy_employee_id WITH =, valid WITH &&)
        WHERE (removed_at IS NULL),
    CONSTRAINT employee_proxy_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT employee_proxy_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_proxy_proxy_employee_id_fkey FOREIGN KEY (proxy_employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_proxy_added_by_fkey FOREIGN KEY (added_by) REFERENCES public.app_user(id),
    CONSTRAINT employee_proxy_removed_by_fkey FOREIGN KEY (removed_by) REFERENCES public.app_user(id)
);
CREATE INDEX employee_proxy_proxy_idx ON public.employee_proxy (proxy_employee_id);
CREATE INDEX employee_proxy_employee_idx ON public.employee_proxy (employee_id);
"""

REVERSE = r"""
DROP TABLE public.employee_proxy;
"""


def _fk(to, related_name, **kw):
    return models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name=related_name, to=to, **kw)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0056_remote_flexi'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EmployeeProxy',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('scopes', ArrayField(base_field=models.TextField(choices=[('leave', 'Leave'), ('attendance', 'Attendance'),
                                                                                   ('overtime', 'Overtime')]),
                                              db_default=['leave', 'attendance', 'overtime'])),
                        ('valid', DateRangeField()),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', _fk('empora.company', 'employee_proxies')),
                        ('employee', _fk('empora.employee', 'proxies')),
                        ('proxy_employee', _fk('empora.employee', 'proxy_for')),
                        ('added_by', _fk('empora.appuser', 'employee_proxies_added', blank=True, db_column='added_by', null=True)),
                        ('removed_at', models.DateTimeField(blank=True, null=True)),
                        ('removed_by', _fk('empora.appuser', 'employee_proxies_removed', blank=True, db_column='removed_by', null=True)),
                    ],
                    options={'db_table': 'employee_proxy'},
                ),
            ],
        ),
    ]
