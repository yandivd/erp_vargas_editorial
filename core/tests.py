import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db.models import Q, Sum
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from clientes.models import Cliente, EventoFidelidad, TarjetaFidelidad
from clientes.services import ServicioFidelidad
from core.api import obtener_dashboard_data
from core.busqueda import expresion_busqueda, normalizar_busqueda
from core.models import Banner, Parametro
from core.oficina import (
    ErrorOficina,
    generar_briefing_oficina,
    generar_respuesta_oficina,
)
from core.services import (
    dashboard_clientes,
    dashboard_fidelidad,
    dashboard_produccion,
    dashboard_resumen,
    exportar_rentabilidad_para_ia,
    generar_recomendaciones_financieras,
    movimientos_financieros,
    normalizar_periodo,
    proyeccion_flujo_caja_4_semanas,
    resumen_para_ia,
    secciones_rentabilidad_ia,
    ServicioUtilidadRetirable,
    tasa_cambio,
)
from empleados.models import Empleado, PagoNomina
from finanzas.models import CierreCaja, MovimientoCaja
from inventario.models import Material, MovimientoInventario
from pedidos.models import Book, Estado, Pedido, ServicioExterno
from proveedores.models import Proveedor


class DashboardFidelidadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('1000'),
        )
        cls.cliente_fiel = Cliente.objects.create(nombre='Cliente Fiel')
        cls.cliente_nuevo = Cliente.objects.create(nombre='Cliente Nuevo')
        cls.cliente_sin_tarjeta = Cliente.objects.create(
            nombre='Cliente Sin Tarjeta'
        )
        cls.tarjeta_fiel = TarjetaFidelidad.objects.create(
            cliente=cls.cliente_fiel,
            sellos=5,
            bono_saldo=Decimal('2500'),
            fecha_ultima_compra=timezone.now(),
        )
        cls.tarjeta_nueva = TarjetaFidelidad.objects.create(
            cliente=cls.cliente_nuevo,
            sellos=10,
            bono_saldo=Decimal('0'),
            fecha_ultima_compra=timezone.now(),
        )
        Pedido.objects.create(
            cliente=cls.cliente_fiel,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
            bono_fidelidad_aplicado=Decimal('500'),
        )
        Pedido.objects.create(
            cliente=cls.cliente_sin_tarjeta,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=1,
            precio_venta=Decimal('2000'),
        )

    def test_kpis_basicos(self):
        data = dashboard_fidelidad()
        kpis = data['kpis']

        self.assertEqual(kpis['total_clientes'], 3)
        self.assertEqual(kpis['tarjetas_total'], 2)
        self.assertEqual(kpis['adopcion_tarjeta'], 66.7)
        self.assertEqual(kpis['tarjetas_activas'], 2)
        self.assertEqual(kpis['tarjetas_completas'], 1)
        self.assertEqual(kpis['clientes_con_bono'], 1)
        self.assertEqual(kpis['bono_pendiente_total'], 2500.0)
        self.assertEqual(kpis['sellos_promedio'], 7.5)
        self.assertEqual(kpis['sellos_totales'], 15)
        self.assertEqual(kpis['pedidos_activos'], 1)
        self.assertEqual(kpis['pedidos_inactivos'], 1)
        self.assertEqual(kpis['ticket_medio_activo'], 1000.0)
        self.assertEqual(kpis['ticket_medio_inactivo'], 2000.0)
        self.assertEqual(kpis['ingresos_activos'], 1000.0)
        self.assertEqual(kpis['ingresos_inactivos'], 2000.0)
        self.assertEqual(kpis['bono_canjeado_total'], 500.0)
        self.assertEqual(kpis['pedidos_con_bono'], 1)
        self.assertEqual(
            data['composicion_ingresos'],
            [
                {'tipo': 'Activos', 'total': 1000.0},
                {'tipo': 'Inactivos', 'total': 2000.0},
            ],
        )

    def test_cliente_con_bono_sin_sellos_es_activo(self):
        cliente = Cliente.objects.create(nombre='Cliente Con Bono')
        TarjetaFidelidad.objects.create(
            cliente=cliente,
            sellos=0,
            bono_saldo=Decimal('1000'),
            fecha_ultima_compra=timezone.now(),
        )
        Pedido.objects.create(
            cliente=cliente,
            libro=self.libro,
            estado=self.estado,
            cantidad=1,
            precio_venta=Decimal('3000'),
        )

        data = dashboard_fidelidad()

        self.assertEqual(data['kpis']['tarjetas_activas'], 3)
        self.assertEqual(data['kpis']['pedidos_activos'], 2)
        self.assertEqual(data['kpis']['pedidos_inactivos'], 1)
        self.assertEqual(data['kpis']['ingresos_activos'], 4000.0)
        self.assertEqual(data['kpis']['ingresos_inactivos'], 2000.0)

    def test_sin_datos_no_divide_por_cero(self):
        Pedido.objects.all().delete()
        TarjetaFidelidad.objects.all().delete()
        Cliente.objects.all().delete()

        data = dashboard_fidelidad()

        self.assertEqual(data['kpis']['total_clientes'], 0)
        self.assertEqual(data['kpis']['tarjetas_total'], 0)
        self.assertEqual(data['kpis']['adopcion_tarjeta'], 0)

    def test_riesgo_respeta_parametro(self):
        self.tarjeta_fiel.fecha_ultima_compra = timezone.now() - timedelta(days=25)
        self.tarjeta_fiel.sellos = 3
        self.tarjeta_fiel.save(update_fields=['fecha_ultima_compra', 'sellos'])

        Parametro.objects.update_or_create(
            clave='fidelidad_dias_expiracion',
            defaults={'valor': 30, 'descripcion': 'test'},
        )
        data = dashboard_fidelidad()
        self.assertEqual(data['kpis']['clientes_en_riesgo'], 1)
        self.assertEqual(
            data['clientes_riesgo_lista'][0]['urgencia'],
            'alta',
        )

        Parametro.objects.update_or_create(
            clave='fidelidad_dias_expiracion',
            defaults={'valor': 90, 'descripcion': 'test'},
        )
        data = dashboard_fidelidad()
        self.assertEqual(data['kpis']['clientes_en_riesgo'], 0)


