"""
Sandwich leave exceptions (docs/rigo-parity/05-leave.md LV-1), as RigoHR's Leave & Time › Sandwich Leave Exception:
a date range on which the sandwich policy is skipped, for every employee (employee_id null) or for one, with a required
note. A day off inside the range is never charged as leave by a new or edited request.

A new, empty table: no company's settings or data change. Reversible (the table is dropped).
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.leave_sandwich_exception (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid REFERENCES public.employee(id),
    from_date date NOT NULL,
    to_date date NOT NULL,
    note text NOT NULL,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT leave_sandwich_exception_range_check CHECK ((from_date <= to_date)),
    CONSTRAINT leave_sandwich_exception_note_check CHECK ((length(btrim(note)) > 0))
);
CREATE INDEX leave_sandwich_exception_company_idx ON public.leave_sandwich_exception USING btree (company_id, from_date, to_date);
"""

REVERSE = """
DROP TABLE public.leave_sandwich_exception;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='LeaveSandwichException',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('from_date', models.DateField()),
                        ('to_date', models.DateField()),
                        ('note', models.TextField()),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                       related_name='+', to='empora.employee')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'leave_sandwich_exception'},
                ),
            ],
        ),
    ]
