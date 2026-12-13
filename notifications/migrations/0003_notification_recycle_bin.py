# Store notification soft-deletion state for the per-user recycle bin.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0002_notification_is_synthetic'),
    ]

    operations = [
        migrations.AddField(
            model_name='notification',
            name='is_deleted',
            field=models.BooleanField(
                default=False,
                help_text='True when the recipient moved this notification to the recycle bin.',
            ),
        ),
        migrations.AddField(
            model_name='notification',
            name='deleted_at',
            field=models.DateTimeField(
                blank=True,
                help_text='Timestamp when the notification was moved to the recycle bin.',
                null=True,
            ),
        ),
        migrations.AddIndex(
            model_name='notification',
            index=models.Index(
                fields=['recipient', 'is_deleted', 'created_at'],
                name='notif_recip_del_ts_idx',
            ),
        ),
    ]