class DashboardFidelidadApiTests(TestCase):
    def test_anonimo_no_puede_ver_el_dashboard(self):
        response = APIClient().get('/api/v1/dashboard/fidelidad/')
        self.assertIn(response.status_code, (401, 403))

    def test_autenticado_puede_ver_el_dashboard(self):
        user = get_user_model().objects.create_user(
            username='tester',
            password='tester',
        )
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.get('/api/v1/dashboard/fidelidad/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['ok'])
        self.assertIn('kpis', response.data['data'])


class EventoFidelidadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('1000'),
        )
        Parametro.objects.update_or_create(
            clave='fidelidad_sellos_meta',
            defaults={'valor': 2, 'descripcion': 'test'},
        )
        Parametro.objects.update_or_create(
            clave='fidelidad_bono_monto',
            defaults={'valor': 100, 'descripcion': 'test'},
        )
        Parametro.objects.update_or_create(
            clave='fidelidad_dias_expiracion',
            defaults={'valor': 30, 'descripcion': 'test'},
        )

    def _pedido(self, cliente, cantidad=1):
        return Pedido.objects.create(
            cliente=cliente,
            libro=self.libro,
            estado=self.estado,
            cantidad=cantidad,
            precio_venta=Decimal('1000'),
        )

    def test_otorgamiento_al_alcanzar_la_meta(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        pedido = self._pedido(cliente, cantidad=2)

        ServicioFidelidad.registrar_compra(pedido)

        tarjeta = cliente.tarjeta_fidelidad
        self.assertEqual(tarjeta.sellos, 0)
        self.assertEqual(tarjeta.bono_saldo, Decimal('100'))
        evento = EventoFidelidad.objects.get(
            tipo=EventoFidelidad.Tipo.OTORGAMIENTO,
        )
        self.assertEqual(evento.tarjeta_id, tarjeta.id)
        self.assertEqual(evento.cantidad, Decimal('100'))
        self.assertEqual(evento.pedido_id, pedido.id)

    def test_bono_se_otorga_y_se_vuelve_a_acumular(self):
        Parametro.objects.update_or_create(
            clave='fidelidad_sellos_meta',
            defaults={'valor': 10, 'descripcion': 'test'},
        )
        Parametro.objects.update_or_create(
            clave='fidelidad_bono_monto',
            defaults={'valor': 5000, 'descripcion': 'test'},
        )
        cliente = Cliente.objects.create(nombre='Cliente fiel')
        for _ in range(10):
            ServicioFidelidad.registrar_compra(self._pedido(cliente))

        tarjeta = cliente.tarjeta_fidelidad
        self.assertEqual(tarjeta.sellos, 0)
        self.assertEqual(tarjeta.bono_saldo, Decimal('5000'))
        self.assertEqual(
            EventoFidelidad.objects.filter(tipo=EventoFidelidad.Tipo.OTORGAMIENTO).count(),
            1,
        )

        pedido_11 = self._pedido(cliente)
        ServicioFidelidad.registrar_compra(pedido_11)
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 1)
        self.assertEqual(tarjeta.bono_saldo, Decimal('5000'))

        pedido_12 = self._pedido(cliente)
        pedido_12.bono_fidelidad_aplicado = Decimal('5000')
        pedido_12.save(update_fields=['bono_fidelidad_aplicado'])
        ServicioFidelidad.aplicar_bono(cliente, Decimal('5000'), pedido=pedido_12)
        ServicioFidelidad.registrar_compra(pedido_12)
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 2)
        self.assertEqual(tarjeta.bono_saldo, Decimal('0'))

    def test_cantidad_que_cruza_meta_otorga_un_bono_por_meta_y_sobrante(self):
        Parametro.objects.update_or_create(
            clave='fidelidad_sellos_meta',
            defaults={'valor': 10, 'descripcion': 'test'},
        )
        Parametro.objects.update_or_create(
            clave='fidelidad_bono_monto',
            defaults={'valor': 5000, 'descripcion': 'test'},
        )
        cliente = Cliente.objects.create(nombre='Cliente multi')
        TarjetaFidelidad.objects.create(cliente=cliente, sellos=9)
        pedido = self._pedido(cliente, cantidad=3)

        ServicioFidelidad.registrar_compra(pedido)

        tarjeta = cliente.tarjeta_fidelidad
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 2)
        self.assertEqual(tarjeta.bono_saldo, Decimal('5000'))
        eventos = EventoFidelidad.objects.filter(
            tarjeta=tarjeta,
            tipo=EventoFidelidad.Tipo.OTORGAMIENTO,
            pedido=pedido,
        )
        self.assertEqual(eventos.count(), 1)
        self.assertEqual(eventos.first().cantidad, Decimal('5000'))

        pedido_grande = self._pedido(cliente, cantidad=20)
        ServicioFidelidad.registrar_compra(pedido_grande)
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 2)
        self.assertEqual(tarjeta.bono_saldo, Decimal('15000'))
        self.assertEqual(
            EventoFidelidad.objects.filter(
                tarjeta=tarjeta,
                tipo=EventoFidelidad.Tipo.OTORGAMIENTO,
                pedido=pedido_grande,
            ).count(),
            2,
        )

    def test_canje_crea_evento(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        TarjetaFidelidad.objects.create(
            cliente=cliente,
            sellos=2,
            bono_saldo=Decimal('100'),
        )
        pedido = self._pedido(cliente)

        descuento = ServicioFidelidad.aplicar_bono(
            cliente,
            Decimal('40'),
            pedido=pedido,
        )

        self.assertEqual(descuento, Decimal('40'))
        evento = EventoFidelidad.objects.get(tipo=EventoFidelidad.Tipo.CANJE)
        self.assertEqual(evento.cantidad, Decimal('40'))
        self.assertEqual(evento.pedido_id, pedido.id)

    def test_expiracion_crea_evento(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        tarjeta = TarjetaFidelidad.objects.create(
            cliente=cliente,
            sellos=3,
            fecha_ultima_compra=timezone.now() - timedelta(days=31),
        )

        self.assertTrue(ServicioFidelidad._expirar_sellos(tarjeta))

        evento = EventoFidelidad.objects.get(
            tipo=EventoFidelidad.Tipo.EXPIRACION,
        )
        self.assertEqual(evento.cantidad, Decimal('3'))
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 0)

    def test_metricas_de_conversion_y_canje(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        pedido = self._pedido(cliente, cantidad=2)
        ServicioFidelidad.registrar_compra(pedido)
        ServicioFidelidad.aplicar_bono(cliente, Decimal('40'), pedido=pedido)

        cliente_expirado = Cliente.objects.create(nombre='Expirado')
        TarjetaFidelidad.objects.create(
            cliente=cliente_expirado,
            sellos=5,
            fecha_ultima_compra=timezone.now() - timedelta(days=31),
        )
        ServicioFidelidad.expirar_tarjetas_inactivas()

        data = dashboard_fidelidad()
        kpis = data['kpis']

        self.assertEqual(kpis['tarjetas_total'], 2)
        self.assertEqual(kpis['tarjetas_convertidas'], 1)
        self.assertEqual(kpis['tasa_conversion_bono'], 50.0)
        self.assertEqual(kpis['bonos_otorgados'], 1)
        self.assertEqual(kpis['monto_bono_otorgado'], 100.0)
        self.assertEqual(kpis['monto_bono_canjeado'], 40.0)
        self.assertEqual(kpis['tasa_canje'], 40.0)
        self.assertEqual(kpis['eventos_expiracion'], 1)

    def test_consultar_fidelidad_no_crea_tarjeta(self):
        cliente = Cliente.objects.create(nombre='Sin tarjeta')

        self.assertIsNone(ServicioFidelidad.obtener_tarjeta(cliente))
        self.assertIsNone(ServicioFidelidad.estado(cliente))
        self.assertFalse(TarjetaFidelidad.objects.filter(cliente=cliente).exists())

    def test_registrar_compra_crea_tarjeta(self):
        cliente = Cliente.objects.create(nombre='Con pedido')
        pedido = self._pedido(cliente)

        self.assertFalse(TarjetaFidelidad.objects.filter(cliente=cliente).exists())

        ServicioFidelidad.registrar_compra(pedido)

        tarjeta = TarjetaFidelidad.objects.get(cliente=cliente)
        self.assertEqual(tarjeta.sellos, 1)
        self.assertEqual(tarjeta.bono_saldo, Decimal('0'))

    def test_limpiar_tarjetas_vacias(self):
        cliente_vacio = Cliente.objects.create(nombre='Vacia')
        TarjetaFidelidad.objects.create(cliente=cliente_vacio)
        cliente_activo = Cliente.objects.create(nombre='Activa')
        tarjeta_activa = TarjetaFidelidad.objects.create(
            cliente=cliente_activo,
            sellos=1,
            fecha_ultima_compra=timezone.now(),
        )

        call_command('limpiar_tarjetas_vacias')

        self.assertFalse(TarjetaFidelidad.objects.filter(cliente=cliente_vacio).exists())
        self.assertTrue(TarjetaFidelidad.objects.filter(pk=tarjeta_activa.pk).exists())


class ExportarIAAgrupadoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.estado_activo = Estado.objects.create(nombre='Pegado', es_final=False)
        cls.libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('1000'),
        )
        cls.cliente = Cliente.objects.create(nombre='Cliente')
        Pedido.objects.create(
            cliente=cls.cliente,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=2,
            precio_venta=Decimal('1000'),
            descuento_aplicado=Decimal('100'),
        )
        Pedido.objects.create(
            cliente=cls.cliente,
            libro=cls.libro,
            estado=cls.estado_activo,
            cantidad=1,
            precio_venta=Decimal('6000'),
            anticipo_recibido=Decimal('2000'),
        )
        MovimientoCaja.objects.create(
            tipo='EGRESO',
            categoria='GASTO_OPERATIVO',
            monto=Decimal('500'),
            concepto='Luz',
        )

    def test_export_rentabilidad_usa_estructura_exacta(self):
        data = exportar_rentabilidad_para_ia()

        self.assertEqual(
            set(data),
            {
                'meta',
                'resumen_financiero',
                'pedidos_activos',
                'metricas_produccion',
                'rentabilidad_por_plan',
                'clientes_en_riesgo',
            },
        )
        self.assertEqual(
            set(data['meta']),
            {'fecha_corte', 'tasa_cambio_usd_cup', 'moneda_base'},
        )
        self.assertEqual(
            set(data['resumen_financiero']),
            {
                'ingresos_devengados',
                'gastos_operativos',
                'utilidad_neta',
                'margen_por_pedido_entregado',
                'flujo_caja_neto',
                'saldo_caja_cup',
                'saldo_caja_usd',
                'saldo_caja_usd_equiv_cup',
                'total_disponible_cup',
                'reserva_divisa_porcentaje',
                'anticipos_pasivos',
                'deuda_clientes',
                'dinero_proyectado',
            },
        )
        self.assertEqual(data['resumen_financiero']['ingresos_devengados'], 1000.0)
        self.assertEqual(data['resumen_financiero']['gastos_operativos'], 500.0)
        self.assertEqual(
            [fila['plan'] for fila in data['rentabilidad_por_plan']],
            ['Base', 'Medio', 'Premium'],
        )
        self.assertEqual(
            set(data['pedidos_activos'][0]),
            {
                'pedido_id',
                'cliente',
                'estado_actual',
                'dias_en_estado',
                'anticipo_pagado',
                'costo_produccion',
                'saldo_pendiente',
                'riesgo_anticipo',
            },
        )

    def test_secciones_estan_agrupadas(self):
        data = secciones_rentabilidad_ia()

        self.assertNotIn('rentabilidad_por_pedido', data)
        self.assertEqual(data['rentabilidad_agrupada']['total_pedidos'], 2)


class DashboardProduccionEntregasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('1000'),
        )
        cls.cliente = Cliente.objects.create(nombre='Cliente')
        pedido = Pedido.objects.create(
            cliente=cls.cliente,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
        )
        Pedido.objects.filter(pk=pedido.pk).update(
            fecha_pedido=timezone.make_aware(
                datetime(2026, 10, 5, 10, 0),
                timezone.get_default_timezone(),
            ),
            fecha_entrega_real=timezone.make_aware(
                datetime(2026, 11, 24, 17, 32),
                timezone.get_default_timezone(),
            ),
        )

    def test_entregados_se_agrupan_por_fecha_entrega_real(self):
        data = dashboard_produccion(date(2026, 10, 1), date(2026, 11, 30))
        filas = data['comportamiento_pedidos_mes']

        self.assertEqual([fila['pedidos'] for fila in filas], [1, 0])
        self.assertEqual([fila['entregados'] for fila in filas], [0, 1])
        self.assertEqual([fila['ingreso_total'] for fila in filas], [1000.0, 0.0])
        self.assertEqual(
            [fila['ingreso_entregados'] for fila in filas], [0.0, 1000.0]
        )


