"""
Job architecture (docs/rigo-parity/10-admin.md AD-11, Rigo's Organization Structure: Job Levels, Job Titles, Job Family):
- job_level.job_type: Rigo's Clerical / Non-Clerical (blank until set). Levels keep their code, name and rank (0082);
  ranks may repeat, as in Rigo.
- job_family: the company's job families (name, optional code), switched off rather than removed.
- designation (Rigo's job title) gets sort_order, job_family_id and category (Administration or Technical), all blank.
- designation_level: the levels a job title is open to (one title may sit on several levels, as in Rigo).

Add-only: every new column is empty and no row is written, so no company's data or settings change.
"""
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
ALTER TABLE public.job_level ADD COLUMN job_type text
    CONSTRAINT job_level_job_type_check CHECK (job_type IS NULL OR job_type IN ('clerical', 'non_clerical'));

CREATE TABLE public.job_family (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id) ON DELETE CASCADE,
    code text,
    name_en text NOT NULL,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT job_family_code_check CHECK (code IS NULL OR (length(code) >= 1 AND length(code) <= 20)),
    CONSTRAINT job_family_name_en_check CHECK (length(btrim(name_en)) >= 1 AND length(name_en) <= 120)
);
CREATE UNIQUE INDEX job_family_company_name_idx ON public.job_family (company_id, lower(btrim(name_en)));
CREATE UNIQUE INDEX job_family_company_code_idx ON public.job_family (company_id, code) WHERE code IS NOT NULL;

ALTER TABLE public.designation
    ADD COLUMN sort_order integer CONSTRAINT designation_sort_order_check CHECK (sort_order IS NULL OR (sort_order >= 0 AND sort_order <= 9999)),
    ADD COLUMN job_family_id uuid CONSTRAINT designation_job_family_id_fkey REFERENCES public.job_family(id) ON DELETE SET NULL,
    ADD COLUMN category text CONSTRAINT designation_category_check CHECK (category IS NULL OR category IN ('administration', 'technical'));
CREATE INDEX designation_job_family_id_idx ON public.designation (job_family_id);

CREATE TABLE public.designation_level (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id) ON DELETE CASCADE,
    designation_id uuid NOT NULL REFERENCES public.designation(id) ON DELETE CASCADE,
    job_level_id uuid NOT NULL REFERENCES public.job_level(id),
    CONSTRAINT designation_level_designation_id_job_level_id_key UNIQUE (designation_id, job_level_id)
);
CREATE INDEX designation_level_job_level_id_idx ON public.designation_level (job_level_id);
CREATE INDEX designation_level_company_id_idx ON public.designation_level (company_id);
"""

REVERSE = r"""
DROP TABLE public.designation_level;
ALTER TABLE public.designation DROP COLUMN category, DROP COLUMN job_family_id, DROP COLUMN sort_order;
DROP TABLE public.job_family;
ALTER TABLE public.job_level DROP COLUMN job_type;
"""


def _id():
    return models.UUIDField(primary_key=True, serialize=False,
                            db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0251_audit_context'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='joblevel', name='job_type',
                                    field=models.TextField(blank=True, null=True,
                                                           choices=[('clerical', 'Clerical'), ('non_clerical', 'Non-Clerical')])),
                migrations.CreateModel(
                    name='JobFamily',
                    fields=[
                        ('id', _id()),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='job_families',
                                                      to='empora.company')),
                        ('code', models.TextField(blank=True, null=True)),
                        ('name_en', models.TextField()),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'job_family'},
                ),
                migrations.AddField(model_name='designation', name='sort_order',
                                    field=models.IntegerField(blank=True, null=True)),
                migrations.AddField(model_name='designation', name='job_family',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                            related_name='designations', to='empora.jobfamily')),
                migrations.AddField(model_name='designation', name='category',
                                    field=models.TextField(blank=True, null=True,
                                                           choices=[('administration', 'Administration'),
                                                                    ('technical', 'Technical')])),
                migrations.CreateModel(
                    name='DesignationLevel',
                    fields=[
                        ('id', _id()),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('designation', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='level_links',
                                                          to='empora.designation')),
                        ('job_level', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='title_links',
                                                        to='empora.joblevel')),
                    ],
                    options={'db_table': 'designation_level', 'unique_together': {('designation', 'job_level')}},
                ),
            ],
        ),
    ]
