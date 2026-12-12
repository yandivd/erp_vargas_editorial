from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0024_pedido_direccion_receptor'),
    ]

    operations = [
        migrations.AddField(
            model_name='pedido',
            name='tipo_entrega',
            field=models.CharField(choices=[('DOMICILIO_PROPIO', 'Lo recojo yo mismo'), ('DOMICILIO_OTRO', 'Lo recoge otra persona'), ('LOCAL', 'Recoger en el local')], default='DOMICILIO_PROPIO', max_length=20, verbose_name='Tipo de entrega'),
        ),
    ]