class DashboardResumenLiquidezTests(TestCase):
    def test_liquidez_y_flujo_usan_caja_real(self):
        tasa, _ = tasa_cambio()
        MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria='INGRESO_MANUAL',
            monto=Decimal('1000'),
            moneda='CUP',
            concepto='Venta',
        )
        MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria='INGRESO_MANUAL',
            monto=Decimal('100'),
            moneda='USD',
            concepto='Venta USD',
        )
        MovimientoCaja.objects.create(
            tipo='EGRESO',
            categoria='GASTO_OPERATIVO',
            monto=Decimal('200'),
            moneda='CUP',
            concepto='Luz',
        )

        kpis = dashboard_resumen()['kpis']
        equivalente_usd = Decimal('100') * tasa

        self.assertEqual(kpis['saldo_caja_cup'], 800.0)
        self.assertEqual(kpis['saldo_caja_usd'], 100.0)
        self.assertIn('margen_por_pedido_entregado', kpis)
        self.assertAlmostEqual(
            kpis['saldo_caja_usd_equiv_cup'], float(equivalente_usd), places=2
        )
        self.assertAlmostEqual(
            kpis['total_disponible_cup'],
            float(Decimal('800') + equivalente_usd),
            places=2,
        )
        self.assertAlmostEqual(
            kpis['flujo_caja_neto'],
            float(Decimal('1000') + equivalente_usd - Decimal('200')),
            places=2,
        )

    def test_efectivo_y_tarjeta_usan_ultimo_arqueo(self):
        anterior = CierreCaja.objects.create(
            saldo_sistema=Decimal('1000'),
            efectivo_real=Decimal('1000'),
            diferencia=Decimal('0'),
            transferencia=Decimal('100'),
        )
        reciente = CierreCaja.objects.create(
            saldo_sistema=Decimal('5000'),
            efectivo_real=Decimal('5000'),
            diferencia=Decimal('0'),
            transferencia=Decimal('700'),
        )
        CierreCaja.objects.filter(pk=anterior.pk).update(
            fecha=timezone.make_aware(
                datetime(2026, 11, 20, 10, 0),
                timezone.get_default_timezone(),
            )
        )
        CierreCaja.objects.filter(pk=reciente.pk).update(
            fecha=timezone.make_aware(
                datetime(2026, 11, 24, 17, 0),
                timezone.get_default_timezone(),
            )
        )

        kpis = dashboard_resumen()['kpis']

        self.assertEqual(kpis['efectivo_ultimo_arqueo_cup'], 4300.0)
        self.assertEqual(kpis['tarjeta_ultimo_arqueo_cup'], 700.0)
        self.assertEqual(kpis['total_ultimo_arqueo_cup'], 5000.0)
        self.assertIsNotNone(kpis['fecha_ultimo_arqueo'])

    def test_flujo_dinero_real_incluye_todas_entradas_y_solo_gastos_reales(self):
        MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria='VENTA_DIVISA',
            monto=Decimal('500'),
            moneda='CUP',
            concepto='Venta de divisa',
        )
        MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria='ANTICIPO_CLIENTE',
            monto=Decimal('200'),
            moneda='CUP',
            concepto='Anticipo',
        )
        MovimientoCaja.objects.create(
            tipo='EGRESO',
            categoria='PAGO_PROVEEDOR',
            monto=Decimal('100'),
            moneda='CUP',
            concepto='Proveedor',
        )
        MovimientoCaja.objects.create(
            tipo='EGRESO',
            categoria='COMPRA_MATERIAL',
            monto=Decimal('50'),
            moneda='CUP',
            concepto='Material',
        )
        for categoria in ['TRANSFERENCIA', 'COMPRA_DIVISA', 'AJUSTE_FALTANTE']:
            MovimientoCaja.objects.create(
                tipo='EGRESO',
                categoria=categoria,
                monto=Decimal('999'),
                moneda='CUP',
                concepto='No es gasto real',
            )

        serie = dashboard_resumen()['flujo_dinero_real']
        fila = serie[-1]

        self.assertEqual(fila['entradas'], 700.0)
        self.assertEqual(fila['salidas'], 150.0)

    def test_pedidos_creados_por_mes_usa_ventana_movil_de_12_meses(self):
        estado = Estado.objects.create(nombre='Entregado', es_final=True)
        libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('1000'),
        )
        cliente = Cliente.objects.create(nombre='Cliente')
        fechas = [
            datetime(2024, 5, 20, 10, 0),
            datetime(2025, 5, 12, 10, 0),
            datetime(2025, 12, 15, 10, 0),
            datetime(2026, 1, 10, 10, 0),
            datetime(2026, 9, 5, 10, 0),
            datetime(2026, 9, 20, 10, 0),
            datetime(2026, 10, 10, 10, 0),
            datetime(2026, 12, 15, 10, 0),
        ]
        for fecha in fechas:
            pedido = Pedido.objects.create(
                cliente=cliente,
                libro=libro,
                estado=estado,
                cantidad=1,
                precio_venta=Decimal('1000'),
            )
            Pedido.objects.filter(pk=pedido.pk).update(
                fecha_pedido=timezone.make_aware(
                    fecha, timezone.get_default_timezone()
                )
            )

        filas = dashboard_resumen(
            date(2026, 9, 1), date(2026, 10, 31), incluir_historial=True
        )['pedidos_creados_por_mes']

        self.assertEqual(len(filas), 12)
        self.assertEqual(
            [fila['pedidos'] for fila in filas],
            [0, 1, 1, 0, 0, 0, 0, 0, 0, 0, 2, 1],
        )
        self.assertEqual(filas[6]['2025'], 1)
        self.assertEqual(filas[6]['2024'], 1)


class DashboardPeriodoTests(TestCase):
    def test_periodo_por_defecto_es_anio_actual(self):
        hoy = timezone.localdate()
        desde, hasta, modo = normalizar_periodo()

        self.assertEqual(desde, hoy.replace(month=1, day=1))
        self.assertEqual(hasta, hoy)
        self.assertEqual(modo, 'anual')

    def test_global_no_tiene_fechas_y_rompe_corte(self):
        self.assertEqual(normalizar_periodo(modo='global'), (None, None, 'global'))
        movimiento = MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria='VENTA_DIRECTA',
            monto=Decimal('1000'),
            moneda='CUP',
            concepto='Venta anterior al corte',
        )
        MovimientoCaja.objects.filter(pk=movimiento.pk).update(
            fecha=timezone.make_aware(
                datetime(2026, 3, 10, 10, 0),
                timezone.get_default_timezone(),
            )
        )

        desde = date(2026, 1, 1)
        hasta = date(2026, 12, 31)
        self.assertEqual(
            movimientos_financieros(desde, hasta).count(), 0
        )
        self.assertEqual(
            movimientos_financieros(
                desde, hasta, incluir_historial=True
            ).count(),
            1,
        )

    def test_anual_maquina_cambia_solo_con_la_fecha(self):
        with patch(
            'core.services.timezone.localdate',
            return_value=date(2027, 1, 5),
        ):
            desde, hasta, modo = normalizar_periodo()

        self.assertEqual(desde, date(2027, 1, 1))
        self.assertEqual(hasta, date(2027, 1, 5))
        self.assertEqual(modo, 'anual')

    def test_mes_actual_empieza_el_dia_uno(self):
        with patch(
            'core.services.timezone.localdate',
            return_value=date(2027, 1, 5),
        ):
            desde, hasta, modo = normalizar_periodo(modo='mensual')

        self.assertEqual(desde, date(2027, 1, 1))
        self.assertEqual(hasta, date(2027, 1, 5))
        self.assertEqual(modo, 'mensual')

    def test_semana_actual_empieza_el_lunes(self):
        with patch(
            'core.services.timezone.localdate',
            return_value=date(2027, 1, 7),
        ):
            desde, hasta, modo = normalizar_periodo(modo='semanal')

        self.assertEqual(desde, date(2027, 1, 4))
        self.assertEqual(hasta, date(2027, 1, 7))
        self.assertEqual(modo, 'semanal')

    def test_meta_api_anual_por_defecto(self):
        hoy = timezone.localdate()
        meta = obtener_dashboard_data('resumen')['meta']

        self.assertEqual(meta['desde'], hoy.replace(month=1, day=1).isoformat())
        self.assertEqual(meta['hasta'], hoy.isoformat())
        self.assertEqual(meta['modo'], 'anual')


class DashboardClientesPeriodoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Entregado', es_final=True)
        cls.libro = Book.objects.create(
            titulo='Libro de periodo',
            paginas=100,
            precio=Decimal('1000'),
        )
        cls.cliente_anterior = Cliente.objects.create(nombre='Cliente anterior')
        cls.cliente_actual = Cliente.objects.create(nombre='Cliente actual')

        anterior = Pedido.objects.create(
            cliente=cls.cliente_anterior,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
        )
        actual = Pedido.objects.create(
            cliente=cls.cliente_actual,
            libro=cls.libro,
            estado=cls.estado,
            cantidad=1,
            precio_venta=Decimal('2000'),
        )
        Pedido.objects.filter(pk=anterior.pk).update(
            fecha_pedido=timezone.make_aware(
                datetime(2025, 5, 10, 10, 0),
                timezone.get_default_timezone(),
            )
        )
        Pedido.objects.filter(pk=actual.pk).update(
            fecha_pedido=timezone.make_aware(
                datetime(2026, 5, 10, 10, 0),
                timezone.get_default_timezone(),
            )
        )

    def test_clientes_respeta_el_periodo_anual(self):
        kpis = dashboard_clientes(date(2026, 1, 1), date(2026, 12, 31))['kpis']

        self.assertEqual(kpis['clientes_unicos_total'], 2)
        self.assertEqual(kpis['clientes_nuevos'], 1)
        self.assertEqual(kpis['clientes_recurrentes'], 0)


class BusquedaNormalizadaTests(TestCase):
    def test_normalizar_busqueda_quita_tildes_y_minusculas(self):
        self.assertEqual(normalizar_busqueda('ÁÑO ÉÍÓÚÜ'), 'ano eiouu')

    def test_filtro_ignora_tildes_y_mayusculas(self):
        Book.objects.create(
            titulo='Álbum del ñandú',
            autor='José Pérez',
            paginas=10,
        )
        Book.objects.create(titulo='Otro libro', autor='Ana', paginas=10)

        resultados = Book.objects.annotate(
            busqueda_titulo=expresion_busqueda('titulo'),
            busqueda_autor=expresion_busqueda('autor'),
        ).filter(
            Q(busqueda_titulo__contains=normalizar_busqueda('ALBUM nandu'))
            | Q(busqueda_autor__contains=normalizar_busqueda('JOSE perez'))
        )

        self.assertEqual(
            list(resultados.values_list('titulo', flat=True)),
            ['Álbum del ñandú'],
        )


class ConfiguracionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.usuario = get_user_model().objects.create_user(
            username='admin-config',
            password='clave-segura-123',
        )

    def test_parametros_requiere_autenticacion_y_guarda(self):
        respuesta = self.client.put(
            '/api/v1/configuracion/parametros/',
            {'parametros': [{'clave': 'paginas_por_hoja', 'valor': '5'}]},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 401)

        self.client.force_authenticate(self.usuario)
        respuesta = self.client.put(
            '/api/v1/configuracion/parametros/',
            {'parametros': [{'clave': 'paginas_por_hoja', 'valor': '5'}]},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Parametro.get('paginas_por_hoja'), Decimal('5'))

    def test_banners_admin_lista_inactivos_y_edita(self):
        banner = Banner.objects.create(
            titulo='Viejo',
            activo=False,
            orden=2,
            imagen_url='https://ejemplo.test/banner-viejo.jpg',
        )

        respuesta = self.client.get('/api/v1/configuracion/banners/?todos=1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['data']['banners'][0]['titulo'], 'Viejo')
        self.assertEqual(respuesta.data['data']['banners'][0]['imagen'], 'https://ejemplo.test/banner-viejo.jpg')

        respuesta = self.client.patch(
            f'/api/v1/configuracion/banners/{banner.id}/',
            {'titulo': 'Nuevo', 'imagen_url': 'https://ejemplo.test/banner-nuevo.jpg'},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 401)

        self.client.force_authenticate(self.usuario)
        respuesta = self.client.patch(
            f'/api/v1/configuracion/banners/{banner.id}/',
            {
                'titulo': 'Nuevo',
                'activo': 'true',
                'orden': '5',
                'imagen_url': 'https://ejemplo.test/banner-nuevo.jpg',
            },
            format='json',
        )
        self.assertEqual(respuesta.status_code, 200)
        banner.refresh_from_db()
        self.assertEqual(banner.titulo, 'Nuevo')
        self.assertTrue(banner.activo)
        self.assertEqual(banner.orden, 5)
        self.assertEqual(banner.imagen_url, 'https://ejemplo.test/banner-nuevo.jpg')

        respuesta = self.client.post(
            '/api/v1/configuracion/banners/',
            {
                'titulo': 'Con URL',
                'activo': 'true',
                'orden': '1',
                'imagen_url': 'https://ejemplo.test/banner-nuevo-2.jpg',
            },
            format='json',
        )
        self.assertEqual(respuesta.status_code, 201)
        self.assertTrue(Banner.objects.filter(titulo='Con URL').exists())


class CatalogoOcultoTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.visible = Book.objects.create(
            titulo='Libro visible',
            autor='Autor Visible',
            paginas=120,
            precio=Decimal('1000'),
            imagen_base='https://ejemplo.test/visible.jpg',
        )
        self.oculto = Book.objects.create(
            titulo='Libro oculto',
            autor='Autor Oculto',
            paginas=120,
            precio=Decimal('1000'),
            imagen_base='https://ejemplo.test/oculto.jpg',
            oculto_catalogo=True,
        )

    def test_catalogo_publico_excluye_libros_ocultos(self):
        respuesta = self.client.get('/api/v1/catalogo/')
        self.assertEqual(respuesta.status_code, 200)
        titulos = [libro['titulo'] for libro in respuesta.data['data']]
        self.assertIn(self.visible.titulo, titulos)
        self.assertNotIn(self.oculto.titulo, titulos)

    def test_detalle_publico_de_libro_oculto_da_404(self):
        respuesta = self.client.get(f'/api/v1/catalogo/libros/{self.oculto.id}/')
        self.assertEqual(respuesta.status_code, 404)

    def test_recomendaciones_excluyen_libros_ocultos(self):
        respuesta = self.client.get(
            f'/api/v1/catalogo/libros/{self.visible.id}/recomendaciones/'
        )
        self.assertEqual(respuesta.status_code, 200)
        titulos = [libro['titulo'] for libro in respuesta.data['data']]
        self.assertNotIn(self.oculto.titulo, titulos)

    def test_api_interna_puede_ocultar_libro(self):
        usuario = get_user_model().objects.create_user(
            username='admin-libros',
            password='clave-segura-123',
        )
        self.client.force_authenticate(usuario)
        respuesta = self.client.patch(
            f'/api/v1/libros/{self.visible.id}/',
            {'oculto_catalogo': 'true'},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 200)
        self.visible.refresh_from_db()
        self.assertTrue(self.visible.oculto_catalogo)


class DashboardFlujoCajaProyectadoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hoy = date(2026, 11, 29)
        self._parametro('Tasa_cambio', Decimal('1000'))
        self._parametro('gasto_operativo_fijo_mensual', Decimal('400'))
        self._parametro('sueldo_dueno', Decimal('0'))
        for clave in (
            'precio_papel_paquete',
            'precio_tinta_litro',
            'precio_pegamento',
            'precio_esquineros_paquete_usd',
            'precio_cantos_pintados',
            'precio_portada',
            'precio_encuadernacion',
            'precio_encuadernacion_grueso',
            'electricidad_mensual',
        ):
            self._parametro(clave, Decimal('0'))
        self._parametro('precio_diseno', Decimal('0'))

    @staticmethod
    def _parametro(clave, valor):
        Parametro.objects.update_or_create(
            clave=clave,
            defaults={'valor': Decimal(str(valor))},
        )

    @staticmethod
    def _momento(fecha):
        return timezone.make_aware(
            datetime(fecha.year, fecha.month, fecha.day, 12, 0),
            timezone.get_default_timezone(),
        )

    def test_proyeccion_clasifica_entradas_salidas_y_saldos(self):
        CierreCaja.objects.create(
            saldo_sistema=Decimal('1000'),
            efectivo_real=Decimal('1000'),
            diferencia=Decimal('0'),
            transferencia=Decimal('0'),
        )
        self._parametro('electricidad_mensual', Decimal('100'))
        estado_anticipo = Estado.objects.create(nombre='Pendiente a Anticipo')
        estado_taller = Estado.objects.create(nombre='Listo para Entregar')
        estado_produccion = Estado.objects.create(nombre='Pendiente a impresión')
        libro = Book.objects.create(
            titulo='Libro flujo de caja',
            paginas=100,
            precio=Decimal('1000'),
        )
        cliente = Cliente.objects.create(nombre='Cliente flujo')

        Pedido.objects.create(
            cliente=cliente,
            libro=libro,
            estado=estado_anticipo,
            cantidad=1,
            precio_venta=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=8),
        )
        Pedido.objects.create(
            cliente=cliente,
            libro=libro,
            estado=estado_taller,
            cantidad=1,
            precio_venta=Decimal('1000'),
            anticipo_recibido=Decimal('500'),
            fecha_entrega_prometida=self.hoy + timedelta(days=8),
        )
        pedido_produccion = Pedido.objects.create(
            cliente=cliente,
            libro=libro,
            estado=estado_produccion,
            cantidad=1,
            precio_venta=Decimal('1000'),
            anticipo_recibido=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=20),
        )
        Pedido.objects.filter(pk=pedido_produccion.pk).update(
            fecha_pedido=self._momento(self.hoy)
        )

        proveedor = Proveedor.objects.create(
            nombre='Imprenta de prueba',
            tipo='IMPRENTA_PORTADA',
        )
        servicio = ServicioExterno.objects.create(
            pedido=pedido_produccion,
            proveedor=proveedor,
            tipo='PORTADA',
            monto=Decimal('200'),
            estado='SOLICITADO',
        )
        ServicioExterno.objects.filter(pk=servicio.pk).update(
            fecha_solicitud=self._momento(self.hoy + timedelta(days=14))
        )

        with patch(
            'core.services.timezone.localdate',
            return_value=self.hoy,
        ):
            data = proyeccion_flujo_caja_4_semanas()

        semanas = data['semanas']
        self.assertEqual(len(semanas), 4)
        self.assertEqual(semanas[0]['desde'], self.hoy.isoformat())
        self.assertEqual(semanas[3]['hasta'], (self.hoy + timedelta(days=27)).isoformat())
        self.assertEqual(semanas[0]['materiales_cup'], 0.0)
        self.assertEqual(semanas[0]['electricidad_cup'], 100.0)
        self.assertEqual([s['electricidad_cup'] for s in semanas[1:]], [0.0, 0.0, 0.0])
        self.assertEqual(data['kpis']['electricidad_4_semanas_cup'], 100.0)
        self.assertEqual(semanas[0]['gastos_fijos_cup'], 100.0)
        self.assertEqual(semanas[0]['flujo_neto_cup'], -200.0)
        self.assertEqual(semanas[0]['saldo_acumulado_cup'], 800.0)
        self.assertEqual(semanas[1]['anticipos_cup'], 500.0)
        self.assertEqual(semanas[1]['liquidaciones_cup'], 500.0)
        self.assertEqual(semanas[1]['saldo_acumulado_cup'], 1700.0)
        self.assertEqual(semanas[2]['proveedores_cup'], 200.0)
        self.assertEqual(semanas[2]['saldo_acumulado_cup'], 1400.0)
        self.assertEqual(semanas[3]['saldo_acumulado_cup'], 1300.0)
        self.assertEqual(data['kpis']['saldo_inicial_cup'], 1000.0)
        self.assertEqual(data['kpis']['saldo_final_cup'], 1300.0)
        self.assertEqual(data['kpis']['entradas_4_semanas_cup'], 1000.0)
        self.assertEqual(data['kpis']['salidas_4_semanas_cup'], 700.0)
        self.assertFalse(data['kpis']['riesgo_liquidez'])

    def test_marca_riesgo_cuando_saldo_cae_debajo_de_cero(self):
        CierreCaja.objects.create(
            saldo_sistema=Decimal('50'),
            efectivo_real=Decimal('50'),
            diferencia=Decimal('0'),
            transferencia=Decimal('0'),
        )

        with patch(
            'core.services.timezone.localdate',
            return_value=self.hoy,
        ):
            data = proyeccion_flujo_caja_4_semanas()

        self.assertTrue(data['kpis']['riesgo_liquidez'])
        self.assertEqual(data['kpis']['semana_riesgo'], 'Semana 1')
        self.assertEqual(data['kpis']['saldo_minimo_cup'], -350.0)
        self.assertTrue(data['semanas'][0]['riesgo_liquidez'])
        self.assertLess(data['semanas'][0]['saldo_acumulado_cup'], 0)

    def test_endpoint_devuelve_cuatro_semanas(self):
        usuario = get_user_model().objects.create_user(
            username='admin-flujo',
            password='clave-segura-123',
        )
        cliente_api = APIClient()
        cliente_api.force_authenticate(usuario)

        respuesta = cliente_api.get('/api/v1/dashboard/flujo-caja-proyectado/')

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.data['ok'])
        self.assertEqual(len(respuesta.data['data']['semanas']), 4)

    def test_nomina_proyectada_incluye_todos_los_empleados_activos_y_bonos(self):
        gerente = Empleado.objects.create(
            nombre='Gerente de prueba',
            cargo='GERENTE',
            salario_base=Decimal('20000'),
            activo=True,
        )
        Empleado.objects.create(
            nombre='Operario de prueba',
            cargo='OPERARIO',
            salario_base=Decimal('10000'),
            activo=True,
        )
        Empleado.objects.create(
            nombre='Ayudante inactivo',
            cargo='AYUDANTE',
            salario_base=Decimal('999999'),
            activo=False,
        )
        PagoNomina.objects.create(
            empleado=gerente,
            tipo='SALARIO',
            fecha=date(2026, 11, 15),
            mes_correspondiente='Noviembre 2026',
            monto_pagado=Decimal('500'),
            moneda='CUP',
            notas='Bono de producción',
        )
        PagoNomina.objects.create(
            empleado=gerente,
            tipo='UTILIDADES',
            fecha=date(2026, 11, 16),
            mes_correspondiente='Noviembre 2026',
            monto_pagado=Decimal('1000'),
            moneda='CUP',
            notas='Bono excluido',
        )
        PagoNomina.objects.create(
            empleado=gerente,
            tipo='SALARIO',
            fecha=date(2026, 10, 15),
            mes_correspondiente='Octubre 2026',
            monto_pagado=Decimal('700'),
            moneda='CUP',
            notas='Bono de otro mes',
        )

        with patch(
            'core.services.timezone.localdate',
            return_value=self.hoy,
        ):
            data = proyeccion_flujo_caja_4_semanas()

        self.assertEqual(data['meta']['nomina_mensual_cup'], 30500.0)
        self.assertEqual(data['meta']['nomina_semanal_cup'], 30500.0)
        self.assertEqual(data['meta']['bonos_adicionales_mensuales_cup'], 500.0)
        self.assertEqual(
            data['meta']['origen_nomina'],
            'salarios_empleados_activos_mas_bonos',
        )
        self.assertEqual(data['kpis']['nomina_4_semanas_cup'], 30500.0)
        self.assertEqual(
            [semana['nomina_cup'] for semana in data['semanas']],
            [0.0, 0.0, 0.0, 30500.0],
        )
        self.assertEqual(
            sum(semana['nomina_cup'] for semana in data['semanas']),
            float(
                Empleado.objects.filter(activo=True).aggregate(
                    total=Sum('salario_base')
                )['total']
                + Decimal('500')
            ),
        )

    def _preparar_materiales_proyeccion(self):
        valores = {
            'gasto_operativo_fijo_mensual': Decimal('0'),
            'paginas_por_hoja': Decimal('4'),
            'hojas_por_paquete': Decimal('500'),
            'precio_papel_paquete': Decimal('1000'),
            'rinde_tinta_paginas': Decimal('1000'),
            'precio_tinta_litro': Decimal('10000'),
            'rinde_pegamento_lomos': Decimal('1'),
            'precio_pegamento': Decimal('5000'),
            'esquineros_por_libro': Decimal('4'),
            'esquineros_por_paquete': Decimal('100'),
            'precio_esquineros_paquete_usd': Decimal('6'),
            'electricidad_mensual': Decimal('0'),
            'precio_diseno': Decimal('0'),
            'precio_portada': Decimal('1120.40'),
            'precio_encuadernacion': Decimal('0'),
            'precio_encuadernacion_grueso': Decimal('0'),
            'precio_cantos_pintados': Decimal('0'),
        }
        for clave, valor in valores.items():
            self._parametro(clave, valor)
        Material.objects.create(
            nombre='Hojas',
            unidad_medida='paquete',
            stock_actual=Decimal('2'),
            costo_promedio=Decimal('1000'),
        )
        self.tinta = Material.objects.create(
            nombre='Tinta',
            unidad_medida='litro',
            stock_actual=Decimal('1'),
            costo_promedio=Decimal('10000'),
        )
        Material.objects.create(
            nombre='Pegamento',
            unidad_medida='pomo',
            stock_actual=Decimal('2'),
            costo_promedio=Decimal('5000'),
        )
        Material.objects.create(
            nombre='Esquineros',
            unidad_medida='unidad',
            stock_actual=Decimal('10'),
            costo_promedio=Decimal('60'),
        )

    def test_materiales_solo_cubren_pedidos_que_se_entregan_en_cuatro_semanas(self):
        self._preparar_materiales_proyeccion()
        estado = Estado.objects.create(nombre='Pendiente a impresión')
        cliente = Cliente.objects.create(nombre='Cliente materiales')
        libro_corto = Book.objects.create(titulo='Libro corto', paginas=100, precio=Decimal('1000'))
        libro_largo = Book.objects.create(titulo='Libro largo', paginas=1000, precio=Decimal('1000'))

        pedido_cubierto = Pedido.objects.create(
            cliente=cliente,
            libro=libro_corto,
            estado=estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=10),
        )
        pedido_con_falta = Pedido.objects.create(
            cliente=cliente,
            libro=libro_largo,
            estado=estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=20),
            lleva_esquineros=True,
        )
        Pedido.objects.create(
            cliente=cliente,
            libro=libro_largo,
            estado=estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=40),
        )

        with patch(
            'core.services.timezone.localdate',
            return_value=self.hoy,
        ):
            data = proyeccion_flujo_caja_4_semanas()

        detalle = data['materiales_detalle']
        self.assertEqual(data['kpis']['pedidos_materiales_revisados'], 2)
        self.assertEqual(data['kpis']['pedidos_con_material_faltante'], 1)
        self.assertEqual(data['kpis']['materiales_4_semanas_cup'], 1000.0)
        self.assertEqual(detalle['total_faltante_cup'], 1000.0)
        self.assertEqual(
            [item['pedido_id'] for item in detalle['pedidos']],
            [pedido_cubierto.id, pedido_con_falta.id],
        )
        self.assertEqual(detalle['pedidos'][0]['material_faltante_cup'], 0.0)
        self.assertEqual(detalle['pedidos'][1]['material_faltante_cup'], 1000.0)
        tinta = next(
            item for item in detalle['pedidos'][1]['materiales']
            if item['clave'] == 'tinta'
        )
        self.assertAlmostEqual(tinta['requerido'], 1.0)
        self.assertAlmostEqual(tinta['stock_aplicado'], 0.9)
        self.assertAlmostEqual(tinta['falta'], 0.1)
        self.assertEqual(tinta['costo_falta_cup'], 1000.0)

        alerta = data['inventario_alerta']
        self.assertFalse(data['kpis']['materiales_stock_suficiente'])
        self.assertEqual(data['kpis']['pedidos_en_taller'], 3)
        self.assertEqual(data['kpis']['pedidos_en_taller_con_falta'], 2)
        self.assertEqual(data['kpis']['compras_materiales_necesarias_cup'], 16000.0)
        self.assertTrue(alerta['necesita_comprar'])
        self.assertEqual(alerta['total_a_comprar_cup'], 16000.0)
        self.assertEqual(len(alerta['pedidos_afectados']), 2)
        self.assertEqual(alerta['materiales_faltantes'][0]['clave'], 'tinta')
        self.assertAlmostEqual(alerta['materiales_faltantes'][0]['cantidad'], 1.1)

    def test_materiales_ya_consumidos_no_se_vuelven_a_comprar(self):
        self._preparar_materiales_proyeccion()
        estado = Estado.objects.create(nombre='Pendiente a impresión')
        cliente = Cliente.objects.create(nombre='Cliente consumo previo')
        libro = Book.objects.create(titulo='Libro consumo previo', paginas=100, precio=Decimal('1000'))
        pedido = Pedido.objects.create(
            cliente=cliente,
            libro=libro,
            estado=estado,
            cantidad=1,
            precio_venta=Decimal('1000'),
            fecha_entrega_prometida=self.hoy + timedelta(days=7),
        )
        MovimientoInventario.objects.create(
            material=self.tinta,
            tipo='SALIDA',
            cantidad=Decimal('0.1'),
            costo_unitario=Decimal('10000'),
            pedido=pedido,
            motivo='Consumo previo de tinta',
        )

        with patch(
            'core.services.timezone.localdate',
            return_value=self.hoy,
        ):
            data = proyeccion_flujo_caja_4_semanas()

        detalle = data['materiales_detalle']['pedidos'][0]
        tinta = next(item for item in detalle['materiales'] if item['clave'] == 'tinta')
        self.assertEqual(data['kpis']['materiales_4_semanas_cup'], 0.0)
        self.assertEqual(detalle['material_faltante_cup'], 0.0)
        self.assertAlmostEqual(tinta['ya_consumido'], 0.1)
        self.assertEqual(tinta['stock_aplicado'], 0.0)
        self.assertEqual(tinta['falta'], 0.0)
        self.assertTrue(data['kpis']['materiales_stock_suficiente'])
        self.assertEqual(data['kpis']['compras_materiales_necesarias_cup'], 0.0)
        self.assertFalse(data['inventario_alerta']['necesita_comprar'])
        self.assertEqual(data['inventario_alerta']['materiales_faltantes'], [])


