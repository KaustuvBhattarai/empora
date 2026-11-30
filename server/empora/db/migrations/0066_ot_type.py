"""
Overtime types (AT-17), as Rigo's Overtime Types: ot_type (code, name, the multiplier of the hourly wage it pays at,
the earning it posts to, active or archived), and on ot_request the type, the start and end time, and `assigned` (HR
assigned it, approved without the chain; Rigo's "Admin").

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.ot_type (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    multiplier numeric(4,2) NOT NULL,
    component_code text NOT NULL,
    active boolean DEFAULT true NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ot_type_pkey PRIMARY KEY (id),
    CONSTRAINT ot_type_company_code_key UNIQUE (company_id, code),
    CONSTRAINT ot_type_code_check CHECK ((code ~ '^[A-Z][A-Z0-9_]{0,29}$')),
    CONSTRAINT ot_type_name_check CHECK ((length(btrim(name)) BETWEEN 1 AND 80)),
    CONSTRAINT ot_type_multiplier_check CHECK ((multiplier >= 1.5 AND multiplier <= 5)),
    CONSTRAINT ot_type_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT ot_type_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
ALTER TABLE public.ot_request
    ADD COLUMN ot_type_id uuid,
    ADD COLUMN start_time time without time zone,
    ADD COLUMN end_time time without time zone,
    ADD COLUMN assigned boolean DEFAULT false NOT NULL,
    ADD CONSTRAINT ot_request_ot_type_id_fkey FOREIGN KEY (ot_type_id) REFERENCES public.ot_type(id),
    ADD CONSTRAINT ot_request_times_check CHECK (((start_time IS NULL) = (end_time IS NULL)));
CREATE INDEX ot_request_ot_type_id_idx ON public.ot_request USING btree (ot_type_id) WHERE (ot_type_id IS NOT NULL);
"""

REVERSE = r"""
ALTER TABLE public.ot_request DROP COLUMN assigned, DROP COLUMN end_time, DROP COLUMN start_time, DROP COLUMN ot_type_id;
DROP TABLE public.ot_type;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0065_penalty_period'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='OtType',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('multiplier', models.DecimalField(decimal_places=2, max_digits=4)),
                        ('component_code', models.TextField()),
                        ('active', models.BooleanField(db_default=True)),
                        ('sort_order', models.IntegerField(db_default=0)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='ot_types', to='empora.company')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'ot_type', 'unique_together': {('company', 'code')}},
                ),
                migrations.AddField(model_name='otrequest', name='ot_type',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=FK, related_name='requests', to='empora.ottype')),
                migrations.AddField(model_name='otrequest', name='start_time', field=models.TimeField(blank=True, null=True)),
                migrations.AddField(model_name='otrequest', name='end_time', field=models.TimeField(blank=True, null=True)),
                migrations.AddField(model_name='otrequest', name='assigned', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
