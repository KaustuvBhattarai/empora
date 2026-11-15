"""
survey.respondent_key_version (SEC-B-12): which key a survey's respondent keys use. Every existing survey gets 0, the
legacy scheme, and keeps it for life, so answers already given still stop a second answer. Add-only.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hajiri', '0010_approval_action_override'),
    ]

    operations = [
        migrations.AddField(
            model_name='survey',
            name='respondent_key_version',
            field=models.SmallIntegerField(db_default=0),
        ),
    ]