class GenerarRecomendacionesFinancierasTests(TestCase):
    def _resumen(self, margen=Decimal('45'), ingresos=Decimal('10000')):
        return {
            'kpis': {
                'margen_operativo': float(margen),
                'ingresos_caja_mes': float(ingresos),
            }
        }

    def _proyeccion(self, nomina=Decimal('10000'), saldo_minimo=Decimal('35000')):
        return {
            'meta': {
                'origen_saldo_inicial': 'arqueo',
                'nomina_mensual_cup': float(nomina),
            },
            'kpis': {'saldo_minimo_cup': float(saldo_minimo)},
        }

    def _utilidad(self, disponible=Decimal('8000')):
        return {
            'utilidad_retirable': float(disponible),
            'efectivo': {'total_cup': 100000.0},
            'obligaciones': {'total_con_reserva': 60000.0},
            'utilidad_acumulada': {'total': 20000.0},
        }

    def test_calculo_base_de_recomendaciones(self):
        with patch.object(
            ServicioUtilidadRetirable,
            'calcular',
            return_value=self._utilidad(),
        ):
            data = generar_recomendaciones_financieras(
                resumen=self._resumen(),
                proyeccion=self._proyeccion(),
            )

        self.assertEqual(data['sueldos']['monto_sugerido'], 1000.0)
        self.assertIn('10%', data['sueldos']['recomendacion'])
        self.assertEqual(data['marketing']['monto_sugerido'], 500.0)
        self.assertIn('5%', data['marketing']['recomendacion'])
        self.assertEqual(data['utilidades']['monto_sugerido'], 4000.0)
        self.assertIn('50%', data['utilidades']['recomendacion'])
        for bloque in data.values():
            self.assertEqual(bloque['nivel_confianza'], 'alta')
            self.assertTrue(bloque['justificacion'])

    def test_porcentajes_altos_cuando_hay_mayorholgura(self):
        with patch.object(
            ServicioUtilidadRetirable,
            'calcular',
            return_value=self._utilidad(Decimal('0')),
        ):
            data = generar_recomendaciones_financieras(
                resumen=self._resumen(Decimal('55'), Decimal('20000')),
                proyeccion=self._proyeccion(saldo_minimo=Decimal('45000')),
            )

        self.assertEqual(data['sueldos']['monto_sugerido'], 1500.0)
        self.assertIn('15%', data['sueldos']['recomendacion'])
        self.assertEqual(data['marketing']['monto_sugerido'], 2000.0)
        self.assertIn('10%', data['marketing']['recomendacion'])
        self.assertEqual(data['utilidades']['monto_sugerido'], 0.0)
        self.assertIn('No puedes retirar', data['utilidades']['recomendacion'])

    def test_recomendaciones_negativas(self):
        with patch.object(
            ServicioUtilidadRetirable,
            'calcular',
            return_value=self._utilidad(Decimal('0')),
        ):
            data = generar_recomendaciones_financieras(
                resumen=self._resumen(Decimal('30'), Decimal('5000')),
                proyeccion=self._proyeccion(saldo_minimo=Decimal('20000')),
            )

        for bloque in data.values():
            self.assertEqual(bloque['monto_sugerido'], 0.0)
            self.assertIn('No', bloque['recomendacion'])


class RecomendacionesFinancierasApiTests(TestCase):
    def test_anonimo_no_puede_ver_recomendaciones(self):
        response = APIClient().get('/api/v1/dashboard/recomendaciones/')
        self.assertIn(response.status_code, (401, 403))

    def test_endpoint_devuelve_tres_bloques(self):
        user = get_user_model().objects.create_user(
            username='recomendaciones',
            password='recomendaciones',
        )
        client = APIClient()
        client.force_authenticate(user=user)
        esperado = {
            'sueldos': {
                'recomendacion': 'Puedes aumentar la nómina.',
                'monto_sugerido': 1000.0,
                'justificacion': 'Saldo suficiente.',
                'nivel_confianza': 'alta',
            },
            'marketing': {
                'recomendacion': 'Puedes invertir en marketing.',
                'monto_sugerido': 500.0,
                'justificacion': 'Margen suficiente.',
                'nivel_confianza': 'alta',
            },
            'utilidades': {
                'recomendacion': 'Puedes retirar utilidades.',
                'monto_sugerido': 4000.0,
                'justificacion': 'Utilidad disponible.',
                'nivel_confianza': 'alta',
            },
        }

        with patch(
            'api.v1.views.generar_recomendaciones_financieras',
            return_value=esperado,
        ) as generar:
            response = client.get(
                '/api/v1/dashboard/recomendaciones/?modo=global'
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['ok'])
        self.assertEqual(set(response.data['data']), {'sueldos', 'marketing', 'utilidades'})
        generar.assert_called_once_with(
            desde=None,
            hasta=None,
            incluir_historial=True,
        )


