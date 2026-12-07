from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from clientes.models import Cliente
from core.services import asignaciones_consumo_rango, dashboard_resumen
from inventario.models import Material, MovimientoInventario
from inventario.services import ServicioInventario
from pedidos.models import Book, Estado, Pedido


class ConsumoPorRangoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.cliente = Cliente.objects.create(nombre='Cliente rango')
        cls.libro_corto = Book.objects.create(
            titulo='Libro corto',
            paginas=100,
            precio=Decimal('1000'),
        )
        cls.libro_largo = Book.objects.create(
            titulo='Libro largo',
            paginas=300,
            precio=Decimal('3000'),
        )
        cls.pedido_inicio = Pedido.objects.create(
            cliente=cls.cliente,
            libro=cls.libro_corto,
            cantidad=1,
            estado=cls.estado,
            precio_venta=Decimal('1000'),
            fecha_entrega_real=timezone.now(),
        )
        cls.pedido_fin = Pedido.objects.create(
            cliente=cls.cliente,
            libro=cls.libro_largo,
            cantidad=1,
            estado=cls.estado,
            precio_venta=Decimal('3000'),
            fecha_entrega_real=timezone.now(),
        )
        cls.pegamento = Material.objects.create(
            nombre='Pegamento',
            unidad_medida='pomo',
            stock_actual=Decimal('10'),
            costo_promedio=Decimal('1700'),
            consumo_por_rango=True,
        )
        cls.esquineros = Material.objects.create(
            nombre='Esquineros',
            unidad_medida='unidad',
            stock_actual=Decimal('10'),
            costo_promedio=Decimal('9'),
        )

    def test_la_siguiente_salida_cierra_el_rango_anterior(self):
        primero = ServicioInventario.registrar_consumo(
            self.pegamento,
            Decimal('1'),
            self.pedido_inicio,
        )
        self.assertTrue(primero.es_consumo_rango)
        self.assertIsNone(primero.pedido_hasta_id)

        segundo = ServicioInventario.registrar_consumo(
            self.pegamento,
            Decimal('1'),
            self.pedido_fin,
        )
        primero.refresh_from_db()

        self.assertEqual(primero.pedido_hasta_id, self.pedido_fin.id)
        self.assertEqual(segundo.pedido_id, self.pedido_fin.id)
        self.assertTrue(segundo.es_consumo_rango)

    def test_el_costo_se_reparte_por_paginas_y_cantidad(self):
        primero = ServicioInventario.registrar_consumo(
            self.pegamento,
            Decimal('1'),
            self.pedido_inicio,
            pedido_hasta=self.pedido_fin,
        )
        asignaciones = asignaciones_consumo_rango(
            [self.pedido_inicio.id, self.pedido_fin.id]
        )

        costos = {
            item['pedido'].id: item['costo']
            for item in asignaciones
            if item['movimiento'].id == primero.id
        }

        self.assertAlmostEqual(costos[self.pedido_inicio.id], Decimal('425.00'))
        self.assertAlmostEqual(costos[self.pedido_fin.id], Decimal('1275.00'))
        self.assertNotEqual(
            costos[self.pedido_inicio.id],
            primero.costo_total,
        )

    def test_consumo_exacto_no_se_marca_como_rango(self):
        movimiento = ServicioInventario.registrar_consumo(
            self.esquineros,
            Decimal('4'),
            self.pedido_inicio,
        )

        self.assertFalse(movimiento.es_consumo_rango)
        self.assertIsNone(movimiento.pedido_hasta_id)
        self.assertEqual(
            MovimientoInventario.objects.filter(
                es_consumo_rango=True,
            ).count(),
            0,
        )

    def test_dashboard_reparte_rango_cerrado_sin_atribuirlo_entero(self):
        ServicioInventario.registrar_consumo(
            self.pegamento,
            Decimal('1'),
            self.pedido_inicio,
            pedido_hasta=self.pedido_fin,
        )
        hoy = timezone.localdate()
        resumen = dashboard_resumen(desde=hoy, hasta=hoy)

        self.assertAlmostEqual(
            resumen['kpis']['costo_produccion_operativo'],
            1700.0,
        )
        detalles = [
            item
            for item in resumen['detalle_gastos_operativos']
            if item['referencia'].startswith('Pedidos #')
        ]
        self.assertEqual(len(detalles), 2)
        self.assertAlmostEqual(sum(item['total'] for item in detalles), 1700.0)

    def test_dashboard_reconoce_rango_abierto_sin_imputarlo_a_un_pedido(self):
        ServicioInventario.registrar_consumo(
            self.pegamento,
            Decimal('1'),
            self.pedido_inicio,
        )
        hoy = timezone.localdate()
        resumen = dashboard_resumen(desde=hoy, hasta=hoy)

        self.assertAlmostEqual(
            resumen['kpis']['costo_produccion_operativo'],
            1700.0,
        )
        self.assertTrue(
            any(
                item['referencia'].startswith('Rango abierto desde #')
                for item in resumen['detalle_gastos_operativos']
            )
        )

    def test_pedido_final_activa_rango_aunque_el_material_no_lo_tenga(self):
        movimiento = ServicioInventario.registrar_consumo(
            self.esquineros,
            Decimal('1'),
            self.pedido_inicio,
            consumo_por_rango=False,
            pedido_hasta=self.pedido_fin,
        )

        self.assertTrue(movimiento.es_consumo_rango)
        self.assertEqual(movimiento.pedido_hasta_id, self.pedido_fin.id)
