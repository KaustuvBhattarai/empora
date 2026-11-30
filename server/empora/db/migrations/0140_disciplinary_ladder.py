"""
The disciplinary ladder (CH-18), RigoHR's Disciplinary Action and Disciplinary Stages, kept beside the Labour Act flow
(show-cause notice, reply, decision).

- disciplinary_case gains title, reported_by (an employee), notify_to (employees told the case was opened), file_id
  and ladder: the step the case is at (open, counselling, verbal, written, action, closed; RigoHR's tabs).
- disciplinary_step: each step of the ladder: counselling (date, by, note), verbal warning (date, in presence of,
  note), written warning (its level, date, delivered by e-mail or in person, note, file), action (a stage of the action
  list, action date, effective from and until, authorised by, note, file) and close (date, note). Notes are encrypted
  like the case's other texts.
- disciplinary_stage.effect gains stop_promotion and grade_stop: dated blocks that career events check before a
  promotion or a grade change. Every company that has stages gets "Stop promotions" and "Grade stop".
Reverse: the two stages are removed (with their steps) and the columns dropped.
"""
import django.db.models.deletion
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.disciplinary_stage
    DROP CONSTRAINT disciplinary_stage_effect_check,
    ADD CONSTRAINT disciplinary_stage_effect_check CHECK ((effect = ANY (ARRAY['none'::text, 'suspension'::text, 'termination'::text, 'stop_promotion'::text, 'grade_stop'::text])));
INSERT INTO public.disciplinary_stage (company_id, code, name, severity, effect, letter_template_code, sort)
SELECT c.company_id, s.code, s.name, s.severity, s.effect, 'warning', c.top + s.n
FROM (SELECT company_id, max(sort) AS top FROM public.disciplinary_stage GROUP BY company_id) c
CROSS JOIN (VALUES ('stop_promotion', 'Stop promotions', 4, 'stop_promotion', 1),
                   ('grade_stop', 'Grade stop', 4, 'grade_stop', 2)) AS s(code, name, severity, effect, n)
ON CONFLICT (company_id, code) DO NOTHING;
ALTER TABLE public.disciplinary_case
    ADD COLUMN title text,
    ADD COLUMN reported_by uuid REFERENCES public.employee(id),
    ADD COLUMN notify_to uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    ADD COLUMN file_id uuid REFERENCES public.stored_file(id),
    ADD COLUMN ladder text DEFAULT 'open'::text NOT NULL,
    ADD CONSTRAINT disciplinary_case_ladder_check CHECK ((ladder = ANY (ARRAY['open'::text, 'counselling'::text, 'verbal'::text, 'written'::text, 'action'::text, 'closed'::text])));
UPDATE public.disciplinary_case SET ladder = 'closed' WHERE status IN ('decided', 'withdrawn');
CREATE TABLE public.disciplinary_step (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    case_id uuid NOT NULL REFERENCES public.disciplinary_case(id) ON DELETE CASCADE,
    kind text NOT NULL,
    level smallint,
    stage_id uuid REFERENCES public.disciplinary_stage(id),
    step_date date NOT NULL,
    effective_from date,
    effective_to date,
    by_text text,
    delivery text,
    note_enc bytea,
    file_id uuid REFERENCES public.stored_file(id),
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT disciplinary_step_kind_check CHECK ((kind = ANY (ARRAY['counselling'::text, 'verbal'::text, 'written'::text, 'action'::text, 'close'::text]))),
    CONSTRAINT disciplinary_step_delivery_check CHECK (((delivery IS NULL) OR (delivery = ANY (ARRAY['email'::text, 'in_person'::text])))),
    CONSTRAINT disciplinary_step_level_check CHECK (((level IS NULL) OR ((level >= 1) AND (level <= 9)))),
    CONSTRAINT disciplinary_step_dates_check CHECK (((effective_to IS NULL) OR (effective_from IS NULL) OR (effective_to >= effective_from)))
);
CREATE INDEX disciplinary_step_case_idx ON public.disciplinary_step USING btree (case_id, step_date);
CREATE INDEX disciplinary_step_blocks_idx ON public.disciplinary_step USING btree (company_id, stage_id) WHERE (kind = 'action'::text);
"""

REVERSE = """
DROP TABLE public.disciplinary_step;
ALTER TABLE public.disciplinary_case
    DROP CONSTRAINT disciplinary_case_ladder_check,
    DROP COLUMN ladder,
    DROP COLUMN file_id,
    DROP COLUMN notify_to,
    DROP COLUMN reported_by,
    DROP COLUMN title;
UPDATE public.disciplinary_case SET stage_id = NULL
    WHERE stage_id IN (SELECT id FROM public.disciplinary_stage WHERE effect IN ('stop_promotion', 'grade_stop'));
DELETE FROM public.disciplinary_stage WHERE effect IN ('stop_promotion', 'grade_stop');
ALTER TABLE public.disciplinary_stage
    DROP CONSTRAINT disciplinary_stage_effect_check,
    ADD CONSTRAINT disciplinary_stage_effect_check CHECK ((effect = ANY (ARRAY['none'::text, 'suspension'::text, 'termination'::text])));
"""

EFFECTS = [('none', 'None'), ('suspension', 'Suspension'), ('termination', 'Termination'), ('stop_promotion', 'Stop promotions'),
           ('grade_stop', 'Grade stop')]
LADDER = [('open', 'Open'), ('counselling', 'Counselling'), ('verbal', 'Verbal'), ('written', 'Written'), ('action', 'Action'),
          ('closed', 'Closed')]
STEP_KINDS = [('counselling', 'Counselling'), ('verbal', 'Verbal warning'), ('written', 'Written warning'),
              ('action', 'Take action'), ('close', 'Close')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0139_temp_assignment_parity'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField('disciplinarystage', 'effect', models.TextField(choices=EFFECTS, db_default='none')),
                migrations.AddField('disciplinarycase', 'title', models.TextField(blank=True, null=True)),
                migrations.AddField('disciplinarycase', 'reported_by', models.ForeignKey(
                    blank=True, db_column='reported_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='disciplinary_cases_reported', to='empora.employee')),
                migrations.AddField('disciplinarycase', 'notify_to', ArrayField(models.UUIDField(), db_default=[])),
                migrations.AddField('disciplinarycase', 'file', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='disciplinary_cases', to='empora.storedfile')),
                migrations.AddField('disciplinarycase', 'ladder', models.TextField(choices=LADDER, db_default='open')),
                migrations.CreateModel(
                    name='DisciplinaryStep',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('kind', models.TextField(choices=STEP_KINDS)),
                        ('level', models.SmallIntegerField(blank=True, null=True)),
                        ('step_date', models.DateField()),
                        ('effective_from', models.DateField(blank=True, null=True)),
                        ('effective_to', models.DateField(blank=True, null=True)),
                        ('by_text', models.TextField(blank=True, null=True)),
                        ('delivery', models.TextField(blank=True, choices=[('email', 'E-mail'), ('in_person', 'In person')], null=True)),
                        ('note_enc', models.BinaryField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING,
                                                      related_name='disciplinary_steps', to='empora.company')),
                        ('case', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='steps',
                                                   to='empora.disciplinarycase')),
                        ('stage', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                    related_name='steps', to='empora.disciplinarystage')),
                        ('file', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                   related_name='disciplinary_steps', to='empora.storedfile')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING,
                                                         related_name='disciplinary_steps', to='empora.appuser')),
                    ],
                    options={'db_table': 'disciplinary_step'},
                ),
            ],
        ),
    ]
