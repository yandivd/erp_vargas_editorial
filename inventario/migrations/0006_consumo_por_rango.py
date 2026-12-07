from django.db import migrations, models
import django.db.models.deletion


MATERIALES_CONSUMO_MASIVO = {'pegamento', 'tinta', 'hojas'}


def configurar_consumo_por_rango(apps, schema_editor):
    Material = apps.get_model('inventario', 'Material')
    MovimientoInventario = apps.get_model('inventario', 'MovimientoInventario')

    materiales = []
    for material in Material.objects.all().order_by('id'):
        if material.nombre.strip().lower() in MATERIALES_CONSUMO_MASIVO:
            material.consumo_por_rango = True
            materiales.append(material)
    if materiales:
        Material.objects.bulk_update(materiales, ['consumo_por_rango'])

    for material in materiales:
        movimientos = list(
            MovimientoInventario.objects.filter(
                material_id=material.id,
                tipo='SALIDA',
                pedido_id__isnull=False,
            ).order_by('pedido_id', 'fecha', 'id')
        )
        for indice, movimiento in enumerate(movimientos):
            movimiento.es_consumo_rango = True
            siguiente = (
                movimientos[indice + 1]
                if indice + 1 < len(movimientos)
                else None
            )
            movimiento.pedido_hasta_id = (
                siguiente.pedido_id if siguiente else None
            )
        if movimientos:
            MovimientoInventario.objects.bulk_update(
                movimientos,
                ['es_consumo_rango', 'pedido_hasta'],
            )


def deshacer_consumo_por_rango(apps, schema_editor):
    Material = apps.get_model('inventario', 'Material')
    MovimientoInventario = apps.get_model('inventario', 'MovimientoInventario')

    Material.objects.filter(consumo_por_rango=True).update(
        consumo_por_rango=False
    )
    MovimientoInventario.objects.filter(es_consumo_rango=True).update(
        es_consumo_rango=False,
        pedido_hasta_id=None,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0005_movimientoinventario_usuario'),
        ('pedidos', '0023_pedidoestadoparalelo'),
    ]

    operations = [
        migrations.AddField(
            model_name='material',
            name='consumo_por_rango',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Si está activo, cada salida abre un envase que se consume '
                    'hasta la siguiente salida del mismo material.'
                ),
                verbose_name='Consumo por rango',
            ),
        ),
        migrations.AddField(
            model_name='movimientoinventario',
            name='es_consumo_rango',
            field=models.BooleanField(
                default=False,
                help_text='La salida representa un envase consumido entre dos pedidos.',
                verbose_name='Es consumo por rango',
            ),
        ),
        migrations.AddField(
            model_name='movimientoinventario',
            name='pedido_hasta',
            field=models.ForeignKey(
                blank=True,
                help_text='Cierre del rango de consumo masivo. Vacío si el rango sigue abierto.',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='movimientos_inventario_hasta',
                to='pedidos.pedido',
                verbose_name='Pedido hasta',
            ),
        ),
        migrations.RunPython(
            configurar_consumo_por_rango,
            deshacer_consumo_por_rango,
        ),
    ]