class ResumenParaIATests(TestCase):
    def _resumen(self):
        return {
            'meta': {
                'desde': '2026-01-01',
                'hasta': '2026-11-29',
                'modo': 'anual',
            },
            'kpis': {
                'saldo_caja_cup': 100000.0,
                'saldo_caja_usd': 80.0,
                'saldo_caja_usd_equiv_cup': 78000.0,
                'total_disponible_cup': 178000.0,
                'efectivo_ultimo_arqueo_cup': 90000.0,
                'tarjeta_ultimo_arqueo_cup': 40000.0,
                'fecha_ultimo_arqueo': '2026-11-28',
                'margen_operativo': 31.5,
                'ingresos_caja_mes': 404126.01,
                'deuda_clientes': 1000.0,
                'dinero_proyectado': 91302.0,
            },
            'recomendaciones': {
                'sueldos': {
                    'recomendacion': 'Puedes aumentar la nómina.',
                    'monto_sugerido': 4000.0,
                    'justificacion': 'Saldo suficiente.',
                    'nivel_confianza': 'alta',
                },
                'marketing': {
                    'recomendacion': 'No aumentes marketing.',
                    'monto_sugerido': 0.0,
                    'justificacion': 'Margen bajo.',
                    'nivel_confianza': 'alta',
                },
                'utilidades': {
                    'recomendacion': 'Puedes retirar utilidades.',
                    'monto_sugerido': 45651.0,
                    'justificacion': 'Utilidad disponible.',
                    'nivel_confianza': 'alta',
                },
            },
        }

    def _proyeccion(self):
        return {
            'meta': {
                'origen_saldo_inicial': 'arqueo',
                'fecha_ultimo_arqueo': '2026-11-28',
                'origen_nomina': 'salarios_empleados_activos_mas_bonos',
                'nomina_mensual_cup': 40000.0,
                'nomina_semanal_cup': 10000.0,
                'bonos_adicionales_mensuales_cup': 0.0,
                'gasto_fijo_mensual_cup': 23143.0,
                'origen_gastos_fijos': 'historico_30_dias',
            },
            'kpis': {
                'saldo_inicial_cup': 178002.0,
                'saldo_minimo_cup': 141280.5,
                'saldo_final_cup': 169804.0,
                'entradas_4_semanas_cup': 100000.0,
                'salidas_4_semanas_cup': 142423.0,
                'flujo_neto_4_semanas_cup': -8198.0,
                'riesgo_liquidez': False,
                'semana_riesgo': None,
                'electricidad_4_semanas_cup': 1000.0,
            },
            'inventario_alerta': {
                'necesita_comprar': False,
                'pedidos_en_taller': 49,
                'pedidos_con_falta': 0,
                'total_a_comprar_cup': 0.0,
            },
        }

    def _utilidad(self):
        return {
            'utilidad_retirable': 91302.0,
            'efectivo': {
                'saldo_cup': 99602.0,
                'saldo_usd': 80.0,
                'tasa_cambio': 980.0,
                'total_cup': 178002.0,
            },
            'obligaciones': {
                'deuda_proveedores': 57200.0,
                'salarios_pendientes': 0.0,
                'gasto_fijo_mensual': 57800.0,
                'total': 57800.0,
                'reserva_porcentaje': 50.0,
                'reserva': 28900.0,
                'total_con_reserva': 86700.0,
            },
            'utilidad_acumulada': {'total': 177408.14},
        }

    def test_calculo_del_fondo_minimo_y_prompt(self):
        resumen = self._resumen()
        data = resumen_para_ia(
            resumen=resumen,
            proyeccion=self._proyeccion(),
            utilidad=self._utilidad(),
            tasa=Decimal('1000'),
            advertencia_tasa='',
        )

        fondo = data['fondo_minimo']
        self.assertEqual(fondo['fondo_por_nomina_3x_cup'], 120000.0)
        self.assertEqual(fondo['fondo_operativo_3_meses_cup'], 192429.0)
        self.assertEqual(fondo['fondo_integral_con_obligaciones_cup'], 279129.0)
        self.assertEqual(fondo['brecha_operativa_cup'], 14427.0)
        self.assertEqual(fondo['brecha_integral_cup'], 101127.0)
        self.assertFalse(fondo['alcanza_fondo_operativo'])
        self.assertEqual(
            data['costos_mensuales']['costo_fijo_total_mensual_cup'], 64143.0
        )
        self.assertEqual(data['recomendaciones'], resumen['recomendaciones'])
        self.assertIn('Actua como asesor financiero', data['prompt_para_ia'])
        self.assertIn('$192,429.00', data['prompt_para_ia'])
        self.assertIn('$279,129.00', data['prompt_para_ia'])
        self.assertIn('Fondo operativo minimo', data['prompt_para_ia'])

    def test_exportar_ia_solo_datos_del_dashboard(self):
        resumen = self._resumen()
        with patch(
            'core.views.tasa_cambio',
            return_value=(Decimal('1000'), ''),
        ), patch(
            'core.views.dashboard_resumen',
            return_value=resumen,
        ), patch(
            'core.views.dashboard_finanzas',
            return_value={'kpis': {}},
        ), patch(
            'core.views.proyeccion_flujo_caja_4_semanas',
            return_value=self._proyeccion(),
        ), patch(
            'core.views.dashboard_produccion',
            return_value={},
        ), patch(
            'core.views.dashboard_clientes',
            return_value={},
        ), patch(
            'core.views.dashboard_fidelidad',
            return_value={},
        ), patch(
            'core.views.dashboard_leads',
            return_value={},
        ):
            response = self.client.get('/exportar-ia/')

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(
            set(payload['dashboard']),
            {
                'resumen',
                'finanzas',
                'flujo_caja_proyectado',
                'produccion',
                'clientes',
                'fidelidad',
                'leads',
            },
        )
        self.assertEqual(payload['dashboard']['resumen'], resumen)
        self.assertNotIn('resumen_para_ia', payload)
        self.assertNotIn('fondo_minimo', payload)
        self.assertIn('explicaciones', payload)
        self.assertIn('resumen', payload['explicaciones'])


class OficinaBriefingTests(TestCase):
    def _datos(self):
        return {
            'resumen': {
                'kpis': {
                    'saldo_caja_cup': 100000.0,
                    'total_disponible_cup': 120000.0,
                    'utilidades_operativas': 30000.0,
                    'margen_operativo': 25.0,
                    'gastos_operativos': 90000.0,
                    'deuda_clientes': 5000.0,
                    'dinero_proyectado': 115000.0,
                    'total_pedidos': 40,
                    'clientes_unicos': 20,
                    'ingresos_operativos': 120000.0,
                    'ventas_operativas': 110000.0,
                },
            },
            'finanzas': {
                'kpis': {
                    'total_ingresos': 80000.0,
                    'total_gastos': 60000.0,
                    'utilidades': 20000.0,
                    'pendientes_por_cobrar': 5000.0,
                    'pasivos': 12000.0,
                    'liquidez_estado': 'perfecta',
                    'liquidez_mensaje': 'Todo en orden.',
                },
            },
            'flujo': {
                'kpis': {
                    'saldo_inicial_cup': 100000.0,
                    'saldo_final_cup': 95000.0,
                    'saldo_minimo_cup': 90000.0,
                    'entradas_4_semanas_cup': 50000.0,
                    'salidas_4_semanas_cup': 55000.0,
                    'flujo_neto_4_semanas_cup': -5000.0,
                    'riesgo_liquidez': False,
                    'semana_riesgo': None,
                    'materiales_4_semanas_cup': 10000.0,
                },
            },
            'produccion': {
                'kpis': {
                    'pedidos_estancados': 2,
                    'lead_time_dias': 8.5,
                    'capacidad_semanal': 30.0,
                },
                'tiempos_por_estado': [],
                'pedidos_estancados_data': [
                    {
                        'referencia': '#1',
                        'estado': 'Pendiente a Carátula',
                        'dias': 12,
                    },
                ],
                'materiales_criticos': [
                    {
                        'material': 'Tinta',
                        'faltante': 4,
                        'unidad': 'pomo',
                        'estado': 'ALERTA',
                    },
                ],
            },
            'clientes': {
                'kpis': {
                    'clientes_en_riesgo': 1,
                    'clientes_vip': 3,
                },
                'clientes_vip_lista': [],
                'clientes_riesgo_lista': [
                    {'nombre': 'Ana', 'dias_sin_comprar': 60},
                ],
            },
            'fidelidad': {
                'kpis': {
                    'clientes_con_bono': 2,
                    'bono_pendiente_total': 500.0,
                },
                'clientes_riesgo_lista': [],
                'bonos_pendientes_lista': [],
            },
        }

    def test_genera_cuatro_agentes_con_prioridad(self):
        def respuesta(_, user_prompt):
            if 'agente CFO' in user_prompt:
                return json.dumps({'mensaje': 'Caja sana.', 'prioridad': 'baja'})
            if 'agente COO' in user_prompt:
                return json.dumps({'mensaje': 'Cuello de botella.', 'prioridad': 'alta'})
            if 'agente CMO' in user_prompt:
                return json.dumps({'mensaje': 'Campana de recuperacion.', 'prioridad': 'media'})
            return '```json\n{"mensaje": "Vision general.", "prioridad": "alta"}\n```'

        with patch('core.oficina._recopilar_datos', return_value=self._datos()), \
                patch('core.oficina._llamar_openrouter', side_effect=respuesta):
            agentes = generar_briefing_oficina()

        self.assertEqual([a['rol'] for a in agentes], ['CFO', 'COO', 'CMO', 'CEO'])
        self.assertEqual(agentes[0]['mensaje'], 'Caja sana.')
        self.assertEqual(agentes[1]['prioridad'], 'alta')
        self.assertEqual(agentes[3]['mensaje'], 'Vision general.')

    def test_usa_fallback_si_openrouter_falla(self):
        with patch('core.oficina._recopilar_datos', return_value=self._datos()), \
                patch(
                    'core.oficina._llamar_openrouter',
                    side_effect=ErrorOficina('sin ia'),
                ):
            agentes = generar_briefing_oficina()

        self.assertEqual(len(agentes), 4)
        for agente in agentes:
            self.assertTrue(agente['mensaje'].startswith('Analisis automatico:'))
            self.assertIn(agente['prioridad'], ('alta', 'media', 'baja'))

    def test_endpoint_oficina_devuelve_lista(self):
        usuario = get_user_model().objects.create_user(
            username='oficina', password='clave'
        )
        cliente = APIClient()
        cliente.force_authenticate(user=usuario)
        agentes = [
            {'rol': 'CFO', 'mensaje': 'ok', 'prioridad': 'baja'},
        ]
        with patch(
            'api.v1.views.generar_briefing_oficina', return_value=agentes
        ):
            response = cliente.get('/api/v1/oficina/briefing/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['ok'])
        self.assertEqual(response.data['data'], agentes)

    def test_chat_enruta_la_pregunta_al_agente_correcto(self):
        capturado = {}

        def respuesta(system_prompt, user_prompt):
            capturado['system'] = system_prompt
            capturado['user'] = user_prompt
            return 'Puedes retirar 91302 CUP.'

        with patch('core.oficina._recopilar_datos', return_value=self._datos()), \
                patch('core.oficina._llamar_openrouter', side_effect=respuesta):
            salida = generar_respuesta_oficina(
                '¿Cuanto dinero puedo retirar sin afectar la operacion?'
            )

        self.assertEqual(salida['rol'], 'CFO')
        self.assertEqual(salida['mensaje'], 'Puedes retirar 91302 CUP.')
        self.assertEqual(salida['modo'], 'ia')
        self.assertIsNone(salida['error_ia'])
        self.assertIn('CFO', capturado['system'])
        self.assertIn('retirar', capturado['user'])

    def test_chat_fallback_expone_el_motivo(self):
        def falla(*_args, **_kwargs):
            raise ErrorOficina(
                'sin red', codigo='red', detalle='timed out'
            )

        with patch('core.oficina._recopilar_datos', return_value=self._datos()), \
                patch('core.oficina._llamar_openrouter', side_effect=falla):
            salida = generar_respuesta_oficina('¿Cuanto puedo retirar?')

        self.assertEqual(salida['rol'], 'CFO')
        self.assertEqual(salida['modo'], 'fallback')
        self.assertIn('No se pudo conectar con OpenRouter', salida['error_ia'])
        self.assertEqual(salida['error_detalle'], 'timed out')
        self.assertNotIn('Analisis automatico:', salida['mensaje'])

    def test_fallback_ceo_no_repite_prefijo(self):
        def falla(*_args, **_kwargs):
            raise ErrorOficina('sin red', codigo='red', detalle='timed out')

        with patch('core.oficina._recopilar_datos', return_value=self._datos()), \
                patch('core.oficina._llamar_openrouter', side_effect=falla):
            salida = generar_respuesta_oficina('¿Como va el negocio?')

        self.assertEqual(salida['rol'], 'CEO')
        self.assertEqual(salida['modo'], 'fallback')
        self.assertEqual(salida['mensaje'].count('Analisis automatico:'), 0)
        self.assertIn('Liquidez', salida['mensaje'])

    def test_llamar_openrouter_sin_clave_reporta_config(self):
        from core.oficina import _llamar_openrouter

        with patch.dict('os.environ', {'OPENROUTER_API_KEY': ''}):
            with self.assertRaises(ErrorOficina) as contexto:
                _llamar_openrouter('sistema', 'usuario')

        self.assertEqual(contexto.exception.codigo, 'config')

    def test_chat_enruta_operaciones_y_marketing(self):
        def rol_para(pregunta):
            with patch(
                'core.oficina._recopilar_datos', return_value=self._datos()
            ), patch(
                'core.oficina._llamar_openrouter', return_value='ok'
            ):
                return generar_respuesta_oficina(pregunta)['rol']

        self.assertEqual(
            rol_para('¿Que pedidos estan estancados en el taller?'), 'COO'
        )
        self.assertEqual(
            rol_para('¿A que clientes VIP debo llamar?'), 'CMO'
        )
        self.assertEqual(rol_para('¿Como va el negocio?'), 'CEO')

    def test_endpoint_chat_valida_mensaje_vacio(self):
        usuario = get_user_model().objects.create_user(
            username='chat', password='clave'
        )
        cliente = APIClient()
        cliente.force_authenticate(user=usuario)

        response = cliente.post('/api/v1/oficina/chat/', {}, format='json')

        self.assertEqual(response.status_code, 400)

    def test_endpoint_chat_devuelve_respuesta(self):
        usuario = get_user_model().objects.create_user(
            username='chat2', password='clave'
        )
        cliente = APIClient()
        cliente.force_authenticate(user=usuario)
        salida = {
            'rol': 'CFO',
            'mensaje': 'Respuesta de prueba',
            'modo': 'ia',
            'error_ia': None,
            'error_detalle': None,
        }
        with patch(
            'api.v1.views.generar_respuesta_oficina', return_value=salida
        ):
            response = cliente.post(
                '/api/v1/oficina/chat/',
                {'mensaje': '¿Cuanto puedo retirar?'},
                format='json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data'], salida)


