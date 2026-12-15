from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0003_alter_user_public_id'),
        ('sessions', '0001_initial'),
    ]

    operations = [
        migrations.RunSQL(
            sql='DELETE FROM django_session;',
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
