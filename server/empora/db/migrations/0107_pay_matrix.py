"""
Defined pay matrix (docs/rigo-parity/08-payroll-setup.md PS-25; Rigo: Defined Pay Matrix, Defined Pay Matrix Changes): an
amount of a head for each level and grade, in versions that apply from their date. A salary assignment names the heads
it takes from the matrix (matrix_codes); a run pays the cell for the employee's level and grade in the version in
force on the period's last day.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.pay_matrix (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    component_code text NOT NULL,
    level text NOT NULL CHECK (length(level) BETWEEN 1 AND 40),
    grade text NOT NULL CHECK (length(grade) BETWEEN 1 AND 40),
    amount numeric(14,2) NOT NULL CHECK (amount >= 0),
    valid_from date NOT NULL,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, component_code, valid_from, level, grade),
    FOREIGN KEY (company_id, component_code) REFERENCES public.salary_component(company_id, code)
);
ALTER TABLE public.salary_assignment ADD COLUMN matrix_codes text[] NOT NULL DEFAULT '{}';
"""

REVERSE = r"""
ALTER TABLE public.salary_assignment DROP COLUMN matrix_codes;
DROP TABLE public.pay_matrix;
"""


class Migration(migrations.Migration):
    dependencies = [
        ('empora', '0106_rate_heads'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='PayMatrixCell',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='pay_matrix_cells', to='empora.company')),
                        ('component_code', models.TextField()),
                        ('level', models.TextField()),
                        ('grade', models.TextField()),
                        ('amount', models.DecimalField(max_digits=14, decimal_places=2)),
                        ('valid_from', models.DateField()),
                        ('created_by', models.ForeignKey(blank=True, null=True, db_column='created_by', on_delete=models.DO_NOTHING,
                                                         related_name='pay_matrix_cells_as_created_by', to='empora.appuser')),
                        ('created_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'pay_matrix',
                             'unique_together': {('company', 'component_code', 'valid_from', 'level', 'grade')}},
                ),
                migrations.AddField(model_name='salaryassignment', name='matrix_codes',
                                    field=ArrayField(models.TextField(), db_default=[])),
            ],
        ),
    ]
