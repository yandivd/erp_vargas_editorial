from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from clientes.models import Cliente, EventoFidelidad, TarjetaFidelidad
from clientes.services import ServicioFidelidad
from core.models import Parametro
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from pedidos.models import Book, Estado, Pedido
from pedidos.services import ServicioPedido


class ActualizarPreciosCommandTests(TestCase):
    def test_actualiza_precio_usd_recomendado(self):
        libro = Book.objects.create(
            titulo='Libro de prueba',
            paginas=100,
            precio=Decimal('0'),
            precio_usd=Decimal('0'),
        )

        with patch(
            'pedidos.management.commands.actualizar_precios.CosteadorPedido.calcular_precio_sugerido',
            return_value=Decimal('1100'),
        ):
            call_command('actualizar_precios', stdout=StringIO())

        libro.refresh_from_db()
        self.assertEqual(libro.precio_usd, Decimal('1.2'))
        self.assertEqual(libro.precio, Decimal('1100'))

    def test_dry_run_no_guarda(self):
        libro = Book.objects.create(
            titulo='Libro sin cambios',
            paginas=100,
            precio=Decimal('0'),
            precio_usd=Decimal('0'),
        )

        with patch(
            'pedidos.management.commands.actualizar_precios.CosteadorPedido.calcular_precio_sugerido',
            return_value=Decimal('1100'),
        ):
            call_command('actualizar_precios', '--dry-run', stdout=StringIO())

        libro.refresh_from_db()
        self.assertEqual(libro.precio_usd, Decimal('0'))
        self.assertEqual(libro.precio, Decimal('0'))

    def test_solo_usd_no_toca_precio_legacy(self):
        libro = Book.objects.create(
            titulo='Libro solo USD',
            paginas=100,
            precio=Decimal('0'),
            precio_usd=Decimal('0'),
        )

        with patch(
            'pedidos.management.commands.actualizar_precios.CosteadorPedido.calcular_precio_sugerido',
            return_value=Decimal('1100'),
        ):
            call_command('actualizar_precios', '--solo-usd', stdout=StringIO())

        libro.refresh_from_db()
        self.assertEqual(libro.precio_usd, Decimal('1.2'))
        self.assertEqual(libro.precio, Decimal('0'))


class ConfirmarPedidoWebFidelidadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado_por_confirmar = Estado.objects.create(nombre='Por Confirmar')
        cls.estado_pendiente = Estado.objects.create(nombre='Pendiente a impresión')
        cls.libro = Book.objects.create(
            titulo='Libro fidelidad web',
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
            estado=self.estado_por_confirmar,
            cantidad=cantidad,
            precio_venta=Decimal('1000') * cantidad,
        )

    def test_pedido_por_confirmar_crea_tarjeta_y_suma_sellos(self):
        cliente = Cliente.objects.create(nombre='Cliente web', telefono='5350000000')
        pedido = self._pedido(cliente)

        ServicioPedido.cambiar_estado(
            pedido,
            'Pendiente a impresión',
            usuario='test',
        )

        tarjeta = TarjetaFidelidad.objects.get(cliente=cliente)
        self.assertEqual(tarjeta.sellos, 1)
        pedido.refresh_from_db()
        self.assertTrue(pedido.sellos_fidelidad_otorgados)
        self.assertIsNotNone(pedido.referencia_externa)

    def test_segundo_pedido_reutiliza_tarjeta_y_otorga_bono(self):
        cliente = Cliente.objects.create(nombre='Cliente web', telefono='5350000001')
        primero = self._pedido(cliente)
        ServicioPedido.cambiar_estado(
            primero,
            'Pendiente a impresión',
            usuario='test',
        )
        segundo = self._pedido(cliente)
        ServicioPedido.cambiar_estado(
            segundo,
            'Pendiente a impresión',
            usuario='test',
        )

        tarjeta = TarjetaFidelidad.objects.get(cliente=cliente)
        self.assertEqual(tarjeta.sellos, 0)
        self.assertEqual(tarjeta.bono_saldo, Decimal('100'))
        self.assertTrue(
            EventoFidelidad.objects.filter(
                tarjeta=tarjeta,
                tipo=EventoFidelidad.Tipo.OTORGAMIENTO,
                pedido=segundo,
            ).exists()
        )

    def test_reintento_no_duplica_sellos(self):
        cliente = Cliente.objects.create(nombre='Cliente web', telefono='5350000002')
        pedido = self._pedido(cliente)
        ServicioPedido.cambiar_estado(
            pedido,
            'Pendiente a impresión',
            usuario='test',
        )

        ServicioFidelidad.registrar_compra(pedido)

        tarjeta = TarjetaFidelidad.objects.get(cliente=cliente)
        self.assertEqual(tarjeta.sellos, 1)

    def test_confirmar_con_bono_aplicado_no_regenera_bono(self):
        cliente = Cliente.objects.create(nombre='Cliente con bono', telefono='5350000003')
        TarjetaFidelidad.objects.create(
            cliente=cliente,
            sellos=1,
            bono_saldo=Decimal('5000'),
        )
        pedido = self._pedido(cliente)
        pedido.bono_fidelidad_aplicado = Decimal('5000')
        pedido.save(update_fields=['bono_fidelidad_aplicado'])
        ServicioFidelidad.aplicar_bono(cliente, Decimal('5000'), pedido=pedido)

        ServicioPedido.cambiar_estado(
            pedido,
            'Pendiente a impresión',
            usuario='test',
        )

        tarjeta = cliente.tarjeta_fidelidad
        tarjeta.refresh_from_db()
        self.assertEqual(tarjeta.sellos, 1)
        self.assertEqual(tarjeta.bono_saldo, Decimal('0'))
        self.assertEqual(
            EventoFidelidad.objects.filter(
                tarjeta=tarjeta,
                tipo=EventoFidelidad.Tipo.OTORGAMIENTO,
            ).count(),
            0,
        )

    def test_confirmar_masivo_api_devuelve_confirmados(self):
        cliente = Cliente.objects.create(nombre='Cliente masivo', telefono='5350000004')
        pedido = self._pedido(cliente)
        user = User.objects.create_superuser('admin_masivo', 'admin@test.com', 'pass')
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.post(
            '/api/v1/pedidos/confirmar-masivo/',
            {'pedido_ids': [pedido.id], 'metodo': 'EFECTIVO'},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data']['total'], 1)
        self.assertEqual(response.data['data']['confirmados'][0]['pedido_id'], pedido.id)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado.nombre, 'Pendiente a impresión')
