"""
Managed lists for Level, Unit and Location (docs/rigo-parity 01 CH-3), and the Level import (02 EV-4).

* job_level (code, name, rank), business_unit (code, name) and work_location (code, name, optional branch), one list per
  company, like branches. A level's rank orders levels in lists, filters and reports (Rigo: 47 levels).
* employee.job_level_id, business_unit_id and work_location_id point at the list item of the person's level, unit and
  location. The text columns of 0041 stay what Rigo recorded (the owner's rule: copied as it is); the ids follow them:
  - each list starts with the distinct texts already on employees (the name is the code when it fits 20 characters);
  - a trigger on employee sets the ids from the texts (same name, ignoring case and outer spaces), null when the text
    names no item, so imports and edits keep them right;
  - adding an item links the people whose text names it; renaming one renames it on everyone who has it.
* import_job takes the 'level' kind.

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

LIST = """
CREATE TABLE public.{t} (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name_en text NOT NULL,
    {extra}
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT {t}_pkey PRIMARY KEY (id),
    CONSTRAINT {t}_company_id_code_key UNIQUE (company_id, code),
    CONSTRAINT {t}_code_check CHECK (((length(code) >= 1) AND (length(code) <= 20))),
    CONSTRAINT {t}_name_en_check CHECK (((length(btrim(name_en)) >= 1) AND (length(name_en) <= 120))),
    CONSTRAINT {t}_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX {t}_company_name_idx ON public.{t} USING btree (company_id, lower(btrim(name_en)));
ALTER TABLE public.employee ADD COLUMN {col}_id uuid;
ALTER TABLE public.employee ADD CONSTRAINT employee_{col}_id_fkey FOREIGN KEY ({col}_id) REFERENCES public.{t}(id) ON DELETE SET NULL;
CREATE INDEX employee_{col}_id_idx ON public.employee USING btree ({col}_id);

-- The list starts with the texts people already have.
INSERT INTO public.{t} (company_id, code, name_en)
SELECT company_id, CASE WHEN length(name) <= 20 THEN name ELSE left(name, 15) || '-' || n::text END, name
FROM (SELECT company_id, name, row_number() OVER (PARTITION BY company_id ORDER BY name) AS n
      FROM (SELECT company_id, min(btrim({col})) AS name FROM public.employee
            WHERE {col} IS NOT NULL AND btrim({col}) <> '' GROUP BY company_id, lower(btrim({col}))) d) x;
UPDATE public.employee e SET {col}_id = l.id FROM public.{t} l
WHERE l.company_id = e.company_id AND lower(btrim(l.name_en)) = lower(btrim(e.{col}));

-- Adding an item links the people whose text names it; renaming one renames it on them.
CREATE FUNCTION public.hj_{t}_follow() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public
    AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.name_en IS DISTINCT FROM OLD.name_en THEN
    UPDATE employee SET {col} = NEW.name_en WHERE {col}_id = NEW.id;
  END IF;
  UPDATE employee SET {col}_id = NEW.id
  WHERE company_id = NEW.company_id AND {col}_id IS NULL AND lower(btrim({col})) = lower(btrim(NEW.name_en));
  RETURN NULL;
END $$;
CREATE TRIGGER {t}_follow AFTER INSERT OR UPDATE OF name_en ON public.{t}
    FOR EACH ROW EXECUTE FUNCTION public.hj_{t}_follow();
"""

FORWARD = (
    LIST.format(t='job_level', col='job_level', extra='rank smallint CHECK (((rank IS NULL) OR ((rank >= 1) AND (rank <= 999)))),')
    + LIST.format(t='business_unit', col='business_unit', extra='')
    + LIST.format(t='work_location', col='work_location', extra='branch_id uuid REFERENCES public.branch(id) ON DELETE SET NULL,')
    + r"""
-- The ids follow the texts on every write of a person's level, unit or location.
CREATE FUNCTION public.hj_employee_lists() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public
    AS $$
BEGIN
  NEW.job_level_id := (SELECT id FROM job_level WHERE company_id = NEW.company_id
                       AND lower(btrim(name_en)) = lower(btrim(NEW.job_level)));
  NEW.business_unit_id := (SELECT id FROM business_unit WHERE company_id = NEW.company_id
                           AND lower(btrim(name_en)) = lower(btrim(NEW.business_unit)));
  NEW.work_location_id := (SELECT id FROM work_location WHERE company_id = NEW.company_id
                           AND lower(btrim(name_en)) = lower(btrim(NEW.work_location)));
  RETURN NEW;
END $$;
CREATE TRIGGER employee_lists BEFORE INSERT OR UPDATE OF job_level, business_unit, work_location, company_id ON public.employee
    FOR EACH ROW EXECUTE FUNCTION public.hj_employee_lists();

ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text,
    'level'::text])));
