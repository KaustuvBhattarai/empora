"""
Vibes moderation (EV-22, Rigo's Appreciation Feeds › Pending Review): with "review custom kudos" on, kudos whose message
is not one of the company's preset messages wait as pending until HR publishes them. The setting starts off and every
existing kudos stays published, so nothing changes until HR switches it on.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.kudos ADD COLUMN status text NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'pending'));
ALTER TABLE public.kudos ADD COLUMN published_by uuid REFERENCES public.app_user(id);
ALTER TABLE public.kudos ADD COLUMN published_at timestamptz;
CREATE INDEX kudos_pending ON public.kudos (company_id, created_at) WHERE status = 'pending' AND deleted_at IS NULL;
ALTER TABLE public.engage_setting ADD COLUMN review_custom_kudos boolean NOT NULL DEFAULT false;
ALTER TABLE public.engage_setting ADD COLUMN kudos_presets text[] NOT NULL DEFAULT '{}';
"""

REVERSE = r"""
ALTER TABLE public.engage_setting DROP COLUMN kudos_presets;
ALTER TABLE public.engage_setting DROP COLUMN review_custom_kudos;
DROP INDEX public.kudos_pending;
ALTER TABLE public.kudos DROP COLUMN published_at;
ALTER TABLE public.kudos DROP COLUMN published_by;
ALTER TABLE public.kudos DROP COLUMN status;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0153_pulse'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='kudos', name='status', field=models.TextField(
                    choices=[('published', 'Published'), ('pending', 'Pending')], db_default='published')),
                migrations.AddField(model_name='kudos', name='published_by', field=models.ForeignKey(
                    blank=True, db_column='published_by', null=True, on_delete=models.DO_NOTHING, related_name='+',
                    to='empora.appuser')),
                migrations.AddField(model_name='kudos', name='published_at', field=models.DateTimeField(blank=True, null=True)),
                migrations.AddField(model_name='engagesetting', name='review_custom_kudos',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='engagesetting', name='kudos_presets',
                                    field=ArrayField(models.TextField(), db_default=[])),
            ],
        ),
    ]
