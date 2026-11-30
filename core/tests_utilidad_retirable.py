from datetime import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from clientes.models import Cliente
from core.models import Parametro
from core.services import (
    ServicioUtilidadRetirable,
    dashboard_distribucion_utilidades,
    dashboard_finanzas,
)
from empleados.models import Empleado
from finanzas.models import CierreCaja, MovimientoCaja, RetiroUtilidad
from inventario.models import Material, MovimientoInventario
from pedidos.models import Book, Estado, Pedido, ServicioExterno
from proveedores.models import Proveedor


class UtilidadRetirableTests(TestCase):
    def setUp(self):
        cache.clear()
        self._parametro('Tasa_cambio', Decimal('1000'))
        self._parametro('porcentaje_reserva_seguridad', Decimal('0'))
        self._parametro('gasto_operativo_fijo_mensual', Decimal('0'))
        self._parametro('participacion_dueno_1', Decimal('50'))
        self._parametro('participacion_dueno_2', Decimal('50'))
        self.dueno_uno = Empleado.objects.create(
            nombre='Dueño Uno', cargo='GERENTE', salario_base=Decimal('0')
        )
        self.dueno_dos = Empleado.objects.create(
            nombre='Dueño Dos', cargo='GERENTE', salario_base=Decimal('0')
        )
        self.estado_entregado = Estado.objects.create(
            nombre='Entregado', es_final=True
        )
        self.estado_activo = Estado.objects.create(
            nombre='En Producción', es_final=False
        )
        self.libro = Book.objects.create(
            titulo='Libro de prueba', paginas=100, precio=Decimal('1000')
        )
        self.cliente = Cliente.objects.create(nombre='Cliente de prueba')

    def _parametro(self, clave, valor):
        Parametro.objects.update_or_create(
            clave=clave,
            defaults={'valor': valor, 'descripcion': ''},
        )

    def _fecha(self, dia=20):
        return timezone.make_aware(
            datetime(2026, 11, dia, 12, 0),
            timezone.get_default_timezone(),
        )

    def _efectivo(self, monto, moneda='CUP', categoria='INGRESO_MANUAL'):
        MovimientoCaja.objects.create(
            tipo='INGRESO',
            categoria=categoria,
            monto=Decimal(str(monto)),
            moneda=moneda,
            concepto='Prueba de utilidad retirable',
        )

    def _pedido_entregado(self, precio_venta=Decimal('50000')):
        pedido = Pedido.objects.create(
            cliente=self.cliente,
            libro=self.libro,
            estado=self.estado_entregado,
            cantidad=1,
            precio_venta=Decimal(str(precio_venta)),
            anticipo_recibido=Decimal('0'),
        )
        Pedido.objects.filter(pk=pedido.pk).update(
            fecha_pedido=self._fecha(1),
            fecha_entrega_real=self._fecha(20),
        )
        return pedido

    def _pedido_activo(self):
        pedido = Pedido.objects.create(
            cliente=self.cliente,
            libro=self.libro,
            estado=self.estado_activo,
            cantidad=1,
            precio_venta=Decimal('10000'),
            anticipo_recibido=Decimal('0'),
        )
        Pedido.objects.filter(pk=pedido.pk).update(fecha_pedido=self._fecha(5))
        return pedido

    def test_a_utilidad_normal(self):
        Empleado.objects.update(salario_base=Decimal('1000'))
        self._efectivo('100000')
        self._pedido_entregado()

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        efectivo = Decimal(str(calculo['efectivo']['total_cup']))
        obligaciones = Decimal(str(calculo['obligaciones']['total_con_reserva']))
        utilidad = Decimal(str(calculo['utilidad_acumulada']['total']))
        esperado = min(efectivo - obligaciones, utilidad)

        self.assertEqual(efectivo, Decimal('100000'))
        self.assertEqual(obligaciones, Decimal('2000'))
        self.assertGreater(utilidad, 0)
        self.assertEqual(Decimal(str(calculo['utilidad_retirable'])), esperado)

    def test_b_limite_por_utilidad(self):
        self._parametro('porcentaje_reserva_seguridad', Decimal('50'))
        self._efectivo('1000000')
        self._pedido_entregado(precio_venta=Decimal('5000'))

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        utilidad = Decimal(str(calculo['utilidad_acumulada']['total']))

        self.assertGreater(Decimal(str(calculo['efectivo']['total_cup'])), utilidad)
        self.assertEqual(Decimal(str(calculo['utilidad_retirable'])), utilidad)

    def test_c_efectivo_insuficiente(self):
        Empleado.objects.update(salario_base=Decimal('1000'))
        self._efectivo('100')
        self._pedido_entregado()

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)

        self.assertEqual(calculo['utilidad_retirable'], 0.0)
        self.assertGreater(calculo['utilidad_acumulada']['total'], 0)

    def test_d_retiro_registrado(self):
        self._efectivo('100000')
        self._pedido_entregado()
        antes = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        disponible_antes = Decimal(str(antes['utilidad_retirable']))
        utilidad_antes = antes['utilidad_acumulada']['total']

        retiro = ServicioUtilidadRetirable.registrar(
            propietario_id=self.dueno_uno.id,
            importe=Decimal('1000'),
        )
        despues = ServicioUtilidadRetirable.calcular(incluir_historial=True)

        self.assertEqual(retiro.monto_cup_equivalente, Decimal('1000.00'))
        self.assertEqual(RetiroUtilidad.objects.count(), 1)
        self.assertEqual(
            MovimientoCaja.objects.filter(categoria='RETIRO_UTILIDADES').count(), 1
        )
        self.assertEqual(
            Decimal(str(despues['efectivo']['total_cup'])),
            Decimal(str(antes['efectivo']['total_cup'])) - Decimal('1000'),
        )
        self.assertEqual(
            Decimal(str(despues['utilidad_retirable'])),
            disponible_antes - Decimal('1000'),
        )
        self.assertEqual(
            Decimal(str(despues['utilidad_acumulada']['total'])),
            Decimal(str(utilidad_antes)) - Decimal('1000'),
        )
        self.assertEqual(
            despues['utilidad_acumulada']['ingresos'],
            antes['utilidad_acumulada']['ingresos'],
        )
        self.assertEqual(
            despues['utilidad_acumulada']['costos_produccion'],
            antes['utilidad_acumulada']['costos_produccion'],
        )
        self.assertEqual(
            despues['utilidad_acumulada']['gastos_operativos'],
            antes['utilidad_acumulada']['gastos_operativos'],
        )

    def test_e_retiro_excesivo(self):
        self._efectivo('4000')
        self._pedido_entregado()

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        disponible = Decimal(str(calculo['participaciones']['propietarios'][0]['monto_disponible']))

        with self.assertRaisesMessage(ValueError, 'supera la utilidad disponible'):
            ServicioUtilidadRetirable.registrar(
                propietario_id=self.dueno_uno.id,
                importe=disponible + Decimal('1'),
            )

        self.assertEqual(RetiroUtilidad.objects.count(), 0)
        self.assertEqual(
            MovimientoCaja.objects.filter(categoria='RETIRO_UTILIDADES').count(), 0
        )

    def test_f_no_duplica_compromisos_de_material(self):
        proveedor = Proveedor.objects.create(
            nombre='Proveedor de prueba', tipo='PAPELERIA'
        )
        pedido = self._pedido_activo()
        ServicioExterno.objects.create(
            pedido=pedido,
            proveedor=proveedor,
            tipo='PORTADA',
            monto=Decimal('500'),
            estado='SOLICITADO',
        )
        material = Material.objects.create(
            nombre='Hojas', unidad_medida='hoja', stock_actual=0
        )
        antes = ServicioUtilidadRetirable.calcular(incluir_historial=True)

        self._efectivo('300', categoria='COMPRA_MATERIAL')
        MovimientoInventario.objects.create(
            material=material,
            tipo='ENTRADA',
            cantidad=Decimal('1'),
            costo_unitario=Decimal('300'),
        )
        despues = ServicioUtilidadRetirable.calcular(incluir_historial=True)

        self.assertEqual(despues['obligaciones']['deuda_proveedores'], 500.0)
        self.assertEqual(
            despues['obligaciones']['total'], antes['obligaciones']['total']
        )
        self.assertEqual(
            despues['utilidad_acumulada']['gastos_operativos'],
            antes['utilidad_acumulada']['gastos_operativos'],
        )

    def test_g_dos_duenos_con_participacion(self):
        self._parametro('porcentaje_reserva_seguridad', Decimal('50'))
        self._efectivo('500000')
        self._pedido_entregado()

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        participaciones = calculo['participaciones']['propietarios']
        self.assertEqual(len(participaciones), 2)
        self.assertEqual([fila['porcentaje'] for fila in participaciones], [50.0, 50.0])
        disponible_uno = Decimal(str(participaciones[0]['monto_disponible']))
        disponible_dos = Decimal(str(participaciones[1]['monto_disponible']))
        self.assertEqual(disponible_uno, disponible_dos)

        with self.assertRaisesMessage(ValueError, 'supera la utilidad disponible'):
            ServicioUtilidadRetirable.registrar(
                propietario_id=self.dueno_uno.id,
                importe=disponible_uno + Decimal('1'),
            )

        retiro = ServicioUtilidadRetirable.registrar(
            propietario_id=self.dueno_uno.id,
            importe=disponible_uno,
        )
        despues = ServicioUtilidadRetirable.calcular(incluir_historial=True)

        self.assertEqual(retiro.propietario_id, self.dueno_uno.id)
        esperado_dos = disponible_dos - (retiro.monto_cup_equivalente / Decimal('2'))
        self.assertAlmostEqual(
            float(despues['participaciones']['propietarios'][1]['monto_disponible']),
            float(esperado_dos),
            places=2,
        )
        self.assertAlmostEqual(
            float(despues['utilidad_retirable']),
            float(Decimal(str(calculo['utilidad_retirable'])) - disponible_uno),
            places=2,
        )

    def test_h_efectivo_igual_liquidez_finanzas(self):
        self._efectivo('100000')
        CierreCaja.objects.create(
            saldo_sistema=Decimal('100000'),
            efectivo_real=Decimal('120000'),
            diferencia=Decimal('20000'),
            saldo_sistema_usd=Decimal('0'),
            efectivo_real_usd=Decimal('10'),
            diferencia_usd=Decimal('10'),
            transferencia=Decimal('20000'),
        )

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        finanzas = dashboard_finanzas(incluir_historial=True)

        self.assertEqual(
            Decimal(str(calculo['efectivo']['total_cup'])),
            Decimal(str(finanzas['liquidez_real']['total_cup'])),
        )
        self.assertEqual(calculo['efectivo']['saldo_cup'], 120000.0)
        self.assertEqual(calculo['efectivo']['saldo_usd'], 10.0)

    def test_i_participacion_personalizada(self):
        self._parametro('participacion_dueno_1', Decimal('60'))
        self._parametro('participacion_dueno_2', Decimal('40'))
        self._efectivo('500000')
        self._pedido_entregado()

        calculo = ServicioUtilidadRetirable.calcular(incluir_historial=True)
        dashboard = dashboard_distribucion_utilidades(incluir_historial=True)
        participaciones = calculo['participaciones']['propietarios']

        self.assertEqual(
            [fila['porcentaje'] for fila in participaciones], [60.0, 40.0]
        )
        self.assertEqual(dashboard['parametros']['participacion_dueno_1'], 60.0)
        self.assertEqual(dashboard['parametros']['participacion_dueno_2'], 40.0)
        self.assertAlmostEqual(
            sum(Decimal(str(fila['monto_disponible'])) for fila in participaciones),
            Decimal(str(calculo['utilidad_retirable'])),
            places=2,
        )
        self.assertAlmostEqual(
            Decimal(str(participaciones[0]['monto_disponible']))
            / Decimal(str(participaciones[1]['monto_disponible'])),
            Decimal('1.5'),
            places=4,
        )
