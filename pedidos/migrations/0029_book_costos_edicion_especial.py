from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0028_book_edicion_especial'),
    ]

    operations = [
        migrations.AddField(
            model_name='book',
            name='costo_esquineros_edicion',
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=10,
                verbose_name='Costo de esquineros de edición especial (CUP)',
            ),
        ),
        migrations.AddField(
            model_name='book',
            name='costo_cantos_pintados_edicion',
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=10,
                verbose_name='Costo de cantos pintados de edición especial (CUP)',
            ),
        ),
    ]
