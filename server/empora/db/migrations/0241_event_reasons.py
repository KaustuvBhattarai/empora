"""
Events and reasons catalogue (AD-13; Rigo's Events and Event Reasons):

* career_event_type: per company and career event kind, the category, the label, whether the event shows on the
  employee's own timeline and whether it can be recorded. Rows are created the first time a company opens the catalogue.
* career_event_reason: the reasons HR can pick for one kind. The text is copied onto the event when it is recorded.

Add-only and reversible. Nothing is written for existing companies.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.career_event_type (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    category text NOT NULL,
    label text NOT NULL,
    show_in_history boolean DEFAULT true NOT NULL,
    active boolean DEFAULT true NOT NULL,
    CONSTRAINT career_event_type_pkey PRIMARY KEY (id),
    CONSTRAINT career_event_type_company_kind_key UNIQUE (company_id, kind),
    CONSTRAINT career_event_type_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id)
);
CREATE TABLE public.career_event_reason (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    text text NOT NULL,
    sort_order smallint DEFAULT 0 NOT NULL,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT career_event_reason_pkey PRIMARY KEY (id),
    CONSTRAINT career_event_reason_text_check CHECK ((length(btrim(text)) > 0)),
    CONSTRAINT career_event_reason_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id)
);
CREATE UNIQUE INDEX career_event_reason_unique ON public.career_event_reason USING btree (company_id, kind, lower(btrim(text)));
"""

REVERSE = """
DROP TABLE public.career_event_reason;
DROP TABLE public.career_event_type;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0240_branch_check_in'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='CareerEventType',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('kind', models.TextField()),
                        ('category', models.TextField()),
                        ('label', models.TextField()),
                        ('show_in_history', models.BooleanField(db_default=True)),
                        ('active', models.BooleanField(db_default=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='career_event_types', to='empora.company')),
                    ],
                    options={'db_table': 'career_event_type', 'unique_together': {('company', 'kind')}},
                ),
                migrations.CreateModel(
                    name='CareerEventReason',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('kind', models.TextField()),
                        ('text', models.TextField()),
                        ('sort_order', models.SmallIntegerField(db_default=0)),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='career_event_reasons', to='empora.company')),
                    ],
                    options={'db_table': 'career_event_reason'},
                ),
            ],
        ),
    ]
