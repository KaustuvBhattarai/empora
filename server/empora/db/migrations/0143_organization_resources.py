"""
Organization resources, as Rigo's (docs/rigo-parity/02-core-hr-events.md EV-27): a company policy becomes a resource
that is a file or a page, a draft or published, in a category, for an access group (levels paired with departments or
job titles), with an acknowledgement template, and that onboarding checklists can offer as a task.

Existing policies are published files, as before.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.resource_category (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT resource_category_name_check CHECK (((length(name) >= 1) AND (length(name) <= 80)))
);
CREATE UNIQUE INDEX resource_category_name_idx ON public.resource_category (company_id, lower(name));

CREATE TABLE public.resource_access_group (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    -- [{"level": "Officer" | null, "orgUnitId": uuid | null, "designation": "Accountant" | null}]: someone matches a rule
    -- when every part it gives matches them; they are in the group when any rule matches.
    rules jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT resource_access_group_name_check CHECK (((length(name) >= 1) AND (length(name) <= 80))),
    CONSTRAINT resource_access_group_rules_check CHECK ((jsonb_typeof(rules) = 'array'::text))
);
CREATE UNIQUE INDEX resource_access_group_name_idx ON public.resource_access_group (company_id, lower(name));

CREATE TABLE public.resource_ack_template (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    body text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT resource_ack_template_name_check CHECK (((length(name) >= 1) AND (length(name) <= 80))),
    CONSTRAINT resource_ack_template_body_check CHECK (((length(body) >= 1) AND (length(body) <= 4000)))
);
CREATE UNIQUE INDEX resource_ack_template_name_idx ON public.resource_ack_template (company_id, lower(name));

ALTER TABLE public.company_policy
    ALTER COLUMN file_id DROP NOT NULL,
    ADD COLUMN kind text DEFAULT 'file' NOT NULL,
    ADD COLUMN body text,
    ADD COLUMN stage text DEFAULT 'published' NOT NULL,
    ADD COLUMN category_id uuid REFERENCES public.resource_category(id),
    ADD COLUMN access_group_id uuid REFERENCES public.resource_access_group(id),
    ADD COLUMN ack_template_id uuid REFERENCES public.resource_ack_template(id),
    ADD COLUMN onboarding boolean DEFAULT false NOT NULL,
    ADD CONSTRAINT company_policy_kind_check CHECK ((kind = ANY (ARRAY['file'::text, 'page'::text]))),
    ADD CONSTRAINT company_policy_stage_check CHECK ((stage = ANY (ARRAY['draft'::text, 'published'::text]))),
    ADD CONSTRAINT company_policy_content_check CHECK ((((kind = 'file'::text) AND (file_id IS NOT NULL))
                                                       OR ((kind = 'page'::text) AND (body IS NOT NULL)))),
    ADD CONSTRAINT company_policy_body_check CHECK ((length(body) <= 100000)),
    ADD CONSTRAINT company_policy_group_check CHECK (((audience = 'group'::text) = (access_group_id IS NOT NULL))),
    DROP CONSTRAINT company_policy_audience_check,
    ADD CONSTRAINT company_policy_audience_check CHECK ((audience = ANY (ARRAY['all'::text, 'branch'::text, 'department'::text,
                                                                               'group'::text])));
CREATE INDEX company_policy_category_idx ON public.company_policy (category_id) WHERE category_id IS NOT NULL;
"""

REVERSE = """
DELETE FROM public.company_policy WHERE kind = 'page' OR audience = 'group';
ALTER TABLE public.company_policy
    DROP CONSTRAINT company_policy_audience_check,
    ADD CONSTRAINT company_policy_audience_check CHECK ((audience = ANY (ARRAY['all'::text, 'branch'::text, 'department'::text]))),
    DROP COLUMN onboarding, DROP COLUMN ack_template_id, DROP COLUMN access_group_id, DROP COLUMN category_id,
    DROP COLUMN stage, DROP COLUMN body, DROP COLUMN kind,
    ALTER COLUMN file_id SET NOT NULL;
DROP TABLE public.resource_ack_template;
DROP TABLE public.resource_access_group;
DROP TABLE public.resource_category;
"""


def _base(name, extra, table):
    return migrations.CreateModel(
        name=name,
        fields=[
            ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                    serialize=False)),
            ('name', models.TextField()),
            *extra,
            ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
        ],
        options={'db_table': table},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0142_employee_facility_vehicle'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                _base('ResourceCategory', [], 'resource_category'),
                _base('ResourceAccessGroup', [('rules', models.JSONField(db_default=[]))], 'resource_access_group'),
                _base('ResourceAckTemplate', [('body', models.TextField())], 'resource_ack_template'),
                migrations.AlterField(
                    model_name='companypolicy', name='file',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                            related_name='company_policies', to='empora.storedfile'),
                ),
                migrations.AlterField(
                    model_name='companypolicy', name='audience',
                    field=models.TextField(choices=[('all', 'All'), ('branch', 'Branch'), ('department', 'Department'),
                                                    ('group', 'Access group')], db_default='all'),
                ),
                migrations.AddField(model_name='companypolicy', name='kind',
                                    field=models.TextField(choices=[('file', 'File'), ('page', 'Page')], db_default='file')),
                migrations.AddField(model_name='companypolicy', name='body', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='companypolicy', name='stage',
                                    field=models.TextField(choices=[('draft', 'Draft'), ('published', 'Published')],
                                                           db_default='published')),
                migrations.AddField(model_name='companypolicy', name='category',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                            related_name='+', to='empora.resourcecategory')),
                migrations.AddField(model_name='companypolicy', name='access_group',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                            related_name='+', to='empora.resourceaccessgroup')),
                migrations.AddField(model_name='companypolicy', name='ack_template',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                            related_name='+', to='empora.resourceacktemplate')),
                migrations.AddField(model_name='companypolicy', name='onboarding', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