class AcabadosStockBajoTests(TestCase):
    def setUp(self):
        self.material = Material.objects.create(
            nombre='Esquineros',
            unidad_medida='unidad',
            stock_actual=Decimal('10'),
            stock_minimo=Decimal('4'),
            activo=True,
        )
        for clave in ('acabado_esquineros_habilitado', 'acabado_cantos_pintados_habilitado'):
            Parametro.objects.update_or_create(clave=clave, defaults={'valor': Decimal('1')})
        Parametro.objects.update_or_create(clave='esquineros_por_libro', defaults={'valor': Decimal('4')})
        self.libro = Book.objects.create(
            titulo='Libro acabados',
            paginas=100,
            precio_usd=Decimal('5'),
        )

    def test_config_deshabilita_ambos_cuando_stock_igual_minimo(self):
        from api.v1.views import _acabados_config

        self.material.stock_actual = Decimal('4')
        self.material.save(update_fields=['stock_actual'])

        cfg = _acabados_config()

        self.assertTrue(cfg['esquineros_stock_bajo'])
        self.assertFalse(cfg['esquineros'])
        self.assertFalse(cfg['cantos_pintados'])
        self.assertTrue(cfg['esquineros_configurado'])
        self.assertTrue(cfg['cantos_pintados_configurado'])

    def test_config_restaura_segun_parametro_cuando_stock_supera_minimo(self):
        from api.v1.views import _acabados_config
        from pedidos.services import ServicioPedido

        cfg = _acabados_config()

        self.assertFalse(cfg['esquineros_stock_bajo'])
        self.assertTrue(cfg['esquineros'])
        self.assertFalse(cfg['cantos_pintados'])
        self.assertTrue(cfg['cantos_pintados_configurado'])

        resultado = ServicioPedido.crear_pedido_por_confirmar(
            cliente_nombre='Cliente Sin Cantos',
            telefono='55555556',
            tipo_entrega='LOCAL',
            items=[{
                'libro_id': self.libro.pk,
                'cantidad': 1,
                'cantos_pintados': True,
                'esquineros': True,
            }],
        )
        self.assertFalse(resultado['pedidos'][0].lleva_cantos_tintados)
        self.assertTrue(resultado['pedidos'][0].lleva_esquineros)

    def test_endpoint_y_creacion_publica_ignoran_acabados_con_stock_bajo(self):
        from pedidos.services import ServicioPedido

        self.material.stock_actual = Decimal('4')
        self.material.save(update_fields=['stock_actual'])

        response = APIClient().get('/api/v1/configuracion/acabados/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['data']['esquineros'])
        self.assertFalse(response.data['data']['cantos_pintados'])
        self.assertTrue(response.data['data']['esquineros_stock_bajo'])

        resultado = ServicioPedido.crear_pedido_por_confirmar(
            cliente_nombre='Cliente Acabados',
            telefono='55555555',
            tipo_entrega='LOCAL',
            items=[{
                'libro_id': self.libro.pk,
                'cantidad': 1,
                'cantos_pintados': True,
                'esquineros': True,
            }],
        )

        self.assertEqual(len(resultado['pedidos']), 1)
        self.assertFalse(resultado['pedidos'][0].lleva_cantos_tintados)
        self.assertFalse(resultado['pedidos'][0].lleva_esquineros)


class EntregadoSoloPorConfirmarEntregaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username='admin_entrega', password='clave', email='admin@test.com'
        )
        self.cliente = Cliente.objects.create(nombre='Cliente entrega')
        self.libro = Book.objects.create(
            titulo='Libro entrega', paginas=100, precio=Decimal('1000')
        )
        self.estado_inicial = Estado.objects.create(nombre='Pendiente a impresión')
        self.estado_entregado = Estado.objects.create(nombre='Entregado', es_final=True)
        self.pedido = Pedido.objects.create(
            cliente=self.cliente,
            libro=self.libro,
            estado=self.estado_inicial,
            cantidad=1,
            precio_venta=Decimal('1000'),
        )

    def test_api_rechaza_cambio_individual_y_masivo_a_entregado(self):
        from api.v1.views import PedidoViewSetV1
        from rest_framework.test import APIRequestFactory, force_authenticate

        factory = APIRequestFactory()

        individual_request = factory.post(
            f'/api/v1/pedidos/{self.pedido.pk}/cambiar-estado/',
            {'estado': 'Entregado'},
            format='json',
        )
        force_authenticate(individual_request, user=self.usuario)
        individual = PedidoViewSetV1.as_view({'post': 'cambiar_estado'})(
            individual_request, pk=self.pedido.pk
        )
        self.assertEqual(individual.status_code, 400)
        self.assertIn('Confirmar entrega', individual.data['error'])

        masivo_request = factory.post(
            '/api/v1/pedidos/cambiar-estado-masivo/',
            {
                'pedido_ids': [self.pedido.pk],
                'estado_id': self.estado_entregado.pk,
            },
            format='json',
        )
        force_authenticate(masivo_request, user=self.usuario)
        masivo = PedidoViewSetV1.as_view({'post': 'cambiar_estado_masivo'})(
            masivo_request
        )
        self.assertEqual(masivo.status_code, 400)
        self.assertIn('Confirmar entrega', masivo.data['error'])

        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado_id, self.estado_inicial.pk)
