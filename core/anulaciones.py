from decimal import Decimal

from django.db import transaction

from finanzas.models import MovimientoCaja
from inventario.models import Material, MovimientoInventario
from pedidos.models import Pedido, ServicioExterno


class ServicioAnulacion:
    """Anulación lógica de registros y reversión de sus automatizaciones.

    Los registros anulados se conservan para auditoría pero quedan fuera de los
    reportes (los managers por defecto filtran ``anulado=False``). Aquí se
    revierten los efectos colaterales sobre caja y stock.
    """

    @staticmethod
    @transaction.atomic
    def anular_pedido(pedido):
        pedido = Pedido.all_objects.select_for_update().get(pk=pedido.pk)
        if pedido.anulado:
            return pedido

        for servicio in ServicioExterno.all_objects.filter(
            pedido=pedido, anulado=False
        ):
            ServicioAnulacion._anular_servicio(servicio)

        for movimiento in MovimientoCaja.all_objects.filter(
            pedido=pedido, anulado=False
        ):
            ServicioAnulacion._marcar_caja(movimiento)

        for movimiento in MovimientoInventario.all_objects.filter(
            pedido=pedido, anulado=False
        ):
            ServicioAnulacion._revertir_inventario(movimiento)

        pedido.anulado = True
        pedido.save(update_fields=['anulado'])
        return pedido

    @staticmethod
    @transaction.atomic
    def anular_movimiento_caja(movimiento):
        return ServicioAnulacion._marcar_caja(movimiento)

    @staticmethod
    @transaction.atomic
    def anular_movimiento_inventario(movimiento):
        return ServicioAnulacion._revertir_inventario(movimiento)

    @staticmethod
    @transaction.atomic
    def anular_servicio_externo(servicio):
        return ServicioAnulacion._anular_servicio(servicio)

    @staticmethod
    def _marcar_caja(movimiento):
        movimiento = MovimientoCaja.all_objects.select_for_update().get(
            pk=movimiento.pk
        )
        if movimiento.anulado:
            return movimiento
        movimiento.anulado = True
        movimiento.save(update_fields=['anulado'])
        return movimiento

    @staticmethod
    def _revertir_inventario(movimiento):
        movimiento = MovimientoInventario.all_objects.select_for_update().get(
            pk=movimiento.pk
        )
        if movimiento.anulado:
            return movimiento

        material = Material.objects.select_for_update().get(
            pk=movimiento.material_id
        )
        if movimiento.tipo == 'ENTRADA':
            material.stock_actual = max(
                Decimal('0'), material.stock_actual - movimiento.cantidad
            )
        elif movimiento.tipo == 'SALIDA':
            material.stock_actual = material.stock_actual + movimiento.cantidad
        material.save(update_fields=['stock_actual'])

        movimiento.anulado = True
        movimiento.save(update_fields=['anulado'])
        return movimiento

    @staticmethod
    def _anular_servicio(servicio):
        servicio = ServicioExterno.all_objects.select_for_update().get(
            pk=servicio.pk
        )
        if servicio.anulado:
            return servicio

        for pago in MovimientoCaja.all_objects.filter(
            servicio_externo=servicio, anulado=False
        ):
            ServicioAnulacion._marcar_caja(pago)

        servicio.anulado = True
        servicio.save(update_fields=['anulado'])
        return servicio
