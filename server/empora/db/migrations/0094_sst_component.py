"""
Social security tax on its own payslip line (PR-2). Nothing is written here: an existing company keeps one TDS line
(income tax and SST together) until a payroll admin opts in with POST /payroll/sst-split (Settings > Payroll, "Show
SST as its own deduction"), which adds the statutory SST deduction head as payroll/seeds.py gives a new company. From
the next run the payslip carries SST and income tax as two lines; the total tax is the same either way.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0093_opening_balance_split'),
    ]

    operations = []
