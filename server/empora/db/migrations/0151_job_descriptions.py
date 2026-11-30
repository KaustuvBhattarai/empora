"""
Job descriptions, KSAs and additional responsibilities (CH-19, Rigo's Profile › Job Description and the KSAs screen):
- job_description: each designation's JDs by version; a published one is the current JD until a later one is
  published, then it is kept as an old JD. The single description each designation had becomes its first JD.
- KSA statements are competencies of the kind knowledge, skill or ability, in a group (perf_competency gains the kind
  'ability' and group_name).
- additional_responsibility: a duty given to one employee for a time, a draft until HR sends it to them.
"""
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.job_description (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    designation_id uuid NOT NULL REFERENCES public.designation(id) ON DELETE CASCADE,
    version integer NOT NULL CHECK (version > 0),
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 20000),
    published_on date,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (designation_id, version)
);
CREATE INDEX job_description_company ON public.job_description (company_id);
INSERT INTO public.job_description (company_id, designation_id, version, body, published_on)
SELECT company_id, id, 1, left(btrim(description), 20000), (created_at AT TIME ZONE 'Asia/Kathmandu')::date
  FROM public.designation WHERE coalesce(btrim(description), '') <> '';

CREATE TABLE public.additional_responsibility (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    job_description_id uuid REFERENCES public.job_description(id) ON DELETE SET NULL,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    body text CHECK (body IS NULL OR length(body) <= 20000),
    start_date date NOT NULL,
    end_date date CHECK (end_date IS NULL OR end_date >= start_date),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'sent')),
    sent_at timestamptz,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX additional_responsibility_employee ON public.additional_responsibility (employee_id, start_date);
CREATE INDEX additional_responsibility_company ON public.additional_responsibility (company_id);

ALTER TABLE public.perf_competency DROP CONSTRAINT perf_competency_kind_check;
ALTER TABLE public.perf_competency ADD CONSTRAINT perf_competency_kind_check
    CHECK (kind IN ('knowledge', 'skill', 'attitude', 'ability'));
ALTER TABLE public.perf_competency ADD COLUMN group_name text CHECK (group_name IS NULL OR length(group_name) <= 120);
"""

REVERSE = r"""
ALTER TABLE public.perf_competency DROP COLUMN group_name;
DELETE FROM public.perf_competency WHERE kind = 'ability';
ALTER TABLE public.perf_competency DROP CONSTRAINT perf_competency_kind_check;
ALTER TABLE public.perf_competency ADD CONSTRAINT perf_competency_kind_check CHECK (kind IN ('knowledge', 'skill', 'attitude'));
DROP TABLE public.additional_responsibility;
DROP TABLE public.job_description;
"""

KINDS = [('knowledge', 'Knowledge'), ('skill', 'Skill'), ('attitude', 'Attitude'), ('ability', 'Ability')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0150_donation_workflow'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='JobDescription',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('designation', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='job_descriptions',
                                                          to='empora.designation')),
                        ('version', models.IntegerField()),
                        ('body', models.TextField()),
                        ('published_on', models.DateField(blank=True, null=True)),
                        ('created_by', models.ForeignKey(blank=True, null=True, db_column='created_by', on_delete=models.DO_NOTHING,
                                                         related_name='+', to='empora.appuser')),
                        ('created_at', models.DateTimeField(db_default=Now())),
                        ('updated_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'job_description', 'unique_together': {('designation', 'version')}},
                ),
                migrations.CreateModel(
                    name='AdditionalResponsibility',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='additional_responsibilities',
                                                       to='empora.employee')),
                        ('job_description', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING, related_name='+',
                                                              to='empora.jobdescription')),
                        ('title', models.TextField()),
                        ('body', models.TextField(blank=True, null=True)),
                        ('start_date', models.DateField()),
                        ('end_date', models.DateField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('draft', 'Draft'), ('sent', 'Sent')], db_default='draft')),
                        ('sent_at', models.DateTimeField(blank=True, null=True)),
                        ('created_by', models.ForeignKey(blank=True, null=True, db_column='created_by', on_delete=models.DO_NOTHING,
                                                         related_name='+', to='empora.appuser')),
                        ('created_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'additional_responsibility'},
                ),
                migrations.AlterField(model_name='perfcompetency', name='kind', field=models.TextField(choices=KINDS)),
                migrations.AddField(model_name='perfcompetency', name='group_name', field=models.TextField(blank=True, null=True)),
            ],
        ),
    ]
