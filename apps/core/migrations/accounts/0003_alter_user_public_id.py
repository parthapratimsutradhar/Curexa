from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_alter_patientprofile_id_alter_user_id_and_more'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='DELETE FROM django_session;',
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name='user',
                    name='public_id',
                    field=models.CharField(
                        blank=True,
                        db_index=True,
                        editable=False,
                        max_length=35,
                        unique=True,
                    ),
                ),
            ],
        ),
    ]
