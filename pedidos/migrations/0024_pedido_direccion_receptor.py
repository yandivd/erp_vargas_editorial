from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0023_pedidoestadoparalelo'),
    ]

    operations = [
        migrations.AddField(
            model_name='pedido',
            name='calle',
            field=models.CharField(blank=True, max_length=200, verbose_name='Calle'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='entre_calles',
            field=models.CharField(blank=True, max_length=200, verbose_name='Entre calles'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='edificio',
            field=models.CharField(blank=True, max_length=100, verbose_name='Edificio'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='apto_o_casa',
            field=models.CharField(blank=True, max_length=50, verbose_name='Apto o casa'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='es_edificio',
            field=models.BooleanField(default=False, verbose_name='Es edificio'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='nombre_receptor',
            field=models.CharField(blank=True, max_length=200, verbose_name='Nombre del receptor'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='telefono_receptor',
            field=models.CharField(blank=True, max_length=50, verbose_name='Teléfono del receptor'),
        ),
        migrations.AddField(
            model_name='pedido',
            name='direccion_entrega_completa',
            field=models.TextField(blank=True, verbose_name='Dirección de entrega completa'),
        ),
    ]
