# Generated manually to resolve migration graph collision.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0028_estado_cosido'),
    ]

    operations = [
        migrations.AddField(
            model_name='book',
            name='edicion_especial',
            field=models.BooleanField(default=False, verbose_name='Edición especial'),
        ),
    ]
