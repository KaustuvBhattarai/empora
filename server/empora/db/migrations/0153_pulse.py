"""
Pulse surveys (EV-21, Rigo's Pulse Survey): a survey kind 'pulse' that HR creates and publishes, repeating weekly on
the company's pulse day (Pulse Survey Options; Monday unless HR changes it), with each rating question tagged by an
area. Nothing is created here: no pulse exists, so no one is asked anything, until HR publishes one.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.survey DROP CONSTRAINT survey_kind_check;
ALTER TABLE public.survey ADD CONSTRAINT survey_kind_check CHECK (kind IN ('survey', 'poll', 'pulse'));
ALTER TABLE public.survey_question ADD COLUMN area text
    CHECK (area IS NULL OR area IN ('happiness', 'satisfaction', 'wellness', 'manager', 'peers', 'recognition',
                                    'growth', 'alignment', 'feedback', 'ambassadorship'));
ALTER TABLE public.engage_setting ADD COLUMN pulse_weekday smallint NOT NULL DEFAULT 1 CHECK (pulse_weekday BETWEEN 1 AND 7);
CREATE INDEX survey_pulse ON public.survey (company_id, opens_on) WHERE kind = 'pulse';
"""

REVERSE = r"""
DROP INDEX public.survey_pulse;
ALTER TABLE public.engage_setting DROP COLUMN pulse_weekday;
ALTER TABLE public.survey_question DROP COLUMN area;
ALTER TABLE public.survey DROP CONSTRAINT survey_kind_check;
UPDATE public.survey SET kind = 'survey' WHERE kind = 'pulse';
ALTER TABLE public.survey ADD CONSTRAINT survey_kind_check CHECK (kind IN ('survey', 'poll'));
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0152_named_suggestions'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='survey', name='kind', field=models.TextField(
                    choices=[('survey', 'Survey'), ('poll', 'Poll'), ('pulse', 'Pulse')], db_default='survey')),
                migrations.AddField(model_name='surveyquestion', name='area', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='engagesetting', name='pulse_weekday', field=models.SmallIntegerField(db_default=1)),
            ],
        ),
    ]