"""
)

REVERSE = r"""
ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;
ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY['basic'::text, 'accounts'::text,
    'selective'::text, 'pay'::text, 'transfer_history'::text, 'status_history'::text, 'level_history'::text,
    'grade_history'::text, 'pay_history'::text, 'family'::text, 'branch'::text, 'department'::text, 'job_title'::text])));
DROP TRIGGER employee_lists ON public.employee;
DROP FUNCTION public.hj_employee_lists();
DROP TRIGGER work_location_follow ON public.work_location;
DROP FUNCTION public.hj_work_location_follow();
DROP TRIGGER business_unit_follow ON public.business_unit;
DROP FUNCTION public.hj_business_unit_follow();
DROP TRIGGER job_level_follow ON public.job_level;
DROP FUNCTION public.hj_job_level_follow();
ALTER TABLE public.employee DROP COLUMN work_location_id, DROP COLUMN business_unit_id, DROP COLUMN job_level_id;
DROP TABLE public.work_location;
DROP TABLE public.business_unit;
DROP TABLE public.job_level;
"""

KIND_CHOICES = [('basic', 'Employee basic info'), ('accounts', 'Employee account & codes'), ('selective', 'Selective data import'),
                ('pay', 'Pay information'), ('transfer_history', 'Transfer history'), ('status_history', 'Status change history'),
                ('level_history', 'Level change history'), ('grade_history', 'Employee grade change'),
                ('pay_history', 'Pay change history'), ('family', 'Employee family'), ('branch', 'Branch'),
                ('department', 'Department'), ('job_title', 'Job title'), ('level', 'Level')]


def _list_model(name: str, table_related: str, extra: list | None = None):
    return migrations.CreateModel(
        name=name,
        fields=[
            ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                    serialize=False)),
            ('code', models.TextField()),
            ('name_en', models.TextField()),
            *(extra or []),
            ('active', models.BooleanField(db_default=True)),
            ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
            ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name=table_related,
                                          to='empora.company')),
        ],
        options={'db_table': {'JobLevel': 'job_level', 'BusinessUnit': 'business_unit', 'WorkLocation': 'work_location'}[name]},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0081_import_history_kinds'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                _list_model('JobLevel', 'job_levels', [('rank', models.SmallIntegerField(blank=True, null=True))]),
                _list_model('BusinessUnit', 'business_units'),
                _list_model('WorkLocation', 'work_locations', [
                    ('branch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                 related_name='work_locations', to='empora.branch'))]),
                migrations.AddField(model_name='employee', name='job_level_ref', field=models.ForeignKey(
                    blank=True, db_column='job_level_id', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='employees', to='empora.joblevel')),
                migrations.AddField(model_name='employee', name='business_unit_ref', field=models.ForeignKey(
                    blank=True, db_column='business_unit_id', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='employees', to='empora.businessunit')),
                migrations.AddField(model_name='employee', name='work_location_ref', field=models.ForeignKey(
                    blank=True, db_column='work_location_id', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='employees', to='empora.worklocation')),
                migrations.AlterField(model_name='importjob', name='kind', field=models.TextField(choices=KIND_CHOICES)),
            ],
        ),
    ]
