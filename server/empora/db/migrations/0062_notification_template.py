"""
The late check-in reminder (AT-14):

* notification_template: a company's own subject and message for an automatic notification (key 'late_check_in');
  no row means the default wording.
* reminder_batch: one row per company, kind and day a reminder batch went out, so the batch is sent once a day.

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.notification_template (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    key text NOT NULL,
    subject text NOT NULL,
    body text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    CONSTRAINT notification_template_pkey PRIMARY KEY (id),
    CONSTRAINT notification_template_key_key UNIQUE (company_id, key),
    CONSTRAINT notification_template_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT notification_template_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);

CREATE TABLE public.reminder_batch (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    local_date date NOT NULL,
    sent integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT reminder_batch_pkey PRIMARY KEY (id),
    CONSTRAINT reminder_batch_day_key UNIQUE (company_id, kind, local_date),
    CONSTRAINT reminder_batch_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id)
);
"""

REVERSE = r"""
DROP TABLE public.reminder_batch;
DROP TABLE public.notification_template;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0061_late_penalty_run'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='NotificationTemplate',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('key', models.TextField()),
                        ('subject', models.TextField()),
                        ('body', models.TextField()),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='notification_templates', to='empora.company')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'notification_template', 'unique_together': {('company', 'key')}},
                ),
                migrations.CreateModel(
                    name='ReminderBatch',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('kind', models.TextField()),
                        ('local_date', models.DateField()),
                        ('sent', models.IntegerField(db_default=0)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='reminder_batches', to='empora.company')),
                    ],
                    options={'db_table': 'reminder_batch', 'unique_together': {('company', 'kind', 'local_date')}},
                ),
            ],
        ),
    ]
