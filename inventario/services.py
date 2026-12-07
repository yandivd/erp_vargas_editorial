from django.db import transaction

from .models import Material, MovimientoInventario


class ServicioInventario:
    """
    Maneja los movimientos de entrada y salida de inventario.
    """
    @staticmethod
    def registrar_compra(material, cantidad, costo_unitario, proveedor=None, motivo='', usuario=None):
        mov = MovimientoInventario.objects.create(
            material=material,
            tipo='ENTRADA',
            cantidad=cantidad,
            costo_unitario=costo_unitario,
            proveedor=proveedor,
            motivo=motivo or f'Compra de {material.nombre}',
            usuario=usuario,
        )
        
        return mov

    @staticmethod
    def registrar_consumo(
        material,
        cantidad,
        pedido=None,
        motivo='',
        usuario=None,
        consumo_por_rango=None,
        pedido_hasta=None,
    ):
        """Registra una salida por uso en producción.

        Para materiales configurados como consumo por rango, cada salida abre
        un envase y la siguiente salida del mismo material lo cierra. El costo
        se reparte después entre los pedidos del rango.
        """
        from decimal import Decimal
        cantidad = Decimal(str(cantidad))

        usar_rango = bool(pedido) and (
            pedido_hasta is not None
            or (
                material.consumo_por_rango
                if consumo_por_rango is None
                else bool(consumo_por_rango)
            )
        )
        if pedido_hasta and (not pedido or pedido_hasta.id < pedido.id):
            raise ValueError(
                'El pedido final no puede ser anterior al pedido inicial.'
            )

        if usar_rango:
            with transaction.atomic():
                anterior = (
                    MovimientoInventario.objects.select_for_update()
                    .filter(
                        material=material,
                        tipo='SALIDA',
                        es_consumo_rango=True,
                        pedido_id__isnull=False,
                        pedido_hasta__isnull=True,
                    )
                    .order_by('-pedido_id', '-fecha', '-id')
                    .first()
                )
                if anterior and anterior.pedido_id >= pedido.id:
                    raise ValueError(
                        'El pedido inicial debe ser posterior al rango abierto '
                        f'#{anterior.pedido_id}.'
                    )

                movimiento = MovimientoInventario.objects.create(
                    material=material,
                    tipo='SALIDA',
                    cantidad=cantidad,
                    costo_unitario=material.costo_promedio,
                    pedido=pedido,
                    pedido_hasta=pedido_hasta,
                    es_consumo_rango=True,
                    motivo=motivo or f'Consumo por rango desde pedido #{pedido.id}',
                    usuario=usuario,
                )

                if anterior:
                    anterior.pedido_hasta = pedido
                    anterior.save(update_fields=['pedido_hasta'])

                return movimiento

        # El save() del modelo se encarga de restar el stock y calcular el costo_total
        return MovimientoInventario.objects.create(
            material=material,
            tipo='SALIDA',
            cantidad=cantidad,
            costo_unitario=material.costo_promedio,
            pedido=pedido,
            pedido_hasta=None,
            es_consumo_rango=False,
            motivo=motivo or (f'Consumo en pedido #{pedido.id}' if pedido else 'Salida manual'),
            usuario=usuario,
        )
    
    @staticmethod
    def consumir_materiales_pedido(pedido, momento=None):
        """Consume esquineros al entregar si el pedido los lleva o tiene cantos tintados.
        
        Los cantos tintados incluyen esquineros. Hojas, tinta y pegamento se
        controlan manualmente.
        """
        from core.models import Parametro
        from decimal import Decimal

        movimientos = []

        # Solo esquineros, y solo en el momento de entrega
        if momento in (None, 'ENTREGA', 'ESQUINEROS'):
            if pedido.lleva_esquineros or pedido.lleva_cantos_tintados:
                material_esq = Material.objects.filter(nombre__iexact='esquineros', activo=True).first()
                if material_esq:
                    cant_esq = Decimal(str(Parametro.get('esquineros_por_libro', 4)))
                    mov = ServicioInventario.registrar_consumo(
                        material_esq, cant_esq, pedido,
                        motivo=f'Esquineros: {pedido.libro.titulo}'
                    )
                    movimientos.append(mov)

        return movimientos