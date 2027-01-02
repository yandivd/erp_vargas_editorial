import logging
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from clientes.models import Cliente
from clientes.services import ServicioFidelidad
from django.utils import timezone
from django.db import transaction
from django.db.models import Max
from core.models import Parametro
from core.ubicaciones import MUNICIPIOS_POR_PROVINCIA
from .models import (
    Book,
    Entrega,
    HistorialEstado,
    HistorialMedidaLomo,
    LoteServicio,
    Pedido,
    PedidoEstadoParalelo,
    ServicioExterno,
    Estado,
)
from proveedores.models import Proveedor
from datetime import date, timedelta
from django.utils import timezone


FECHA_CORTE_GANANCIA_PROMEDIO = date(2026, 8, 2)
TASA_USD_RECOMENDADA = Decimal('930')
MEDIDA_LOMO_INCREMENTO = Decimal('0.4')
REGLA_LINEA_LOMO = re.compile(
    r'^\s*(\d+)\s*-\s*(\d+(?:[.,]\d+)?)\s*(\*)?\s*$'
)

logger = logging.getLogger(__name__)

INCREMENTO_CANTOS_TINTADOS = {
    'bajo': Decimal('3000'),
    'medio': Decimal('4000'),
    'alto': Decimal('5000'),
}
INCREMENTO_ESQUINEROS = {
    'bajo': Decimal('300'),
    'medio': Decimal('500'),
    'alto': Decimal('800'),
}

ESTADOS_PARALELOS_PRODUCCION = (
    'Pendiente a Portada',
    'Pendiente a Carátula',
    'Pendiente a Cantos Pintados',
    'Pendiente a Encuadernado',
)

SERVICIO_POR_ESTADO_PARALELO = {
    'Pendiente a Portada': 'PORTADA',
    'Pendiente a Carátula': 'PORTADA',
    'Pendiente a Cantos Pintados': 'CANTOS_PINTADOS',
    'Pendiente a Encuadernado': 'ENCUADERNADO',
}

# Tipo de Proveedor que corresponde a cada tipo de servicio externo.
PROVEEDOR_POR_SERVICIO = {
    'PORTADA': 'IMPRENTA_PORTADA',
    'ENCUADERNADO': 'ENCUADERNADOR',
    'CANTOS_PINTADOS': 'CANTOS_PINTADOS',
}

ESTADOS_PARALELOS_POR_SERVICIO = {
    'PORTADA': ('Pendiente a Portada', 'Pendiente a Carátula'),
    'CANTOS_PINTADOS': ('Pendiente a Cantos Pintados',),
    'ENCUADERNADO': ('Pendiente a Encuadernado',),
}

SERVICIO_POR_ESTADO_PRINCIPAL = {
    'Pendiente a Carátula': 'PORTADA',
    'Pendiente a Cantos Pintados': 'CANTOS_PINTADOS',
    'Pendiente a Encuadernado': 'ENCUADERNADO',
}


class ProveedorServicioRequerido(ValueError):
    def __init__(self, tipo, proveedores, mensaje=None):
        self.tipo = tipo
        self.proveedores = list(proveedores)
        super().__init__(mensaje or 'Selecciona un proveedor para este servicio.')


# ============================================================
# MENSAJERÍA
# ============================================================
ARTEMISA_COSTO = Decimal('0')

MUNICIPIOS_ARTEMISA = MUNICIPIOS_POR_PROVINCIA['Artemisa']

COSTOS_MENSAJERIA_LA_HABANA = {
    'Arroyo Naranjo': Decimal('1500'),
    'Boyeros': Decimal('2375'),
    'Centro Habana': Decimal('1250'),
    'Cerro': Decimal('1250'),
    'Cotorro': Decimal('1000'),
    'Diez de Octubre': Decimal('1250'),
    'Guanabacoa': Decimal('2000'),
    'Habana del Este': Decimal('2500'),
    'Habana Vieja': Decimal('1250'),
    'La Habana Vieja': Decimal('1250'),
    'La Lisa': Decimal('2625'),
    'Marianao': Decimal('2000'),
    'Playa': Decimal('2125'),
    'Plaza': Decimal('1500'),
    'Plaza de la Revolución': Decimal('1500'),
    'Regla': Decimal('1500'),
    'San Miguel del Padrón': Decimal('1000'),
}

COSTOS_MENSAJERIA = {
    **COSTOS_MENSAJERIA_LA_HABANA,
    **{municipio: ARTEMISA_COSTO for municipio in MUNICIPIOS_ARTEMISA},
    'Artemisa': Decimal('0'),
}


def normalizar_municipio(valor):
    """Normaliza un municipio para comparar sin mayúsculas, tildes ni signos."""
    if valor is None:
        return ''
    texto = unicodedata.normalize('NFKD', str(valor))
    texto = ''.join(
        caracter for caracter in texto
        if not unicodedata.combining(caracter)
    )
    texto = re.sub(r'[^a-z0-9]+', ' ', texto.lower())
    return ' '.join(texto.split())


def _costos_mensajeria_default():
    return dict(COSTOS_MENSAJERIA)


def obtener_costos_mensajeria():
    """Devuelve costos por municipio, con overrides desde TarifaMensajeria."""
    costos = _costos_mensajeria_default()
    try:
        from core.models import TarifaMensajeria
        for t in TarifaMensajeria.objects.all():
            costos[t.municipio] = Decimal(str(t.costo))
    except Exception:
        pass
    return costos


def _build_costos_normalizados():
    costos = obtener_costos_mensajeria()
    normalizados = {}
    nombres = {}
    for municipio, costo in costos.items():
        clave = normalizar_municipio(municipio)
        normalizados[clave] = Decimal(str(costo))
        nombres[clave] = municipio
    return normalizados, nombres

_COSTOS_NORMALIZADOS, _NOMBRES_NORMALIZADOS = _build_costos_normalizados()

_PROVINCIA_POR_MUNICIPIO = {}
for _provincia, _municipios in MUNICIPIOS_POR_PROVINCIA.items():
    for _municipio in _municipios:
        _PROVINCIA_POR_MUNICIPIO[normalizar_municipio(_municipio)] = _provincia
_PROVINCIA_POR_MUNICIPIO[normalizar_municipio('Habana Vieja')] = 'La Habana'
_PROVINCIA_POR_MUNICIPIO[normalizar_municipio('Plaza')] = 'La Habana'

_PROVINCIAS_NORMALIZADAS = {
    normalizar_municipio(provincia)
    for provincia in MUNICIPIOS_POR_PROVINCIA
}


def _municipio_coincidente(texto_normalizado):
    """Devuelve la clave normalizada del municipio más específico del texto."""
    if not texto_normalizado:
        return None

    coincidencias = [
        clave
        for clave in sorted(_COSTOS_NORMALIZADOS, key=len, reverse=True)
        if re.search(
            r'(?<!\w)' + re.escape(clave) + r'(?!\w)',
            texto_normalizado,
        )
    ]

    for clave in coincidencias:
        if clave not in _PROVINCIAS_NORMALIZADAS:
            return clave

    return coincidencias[0] if coincidencias else None


def municipio_en_texto(texto):
    """Busca un municipio dentro de un texto libre (por ejemplo, una dirección)."""
    clave = _municipio_coincidente(normalizar_municipio(texto))
    return _NOMBRES_NORMALIZADOS.get(clave) if clave else None


def provincia_para_municipio(municipio):
    """Devuelve la provincia de un municipio (vacío si no se reconoce)."""
    clave = normalizar_municipio(municipio)
    if not clave:
        return ''

    provincia = _PROVINCIA_POR_MUNICIPIO.get(clave)
    if provincia:
        return provincia

    coincidente = _municipio_coincidente(clave)
    if coincidente:
        return _PROVINCIA_POR_MUNICIPIO.get(coincidente, '')

    return ''


def ubicacion_para_cliente(cliente):
    """Devuelve (provincia, municipio) del cliente, infiriéndolos si hace falta."""
    if cliente is None:
        return '', ''

    provincia = (getattr(cliente, 'provincia', '') or '').strip()
    municipio = (getattr(cliente, 'municipio', '') or '').strip()

    if municipio:
        if not provincia:
            provincia = provincia_para_municipio(municipio)
        return provincia, municipio

    for texto in (
        getattr(cliente, 'direccion', '') or '',
        getattr(cliente, 'notas', '') or '',
    ):
        municipio_detectado = municipio_en_texto(texto)
        if municipio_detectado:
            return provincia_para_municipio(municipio_detectado), municipio_detectado

    return provincia, ''


def costo_mensajeria_para_municipio(municipio, provincia=None):
    """Devuelve el costo de mensajería de un municipio (0 si no se reconoce)."""
    clave = normalizar_municipio(municipio)
    if not clave:
        return Decimal('0')

    costos_norm = _COSTOS_NORMALIZADOS
    if clave in costos_norm:
        return costos_norm[clave]

    # coincidente by scanning
    for k in sorted(costos_norm, key=len, reverse=True):
        if re.search(r'(?<!\w)' + re.escape(k) + r'(?!\w)', clave):
            return costos_norm[k]

    if normalizar_municipio(provincia) == 'artemisa':
        return ARTEMISA_COSTO

    return Decimal('0')


def costo_mensajeria_para_cliente(cliente):
    """Sugiere el costo de mensajería a partir del municipio/dirección del cliente."""
    provincia, municipio = ubicacion_para_cliente(cliente)
    if not municipio:
        return Decimal('0')
    return costo_mensajeria_para_municipio(municipio, provincia)


def _incremento_por_precio_base(precio_base, incrementos):
    if precio_base < Decimal('5000'):
        return incrementos['bajo']
    if precio_base < Decimal('8000'):
        return incrementos['medio']
    return incrementos['alto']

def _precio_por_acabados(precio_base_cup, paginas, lleva_cantos_tintados=False, lleva_esquineros=False):
    precio = Decimal(str(precio_base_cup or 0))
    # Regla de negocio: cantos pintados incluyen esquineros
    if lleva_cantos_tintados:
        lleva_esquineros = True
    if lleva_cantos_tintados:
        precio += _incremento_por_precio_base(precio, INCREMENTO_CANTOS_TINTADOS)
    elif lleva_esquineros:
        precio += _incremento_por_precio_base(precio, INCREMENTO_ESQUINEROS)
    return redondear_cup_50(precio)



# ============================================================
# COSTEADOR
# ============================================================
def redondear_cup_50(valor):
    valor = Decimal(str(valor or 0))
    return int((valor / Decimal('50')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * 50)


def precio_usd_recomendado(precio_cup):
    valor = Decimal(str(precio_cup or 0))
    if valor <= 0:
        return Decimal('0.0')
    return (valor / TASA_USD_RECOMENDADA).quantize(
        Decimal('0.1'), rounding=ROUND_HALF_UP
    )


class CosteadorPedido:
    """Calcula el costo de producción en CUP (MN)."""

    def __init__(self, pedido, tasa_cambio=None, parametros=None):
        self.pedido = pedido
        self._tasa_override = tasa_cambio
        self._parametros = parametros

    def _param(self, clave, default=0):
        if self._parametros is not None:
            return Decimal(str(self._parametros.get(clave, default)))
        return Decimal(str(Parametro.get(clave, default)))

    def _tasa_cambio(self):
        if self._tasa_override is not None:
            return Decimal(str(self._tasa_override))
        from core.services import tasa_cambio
        return tasa_cambio()[0]

    def calcular(self):
        p = self.pedido
        paginas = p.paginas
        tasa = self._tasa_cambio()

        paginas_por_hoja = self._param('paginas_por_hoja', 4)
        hojas = (paginas + int(paginas_por_hoja) - 1) // int(paginas_por_hoja)
        precio_paquete = self._param('precio_papel_paquete', 1800)
        hojas_por_paquete = self._param('hojas_por_paquete', 500)
        costo_papel = hojas * (precio_paquete / hojas_por_paquete if hojas_por_paquete else Decimal('0'))

        precio_tinta = self._param('precio_tinta_litro', 17500)
        rinde_tinta = self._param('rinde_tinta_paginas', 35000)
        costo_tinta = paginas * (precio_tinta / rinde_tinta if rinde_tinta else Decimal('0'))

        precio_pegamento = self._param('precio_pegamento', 3500)
        rinde_pegamento = self._param('rinde_pegamento_lomos', 70)
        costo_pegamento = precio_pegamento / rinde_pegamento if rinde_pegamento else Decimal('0')

        lleva_esquineros = p.lleva_esquineros or p.lleva_cantos_tintados
        costo_esquineros = Decimal('0')
        if lleva_esquineros:
            precio_paquete_usd = self._param('precio_esquineros_paquete_usd', 6)
            piezas_por_paquete = self._param('esquineros_por_paquete', 100)
            piezas_por_libro = self._param('esquineros_por_libro', 4)
            costo_pieza_usd = precio_paquete_usd / piezas_por_paquete if piezas_por_paquete else Decimal('0')
            costo_esquineros = costo_pieza_usd * piezas_por_libro * Decimal(str(tasa))

        costo_scotch = self._param('precio_cantos_pintados', 2500) if p.lleva_cantos_tintados else Decimal('0')
        costo_portada = self._param('precio_portada', Decimal('1120.40'))
        paginas_grueso = self._param('paginas_para_grueso', 300)
        precio_enc_normal = self._param('precio_encuadernacion', 500)
        precio_enc_grueso = self._param('precio_encuadernacion_grueso', 500)
        costo_encuadernacion = precio_enc_grueso if paginas > paginas_grueso else precio_enc_normal
        electricidad = self._param('electricidad_mensual', 1000)
        libros_mes = self._param('libros_por_mes_estimado', 30)
        costo_electricidad = electricidad / libros_mes if libros_mes else Decimal('0')
        costo_diseno = self._param('precio_diseno', 500)

        total = (
            costo_papel + costo_tinta + costo_pegamento + costo_scotch + costo_esquineros +
            costo_portada + costo_encuadernacion + costo_electricidad + costo_diseno
        )
        return {
            'hojas': hojas,
            'costo_papel': round(costo_papel, 2),
            'costo_tinta': round(costo_tinta, 2),
            'costo_pegamento': round(costo_pegamento, 2),
            'costo_scotch': round(costo_scotch, 2),
            'costo_portada': round(costo_portada, 2),
            'costo_esquineros': round(costo_esquineros, 2),
            'costo_encuadernacion': round(costo_encuadernacion, 2),
            'costo_electricidad': round(costo_electricidad, 2),
            'costo_diseno': round(costo_diseno, 2),
            'costo_total': round(total, 2),
            'tasa_cambio': float(tasa),
        }

    def calcular_precio_sugerido(self):
        costo = self.calcular()
        costo_total = Decimal(str(costo['costo_total']))
        costo_base = costo_total - Decimal(str(costo['costo_scotch'])) - Decimal(str(costo['costo_esquineros']))
        paginas = Decimal(str(self.pedido.paginas))
        pag_min = self._param('paginas_min', 100)
        pag_max = self._param('paginas_max', 1000)
        margen_min = self._param('margen_min', 0.8)
        margen_max = self._param('margen_max', 2.0)
        if pag_max == pag_min:
            pag_max = pag_min + 1
        proporcion = (min(max(paginas, pag_min), pag_max) - pag_min) / (pag_max - pag_min)
        margen = margen_min + (proporcion * (margen_max - margen_min))
        import math
        precio_base = Decimal(str(math.ceil((costo_base * (Decimal('1') + margen)) / 100) * 100))
        if self.pedido.lleva_cantos_tintados:
            incremento = _incremento_por_precio_base(precio_base, INCREMENTO_CANTOS_TINTADOS)
        elif self.pedido.lleva_esquineros or self.pedido.lleva_cantos_tintados:
            incremento = _incremento_por_precio_base(precio_base, INCREMENTO_ESQUINEROS)
        else:
            incremento = Decimal('0')
        return precio_base + incremento



def obtener_ganancia_promedio(parametros=None, tasa_cambio=None):
    """
    Promedio de ganancia (precio_venta - costo_total) de los pedidos entregados
    desde el 02/08/2026. Usa la fecha real de entrega o, si falta, la creación.
    """
    from django.db.models.functions import Coalesce

    pedidos = (
        Pedido.objects.filter(estado__nombre='Entregado')
        .annotate(fecha_referencia=Coalesce('fecha_entrega_real', 'fecha_pedido'))
        .filter(fecha_referencia__date__gte=FECHA_CORTE_GANANCIA_PROMEDIO)
        .select_related('libro')
    )

    ganancia_total = Decimal('0')
    cantidad_pedidos = 0

    for pedido in pedidos:
        costo = CosteadorPedido(
            pedido, tasa_cambio=tasa_cambio, parametros=parametros
        ).calcular()
        ganancia_total += Decimal(str(pedido.precio_venta)) - Decimal(str(costo['costo_total']))
        cantidad_pedidos += 1

    if cantidad_pedidos == 0:
        return Decimal('0')

    return (ganancia_total / cantidad_pedidos).quantize(Decimal('0.01'))


# ============================================================
# SERVICIO DE PEDIDOS
# ============================================================
class ServicioPedido:
    @staticmethod
    def obtener_o_crear_estado_por_confirmar():
        estado, _ = Estado.objects.get_or_create(
            nombre='Por Confirmar',
            defaults={
                'color': '#f59e0b',
                'orden': 0,
                'es_final': False,
                'activo': True,
            },
        )
        cambios = []
        if estado.es_final:
            estado.es_final = False
            cambios.append('es_final')
        if not estado.activo:
            estado.activo = True
            cambios.append('activo')
        if cambios:
            estado.save(update_fields=cambios)
        return estado

    @staticmethod
    def obtener_estado_pendiente_impresion():
        estado = Estado.objects.filter(nombre='Pendiente a impresión').first()
        if estado is None:
            raise ValueError('No existe el estado "Pendiente a impresión".')
        return estado

    @staticmethod
    def siguiente_referencia_externa():
        """Referencia externa que sigue al último pedido del taller.

        Los pedidos web entran como "Por Confirmar" sin referencia. Al pasar a
        producción se les asigna el número consecutivo siguiente, evitando
        colisiones con cualquier referencia ya usada.
        """
        ultima = Pedido.objects.aggregate(ultima=Max('referencia_externa'))['ultima']
        return (int(ultima) + 1) if ultima is not None else 1

    @staticmethod
    def _normalizar_telefono(telefono):
        return ''.join(ch for ch in str(telefono or '') if ch.isdigit())

    @staticmethod
    def _buscar_cliente_por_telefono(telefono):
        digits = ServicioPedido._normalizar_telefono(telefono)
        if len(digits) < 6:
            return None
        qs = Cliente.objects.all().order_by('id')
        for cliente in qs:
            cd = ServicioPedido._normalizar_telefono(cliente.telefono)
            if not cd:
                continue
            if cd == digits or (len(digits) >= 8 and len(cd) >= 8 and cd[-8:] == digits[-8:]):
                return cliente
        return None

    @staticmethod
    def _upsert_lead_checkout(*, nombre, telefono, interes, notas=''):
        from clientes.models import Lead
        digits = ServicioPedido._normalizar_telefono(telefono)
        lead = None
        if len(digits) >= 6:
            candidatos = Lead.objects.exclude(
                estado__in=[Lead.ESTADO_CONVERTIDO, Lead.ESTADO_PERDIDO]
            ).order_by('-fecha_actualizacion', '-id')
            for candidato in candidatos:
                cd = ServicioPedido._normalizar_telefono(candidato.telefono)
                if not cd:
                    continue
                if cd == digits or (len(digits) >= 8 and len(cd) >= 8 and cd[-8:] == digits[-8:]):
                    lead = candidato
                    break
        if lead is None:
            lead = Lead.objects.create(
                nombre=nombre or '',
                telefono=telefono or '',
                via_contacto=Lead.VIA_WEB,
                estado=Lead.ESTADO_INTERESADO,
                interes=interes or '',
                notas=notas or '',
            )
            return lead

        campos = []
        if nombre and not (lead.nombre or '').strip():
            lead.nombre = nombre
            campos.append('nombre')
        if telefono and not (lead.telefono or '').strip():
            lead.telefono = telefono
            campos.append('telefono')
        if interes:
            nuevo_interes = interes.strip()
            actual = (lead.interes or '').strip()
            if nuevo_interes and nuevo_interes not in actual:
                lead.interes = f'{actual}; {nuevo_interes}'.strip('; ').strip()
                campos.append('interes')
        if lead.estado in (Lead.ESTADO_NUEVO, Lead.ESTADO_CONTACTADO):
            lead.estado = Lead.ESTADO_INTERESADO
            campos.append('estado')
        if notas:
            nota_nueva = notas.strip()
            actual = (lead.notas or '').strip()
            if nota_nueva and nota_nueva not in actual:
                lead.notas = f'{actual}\n{nota_nueva}'.strip()
                campos.append('notas')
        if campos:
            campos.append('fecha_actualizacion')
            lead.save(update_fields=list(dict.fromkeys(campos)))
        return lead

    @staticmethod
    def _notificar_pedido_por_confirmar(pedidos, *, cliente_nombre, telefono, total_cup, mensaje_cliente=''):
        import json
        import os
        import urllib.request
        from django.core.mail import send_mail
        from django.conf import settings

        lineas = []
        for p in pedidos:
            libro = getattr(p, 'libro', None)
            titulo = getattr(libro, 'titulo', f'Pedido #{p.id}')
            lineas.append(f'- #{p.id} {titulo} x{p.cantidad} ({p.precio_venta} CUP)')
        texto = (
            'Nuevo pedido por confirmar\n'
            f'Cliente: {cliente_nombre or "-"}\n'
            f'Teléfono: {telefono or "-"}\n'
            f'Total: {total_cup} CUP\n'
            f'Pedidos: {len(pedidos)}\n' + '\n'.join(lineas)
        )
        if mensaje_cliente:
            texto += f"\n\nMensaje cliente:\n{mensaje_cliente}"

        token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
        chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
        if token and chat_id:
            try:
                payload = json.dumps({'chat_id': chat_id, 'text': texto}).encode('utf-8')
                req = urllib.request.Request(
                    f'https://api.telegram.org/bot{token}/sendMessage',
                    data=payload,
                    headers={'Content-Type': 'application/json'},
                    method='POST',
                )
                urllib.request.urlopen(req, timeout=8)
            except Exception:
                logger.exception('No se pudo enviar notificación Telegram de pedido por confirmar')

        destinatario = (
            os.environ.get('PEDIDOS_NOTIFICACION_EMAIL', '').strip()
            or os.environ.get('NOTIFICACION_EMAIL', '').strip()
            or getattr(settings, 'DEFAULT_FROM_EMAIL', '').strip()
        )
        if destinatario and '@' in destinatario:
            try:
                send_mail(
                    subject='Nuevo pedido por confirmar',
                    message=texto,
                    from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None) or destinatario,
                    recipient_list=[destinatario],
                    fail_silently=True,
                )
            except Exception:
                logger.exception('No se pudo enviar notificación por correo de pedido por confirmar')


    @staticmethod
    def _estado(nombre):
        return Estado.objects.get(nombre=nombre)

    @staticmethod
    def activar_estado_paralelo(
        pedido,
        nombre_estado,
        usuario='',
        notas='',
        proveedor_id=None,
    ):
        nombre = (nombre_estado or '').strip()
        if nombre not in ESTADOS_PARALELOS_PRODUCCION:
            raise ValueError(
                'El estado indicado no se puede usar como estado paralelo.'
            )

        if nombre == 'Pendiente a Cantos Pintados' and not (
            pedido.libro_id and pedido.libro.edicion_especial
        ):
            raise ValueError(
                'El estado "Pendiente a Cantos Pintados" solo aplica a pedidos de edición especial.'
            )

        estado = Estado.objects.get(nombre=nombre)
        if not estado.activo or estado.es_final:
            raise ValueError('El estado paralelo no está activo.')

        if pedido.estado_id == estado.id:
            raise ValueError(
                'El estado ya es el estado principal del pedido.'
            )

        tipo_servicio = SERVICIO_POR_ESTADO_PARALELO.get(nombre)
        if (
            tipo_servicio
            and not ServicioExterno.objects.filter(
                pedido=pedido,
                tipo=tipo_servicio,
            ).exists()
        ):
            ServicioPedido._resolver_proveedores_servicio(
                tipo_servicio,
                proveedor_id,
            )

        registro, creado = PedidoEstadoParalelo.objects.get_or_create(
            pedido=pedido,
            estado=estado,
            activo=True,
            defaults={
                'usuario_inicio': usuario or '',
                'notas': notas or '',
            },
        )

        if creado:
            ServicioPedido._crear_servicio_para_estado_paralelo(
                pedido,
                nombre,
                proveedor_id,
            )

        return registro

    @staticmethod
    def cerrar_estado_paralelo(
        pedido,
        nombre_estado,
        usuario='',
        notas='',
    ):
        nombre = (nombre_estado or '').strip()
        registro = (
            PedidoEstadoParalelo.objects.filter(
                pedido=pedido,
                estado__nombre=nombre,
                activo=True,
            )
            .select_related('estado')
            .first()
        )

        if registro is None:
            return None

        registro.activo = False
        registro.fecha_fin = timezone.now()
        registro.usuario_fin = usuario or ''
        if notas:
            registro.notas = (
                f'{registro.notas}\n{notas}'.strip()
                if registro.notas
                else notas
            )
        registro.save(
            update_fields=[
                'activo',
                'fecha_fin',
                'usuario_fin',
                'notas',
            ]
        )
        return registro

    @staticmethod
    def cerrar_estados_paralelos_por_servicio(servicio, usuario='Sistema'):
        nombres = ESTADOS_PARALELOS_POR_SERVICIO.get(servicio.tipo, ())
        if not nombres:
            return 0

        registros = list(
            PedidoEstadoParalelo.objects.filter(
                pedido=servicio.pedido,
                estado__nombre__in=nombres,
                activo=True,
            ).select_related('estado')
        )

        for registro in registros:
            ServicioPedido.cerrar_estado_paralelo(
                servicio.pedido,
                registro.estado.nombre,
                usuario=usuario,
                notas=(
                    f'Cerrado automáticamente al recibir el servicio '
                    f'{servicio.get_tipo_display()}.'
                ),
            )

        return len(registros)

    @staticmethod
    def _crear_servicio_para_estado_paralelo(pedido, nombre_estado, proveedor_id=None):
        tipo = SERVICIO_POR_ESTADO_PARALELO.get(nombre_estado)
        if tipo == 'PORTADA':
            ServicioPedido.crear_servicio_portada(pedido, proveedor_id)
        elif tipo == 'CANTOS_PINTADOS':
            ServicioPedido.crear_servicio_cantos_pintados(pedido, proveedor_id)
        elif tipo == 'ENCUADERNADO':
            ServicioPedido.crear_servicio_encuadernado(pedido, proveedor_id)

    @staticmethod
    def crear_pedido_por_confirmar(*, cliente_nombre, telefono, provincia='', municipio='', direccion='', notas='', items=None, mensaje_cliente='',
                                   calle='', entre_calles='', edificio='', apto_o_casa='', es_edificio=False,
                                   tipo_entrega='DOMICILIO_PROPIO', entrega_otra_persona=False, nombre_receptor='', telefono_receptor='', direccion_receptor=''):
        """Crea pedido(s) públicos en estado Por Confirmar sin tocar caja ni inventario."""
        from core.services import tasa_cambio

        items = list(items or [])
        if not items:
            raise ValueError('El carrito está vacío.')
        nombre = (cliente_nombre or '').strip()
        telefono = (telefono or '').strip()
        if not nombre or not telefono:
            raise ValueError('Nombre y teléfono son obligatorios.')

        provincia = (provincia or '').strip()
        municipio = (municipio or '').strip()
        direccion = (direccion or '').strip()
        calle = (calle or '').strip()
        entre_calles = (entre_calles or '').strip()
        edificio = (edificio or '').strip()
        apto_o_casa = (apto_o_casa or '').strip()
        es_edificio = bool(es_edificio)
        tipo_entrega = (tipo_entrega or 'DOMICILIO_PROPIO').strip().upper()
        if tipo_entrega not in ('DOMICILIO_PROPIO', 'DOMICILIO_OTRO', 'LOCAL'):
            tipo_entrega = 'DOMICILIO_OTRO' if entrega_otra_persona else 'DOMICILIO_PROPIO'
        if entrega_otra_persona:
            tipo_entrega = 'DOMICILIO_OTRO'
        entrega_otra_persona = tipo_entrega == 'DOMICILIO_OTRO'
        nombre_receptor = (nombre_receptor or '').strip()
        telefono_receptor = (telefono_receptor or '').strip()
        direccion_receptor = (direccion_receptor or '').strip()
        if tipo_entrega == 'LOCAL':
            provincia = ''
            municipio = ''
            calle = entre_calles = edificio = apto_o_casa = ''
            es_edificio = False
            direccion_final = direccion or ''
            direccion_entrega_completa = direccion_final
            nombre_receptor = ''
            telefono_receptor = ''
        else:
            if municipio and not provincia:
                provincia = provincia_para_municipio(municipio) or ''
            if provincia and provincia not in MUNICIPIOS_POR_PROVINCIA:
                raise ValueError('Provincia inválida.')
            if municipio and provincia and municipio not in MUNICIPIOS_POR_PROVINCIA.get(provincia, []):
                raise ValueError('El municipio no pertenece a la provincia seleccionada.')

            partes_dir = []
            if calle:
                partes_dir.append(f"Calle {calle}")
            if entre_calles:
                partes_dir.append(f"e/ {entre_calles}")
            if es_edificio and edificio:
                partes_dir.append(f"Edif. {edificio}")
            if apto_o_casa:
                partes_dir.append(("Apto " if es_edificio else "Casa ") + apto_o_casa)
            direccion_compuesta = ', '.join(partes_dir).strip()
            direccion_final = direccion_compuesta or direccion
            if entrega_otra_persona:
                if not nombre_receptor or not telefono_receptor or not (direccion_receptor or direccion_final):
                    raise ValueError('Los datos del receptor son obligatorios cuando la entrega es para otra persona.')
                direccion_entrega_completa = direccion_receptor or direccion_final
            else:
                nombre_receptor = ''
                telefono_receptor = ''
                direccion_entrega_completa = direccion_final

        estado = ServicioPedido.obtener_o_crear_estado_por_confirmar()
        tasa, _ = tasa_cambio()
        tasa = Decimal(str(tasa or 0))
        if tasa <= 0:
            tasa = TASA_USD_RECOMENDADA

        with transaction.atomic():
            cliente = ServicioPedido._buscar_cliente_por_telefono(telefono)
            if cliente is None:
                cliente = Cliente.objects.create(
                    nombre=nombre,
                    telefono=telefono,
                    direccion=direccion,
                    provincia=provincia,
                    municipio=municipio,
                )
            else:
                campos = []
                if nombre and not (cliente.nombre or '').strip():
                    cliente.nombre = nombre; campos.append('nombre')
                if telefono and not (cliente.telefono or '').strip():
                    cliente.telefono = telefono; campos.append('telefono')
                if direccion and not (cliente.direccion or '').strip():
                    cliente.direccion = direccion; campos.append('direccion')
                if provincia and not (cliente.provincia or '').strip():
                    cliente.provincia = provincia; campos.append('provincia')
                if municipio and not (cliente.municipio or '').strip():
                    cliente.municipio = municipio; campos.append('municipio')
                if campos:
                    cliente.save(update_fields=campos)

            pedidos = []
            interes_partes = []
            for item in items:
                libro_id = item.get('libro_id')
                cantidad = int(item.get('cantidad') or 1)
                if cantidad <= 0:
                    raise ValueError('La cantidad debe ser mayor que cero.')
                libro = Book.objects.filter(pk=libro_id, disponible=True, oculto_catalogo=False).first()
                if libro is None:
                    raise ValueError('Uno de los libros del carrito no está disponible.')

                from core.models import Parametro
                from inventario.services import ServicioInventario
                stock_ok = not ServicioInventario.esquineros_stock_bajo()
                esquineros_hab = stock_ok and str(Parametro.get('acabado_esquineros_habilitado', 1)) != '0'
                es_edicion_especial = bool(libro.edicion_especial)
                lleva_cantos_tintados = es_edicion_especial
                lleva_esquineros = es_edicion_especial or (
                    bool(item.get('esquineros')) and esquineros_hab
                )
                precio_usd = Decimal(str(libro.precio_usd or 0))
                precio_base = (precio_usd * tasa).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
                precio_base = redondear_cup_50(precio_base)
                precio_unitario = (
                    precio_base
                    if es_edicion_especial
                    else _precio_por_acabados(
                        precio_base,
                        libro.paginas or 0,
                        lleva_cantos_tintados,
                        lleva_esquineros,
                    )
                )
                precio_venta = (Decimal(str(precio_unitario)) * cantidad).quantize(Decimal('0.01'))

                anticipo_requerido = (precio_venta / Decimal('2')).quantize(Decimal('0.01'))
                pedido = Pedido.objects.create(
                    cliente=cliente,
                    libro=libro,
                    cantidad=cantidad,
                    lleva_cantos_tintados=lleva_cantos_tintados,
                    lleva_esquineros=lleva_esquineros,
                    precio_usd=precio_usd,
                    tasa_cambio_pedido=tasa,
                    precio_venta=precio_venta,
                    anticipo_requerido=anticipo_requerido,
                    anticipo_recibido=Decimal('0'),
                    saldo_pendiente=precio_venta,
                    estado=estado,
                    tipo_entrega=tipo_entrega,
                    direccion_entrega=direccion_final,
                    telefono_entrega=telefono_receptor if entrega_otra_persona else telefono,
                    calle=calle,
                    entre_calles=entre_calles,
                    edificio=edificio if es_edificio else '',
                    apto_o_casa=apto_o_casa,
                    es_edificio=es_edificio,
                    nombre_receptor=nombre_receptor,
                    telefono_receptor=telefono_receptor,
                    direccion_entrega_completa=direccion_entrega_completa,
                    notas=(notas or '').strip(),
                    es_historico=False,
                )
                pedido.calcular_fecha_entrega()
                pedido.save(update_fields=['fecha_entrega_prometida'])
                ServicioPedido.consumir_materiales(pedido, momento='CONFIRMACION')
                HistorialEstado.objects.create(
                    pedido=pedido,
                    estado_anterior=None,
                    estado_nuevo=estado,
                    usuario='web',
                    notas='Pedido creado desde checkout web (por confirmar)',
                )
                pedidos.append(pedido)
                interes_partes.append(f'{libro.titulo} x{cantidad}')

            total = sum((p.precio_venta for p in pedidos), Decimal('0'))
            interes = '; '.join(interes_partes)[:255]
            notas_lead = f'Checkout web. Total {total} CUP. {notas or ""}'.strip()
            lead = ServicioPedido._upsert_lead_checkout(
                nombre=nombre,
                telefono=telefono,
                interes=interes,
                notas=notas_lead,
            )

        # Notificación fuera de la atomicidad principal de negocio; falla no rompe creación.
        try:
            ServicioPedido._notificar_pedido_por_confirmar(
                pedidos,
                cliente_nombre=nombre,
                telefono=telefono,
                total_cup=total,
                mensaje_cliente=mensaje_cliente,
            )
        except Exception:
            logger.exception('Error notificando pedido por confirmar')

        return {'pedidos': pedidos, 'cliente': cliente, 'lead': lead, 'total_cup': total}

    @staticmethod
    def confirmar_pago_pedido(
        pedido,
        *,
        metodo='EFECTIVO',
        monto_cup=0,
        monto_usd=0,
        tasa_aplicada=None,
        usuario='',
        aplicar_bono_fidelidad=False,
    ):
        from finanzas.services import ServicioFinanzas
        from clientes.models import Lead
        from clientes.services import ServicioFidelidad

        with transaction.atomic():
            pedido = Pedido.objects.select_for_update().select_related('cliente', 'libro', 'estado').get(pk=pedido.pk)
            if not pedido.estado or pedido.estado.nombre != 'Por Confirmar':
                raise ValueError('Solo se pueden confirmar pedidos en estado "Por Confirmar".')

            bono_aplicado = Decimal('0')
            if aplicar_bono_fidelidad and pedido.cliente_id:
                if Decimal(str(pedido.bono_fidelidad_aplicado or 0)) > 0:
                    raise ValueError('Este pedido ya tiene un bono de fidelidad aplicado.')
                bono_disponible = Decimal('0')
                tarjeta = ServicioFidelidad.obtener_tarjeta(pedido.cliente, crear=False)
                if tarjeta:
                    bono_disponible = Decimal(str(tarjeta.bono_saldo or 0))
                if bono_disponible < Decimal('5000.00'):
                    raise ValueError('El cliente no tiene un bono de fidelidad disponible de 5000 CUP.')
                bono_aplicado = Decimal('5000.00')
                if bono_aplicado > 0:
                    mitad = (bono_aplicado / Decimal('2')).quantize(Decimal('0.01'))
                    pedido.precio_venta = max(Decimal('0.00'), Decimal(str(pedido.precio_venta or 0)) - bono_aplicado)
                    pedido.anticipo_requerido = max(Decimal('0.00'), Decimal(str(pedido.anticipo_requerido or 0)) - mitad)
                    pedido.bono_fidelidad_aplicado = (
                        Decimal(str(pedido.bono_fidelidad_aplicado or 0)) + bono_aplicado
                    )
                    pedido.save(update_fields=[
                        'precio_venta',
                        'anticipo_requerido',
                        'bono_fidelidad_aplicado',
                        'saldo_pendiente',
                    ])
                    descuento_real = ServicioFidelidad.aplicar_bono(
                        pedido.cliente,
                        bono_aplicado,
                        pedido=pedido,
                    )
                    if descuento_real != bono_aplicado:
                        raise ValueError('No se pudo aplicar el bono de fidelidad. El saldo pudo haber cambiado.')

            estado_destino = ServicioPedido.obtener_estado_pendiente_impresion()
            monto_cup = Decimal(str(monto_cup or 0))
            monto_usd = Decimal(str(monto_usd or 0))
            anticipo_pendiente = max(
                Decimal('0.00'),
                Decimal(str(pedido.anticipo_requerido or 0)) - Decimal(str(pedido.anticipo_recibido or 0)),
            )
            if aplicar_bono_fidelidad and monto_usd <= 0:
                monto_cup = anticipo_pendiente
            elif monto_cup <= 0 and monto_usd <= 0:
                monto_cup = anticipo_pendiente
            resultado_pago = None
            if monto_cup > 0 or monto_usd > 0:
                resultado_pago = ServicioFinanzas.registrar_pago_mixto(
                    pedido=pedido,
                    monto_cup=monto_cup,
                    monto_usd=monto_usd,
                    tasa_aplicada=tasa_aplicada,
                    metodo=metodo,
                    categoria='ANTICIPO_CLIENTE',
                    permitir_vuelto=True,
                )

            ServicioPedido.cambiar_estado(
                pedido,
                estado_destino.nombre,
                usuario=usuario,
                notas='Pago confirmado desde panel (pedido web)',
            )

            if pedido.cliente_id:
                ServicioPedido._upsert_lead_checkout(
                    nombre=pedido.cliente.nombre,
                    telefono=pedido.cliente.telefono,
                    interes=(pedido.libro.titulo if pedido.libro_id else ''),
                    notas='Pago confirmado; lead convertido.',
                )
                # Marcar convertido explícitamente
                digits = ServicioPedido._normalizar_telefono(pedido.cliente.telefono)
                if digits:
                    for lead in Lead.objects.exclude(estado=Lead.ESTADO_CONVERTIDO).order_by('-fecha_actualizacion', '-id'):
                        cd = ServicioPedido._normalizar_telefono(lead.telefono)
                        if cd and (cd == digits or (len(digits) >= 8 and len(cd) >= 8 and cd[-8:] == digits[-8:])):
                            lead.estado = Lead.ESTADO_CONVERTIDO
                            lead.cliente = pedido.cliente
                            lead.fecha_conversion = timezone.now()
                            lead.save(update_fields=['estado', 'cliente', 'fecha_conversion', 'fecha_actualizacion'])

            pedido.refresh_from_db()
            return pedido, resultado_pago, bono_aplicado

    @staticmethod
    def confirmar_pedidos_masivo(pedido_ids, *, metodo='EFECTIVO', usuario=''):
        """Confirma en una sola transacción todos los pedidos indicados.

        Registra el anticipo requerido de cada pedido en caja, los mueve a
        "Pendiente a impresión" y convierte sus leads. Si un pedido no existe
        o no está en estado "Por Confirmar" no se realiza ningún cambio.
        """
        ids = list(dict.fromkeys(int(pid) for pid in pedido_ids))
        if not ids:
            raise ValueError('Selecciona al menos un pedido para confirmar.')

        with transaction.atomic():
            pedidos = list(
                Pedido.objects.select_for_update()
                .select_related('cliente', 'libro', 'estado')
                .filter(pk__in=ids)
                .order_by('pk')
            )
            encontrados = {pedido.pk for pedido in pedidos}
            faltantes = [pid for pid in ids if pid not in encontrados]
            if faltantes:
                raise ValueError(
                    'Pedido(s) no encontrado(s): '
                    + ', '.join(str(pid) for pid in faltantes)
                )

            invalidos = [
                pedido.pk
                for pedido in pedidos
                if not pedido.estado or pedido.estado.nombre != 'Por Confirmar'
            ]
            if invalidos:
                raise ValueError(
                    'Solo se pueden confirmar pedidos en estado '
                    '"Por Confirmar". Inválidos: '
                    + ', '.join(str(pid) for pid in invalidos)
                )

            confirmados = []
            for pedido in pedidos:
                monto_cup = Decimal(str(pedido.anticipo_requerido or 0))
                pedido_confirmado, resultado_pago, bono_aplicado = (
                    ServicioPedido.confirmar_pago_pedido(
                        pedido,
                        metodo=metodo,
                        monto_cup=monto_cup,
                        usuario=usuario,
                    )
                )
                confirmados.append((pedido_confirmado, resultado_pago, bono_aplicado))

        return confirmados

    @staticmethod
    def limpiar_pedidos_por_confirmar(horas=24):
        limite = timezone.now() - timedelta(hours=int(horas))
        qs = Pedido.objects.filter(estado__nombre='Por Confirmar', fecha_pedido__lt=limite)
        ids = list(qs.values_list('id', flat=True))
        count = qs.count()
        if count:
            qs.delete()
        return {'eliminados': count, 'ids': ids}

    @staticmethod
    def vender_stock(
        pedido,
        monto_cup=0,
        monto_usd=0,
        tasa_aplicada=None,
        metodo='EFECTIVO',
        usuario='',
        notas='',
        cliente_id=None,
    ):
        from finanzas.services import ServicioFinanzas

        with transaction.atomic():
            pedido_bloqueado = (
                Pedido.objects.select_for_update()
                .select_related('libro', 'cliente', 'estado')
                .get(pk=pedido.pk)
            )

            if pedido_bloqueado.estado is None or pedido_bloqueado.estado.nombre != 'En Stock':
                raise ValueError('El pedido no está disponible para venta en tienda.')

            if pedido_bloqueado.cliente_id is not None:
                raise ValueError('El pedido de tienda ya tiene cliente asignado.')

            if cliente_id:
                cliente = Cliente.objects.get(pk=cliente_id)
            else:
                cliente = Cliente.objects.filter(nombre='Cliente en Tienda').first()
                if cliente is None:
                    cliente = Cliente.objects.create(nombre='Cliente en Tienda')

            pedido_bloqueado.cliente = cliente

            resultado = ServicioFinanzas.registrar_pago_mixto(
                pedido=pedido_bloqueado,
                monto_cup=monto_cup,
                monto_usd=monto_usd,
                tasa_aplicada=tasa_aplicada,
                metodo=metodo,
                categoria='VENTA_DIRECTA',
                concepto=f'Venta en tienda - pedido #{pedido_bloqueado.id} - {pedido_bloqueado.libro.titulo}',
                permitir_vuelto=True,
            )

            pedido = ServicioPedido.cambiar_estado(
                pedido_bloqueado,
                'Entregado',
                usuario=usuario,
                notas=notas or 'Venta en tienda',
            )

            ServicioFidelidad.registrar_compra(pedido)

        return resultado

    @staticmethod
    def confirmar_entrega(
        entrega,
        monto_cup=0,
        monto_usd=0,
        tasa_aplicada=None,
        metodo='EFECTIVO',
        usuario='',
        notas='',
    ):
        from finanzas.services import ServicioFinanzas

        with transaction.atomic():
            entrega_bloqueada = (
                Entrega.objects.select_for_update()
                .select_related('cliente')
                .get(pk=entrega.pk)
            )

            if entrega_bloqueada.entregado:
                raise ValueError('Esta entrega ya fue confirmada.')

            resultado = ServicioFinanzas.registrar_pago_entrega(
                entrega_bloqueada,
                monto_cup=monto_cup,
                monto_usd=monto_usd,
                tasa_aplicada=tasa_aplicada,
                metodo=metodo,
            )

            entrega_bloqueada.entregado = True
            entrega_bloqueada.fecha_entrega_real = timezone.now()
            entrega_bloqueada.save(
                update_fields=['entregado', 'fecha_entrega_real']
            )

            pedidos = list(
                Pedido.objects.select_for_update()
                .select_related('libro', 'cliente', 'estado')
                .filter(entregas=entrega_bloqueada)
                .order_by('id')
            )

            for pedido in pedidos:
                if pedido.estado is None or pedido.estado.nombre != 'Entregado':
                    ServicioPedido.cambiar_estado(
                        pedido,
                        'Entregado',
                        usuario=usuario,
                        notas=notas or f'Entrega #{entrega_bloqueada.id} confirmada',
                    )

        return resultado

    @staticmethod
    def cambiar_estado(
        pedido,
        nombre_nuevo_estado,
        usuario='',
        notas='',
        proveedor_id=None,
    ):
        estado_anterior = pedido.estado
        nuevo_estado = Estado.objects.get(nombre=nombre_nuevo_estado)

        if (
            nuevo_estado.nombre == 'Pendiente a Cantos Pintados'
            and not (pedido.libro_id and pedido.libro.edicion_especial)
        ):
            raise ValueError(
                'El estado "Pendiente a Cantos Pintados" solo aplica a pedidos de edición especial.'
            )

        if estado_anterior and estado_anterior.id == nuevo_estado.id:
            return pedido

        tipo_servicio = SERVICIO_POR_ESTADO_PRINCIPAL.get(nuevo_estado.nombre)
        if (
            tipo_servicio
            and not ServicioExterno.objects.filter(
                pedido=pedido,
                tipo=tipo_servicio,
            ).exists()
        ):
            ServicioPedido._resolver_proveedores_servicio(
                tipo_servicio,
                proveedor_id,
            )

        pedido.estado = nuevo_estado
        if nuevo_estado.nombre == 'Entregado':
            pedido.fecha_entrega_real = timezone.now()

        desde_por_confirmar = (
            estado_anterior is not None
            and estado_anterior.nombre == 'Por Confirmar'
            and nuevo_estado.nombre == 'Pendiente a impresión'
        )

        if desde_por_confirmar and pedido.referencia_externa is None:
            pedido.referencia_externa = ServicioPedido.siguiente_referencia_externa()

        pedido.save()

        HistorialEstado.objects.create(
            pedido=pedido,
            estado_anterior=estado_anterior,
            estado_nuevo=nuevo_estado,
            usuario=usuario,
            notas=notas
        )

        if desde_por_confirmar and Decimal(str(pedido.bono_fidelidad_aplicado or 0)) <= 0:
            ServicioFidelidad.registrar_compra(pedido)

        # Acciones automáticas
        if nuevo_estado.nombre == 'Pendiente a Cantos Pintados':
            ServicioPedido.crear_servicio_cantos_pintados(pedido, proveedor_id)

        elif nuevo_estado.nombre == 'Pendiente a Carátula':
            ServicioPedido.crear_servicio_portada(pedido, proveedor_id)

        elif nuevo_estado.nombre == 'Pendiente a Encuadernado':
            ServicioPedido.crear_servicio_encuadernado(pedido, proveedor_id)

        elif nuevo_estado.nombre == 'Entregado':
            entrega = pedido.entregas.select_related('cliente').order_by('id').first()

            with transaction.atomic():
                if entrega and not entrega.entregado:
                    entrega.pedidos.remove(pedido)

                ServicioPedido.cobrar_saldo(pedido)

        return pedido

    @staticmethod
    def _obtener_o_crear_lote(proveedor, tipo):
        """Devuelve el lote ABIERTO del proveedor+tipo creado en las últimas 2 horas, o crea uno nuevo."""
        hace_dos_horas = timezone.now() - timedelta(hours=2)

        lote = LoteServicio.objects.filter(
            proveedor=proveedor,
            tipo=tipo,
            estado='ABIERTO',
            fecha_apertura__gte=hace_dos_horas
        ).order_by('-fecha_apertura').first()

        if not lote:
            lote = LoteServicio.objects.create(
                proveedor=proveedor,
                tipo=tipo
            )
        return lote

    @staticmethod
    def _obtener_o_crear_lote_pendiente(tipo):
        """Lote sin proveedor para servicios con varios proveedores disponibles."""
        hace_dos_horas = timezone.now() - timedelta(hours=2)
        lote = LoteServicio.objects.filter(
            proveedor__isnull=True,
            tipo=tipo,
            estado='PENDIENTE_ASIGNACION',
            fecha_apertura__gte=hace_dos_horas,
        ).order_by('-fecha_apertura').first()
        if not lote:
            lote = LoteServicio.objects.create(
                proveedor=None,
                tipo=tipo,
                estado='PENDIENTE_ASIGNACION',
            )
        return lote

    @staticmethod
    def _proveedores_activos_para_servicio(tipo_servicio):
        tipo_proveedor = PROVEEDOR_POR_SERVICIO.get(tipo_servicio)
        if not tipo_proveedor:
            return []
        return list(
            Proveedor.objects.filter(tipo=tipo_proveedor, activo=True).order_by('nombre')
        )

    @staticmethod
    def _resolver_proveedores_servicio(tipo_servicio, proveedor_id=None):
        tipo_proveedor = PROVEEDOR_POR_SERVICIO.get(tipo_servicio)
        if not tipo_proveedor:
            return []
        if proveedor_id:
            proveedor = Proveedor.objects.filter(
                pk=proveedor_id,
                tipo=tipo_proveedor,
                activo=True,
            ).first()
            if not proveedor:
                raise ValueError(
                    'El proveedor seleccionado no es válido para este servicio.'
                )
            return [proveedor]

        proveedores = ServicioPedido._proveedores_activos_para_servicio(
            tipo_servicio
        )
        if not proveedores:
            raise ProveedorServicioRequerido(
                tipo_servicio,
                [],
                'No hay proveedores activos configurados para este servicio.',
            )
        if len(proveedores) > 1:
            raise ProveedorServicioRequerido(tipo_servicio, proveedores)
        return proveedores

    @staticmethod
    def validar_proveedores_para_cambio(pedidos, nombre_estado, proveedor_id=None):
        tipo_servicio = SERVICIO_POR_ESTADO_PRINCIPAL.get(nombre_estado)
        if not tipo_servicio:
            return
        pedido_ids = [pedido.id for pedido in pedidos]
        if not pedido_ids:
            return
        existentes = set(
            ServicioExterno.objects.filter(
                pedido_id__in=pedido_ids,
                tipo=tipo_servicio,
            ).values_list('pedido_id', flat=True)
        )
        if len(existentes) < len(set(pedido_ids)):
            ServicioPedido._resolver_proveedores_servicio(
                tipo_servicio,
                proveedor_id,
            )

    @staticmethod
    def monto_servicio_para_proveedor(proveedor, monto_cup=Decimal('0')):
        """Devuelve el monto en CUP para un servicio de un proveedor.

        Si el proveedor cobra en USD y tiene un costo base configurado, el
        monto se recalcula multiplicando ese costo por la tasa de cambio
        actual del sistema. En caso contrario se devuelve ``monto_cup``.
        """
        monto_cup = Decimal(str(monto_cup or 0))
        if not proveedor or not proveedor.cobra_en_usd:
            return monto_cup
        costo_usd = Decimal(str(proveedor.costo_base_usd or 0))
        if costo_usd <= 0:
            return monto_cup
        from finanzas.services import ServicioFinanzas

        tasa = ServicioFinanzas.obtener_tasa_usd_cup()
        return (costo_usd * tasa).quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )

    @staticmethod
    def _crear_servicio_externo(pedido, tipo, monto, proveedor_id=None, usar_monto_exacto=False):
        """Crea el servicio con el proveedor resuelto y su lote correspondiente."""
        if ServicioExterno.objects.filter(pedido=pedido, tipo=tipo).exists():
            return
        proveedores = ServicioPedido._resolver_proveedores_servicio(
            tipo,
            proveedor_id,
        )
        if not proveedores:
            return
        proveedor = proveedores[0]
        if not usar_monto_exacto:
            monto = ServicioPedido.monto_servicio_para_proveedor(
                proveedor,
                monto,
            )
        lote = ServicioPedido._obtener_o_crear_lote(proveedor, tipo)
        ServicioExterno.objects.create(
            pedido=pedido,
            proveedor=proveedor,
            tipo=tipo,
            monto=monto,
            estado='SOLICITADO',
            lote=lote,
        )

    @staticmethod
    def consumir_materiales(pedido, momento='ENTREGA'):
        from inventario.services import ServicioInventario
        return ServicioInventario.consumir_materiales_pedido(pedido, momento)

    @staticmethod
    def crear_servicio_portada(pedido, proveedor_id=None):
        monto = Parametro.get('precio_portada', Decimal('1120.40'))
        ServicioPedido._crear_servicio_externo(
            pedido,
            'PORTADA',
            monto,
            proveedor_id,
        )

    @staticmethod
    def crear_servicio_encuadernado(pedido, proveedor_id=None):
        paginas_grueso = int(Parametro.get('paginas_para_grueso', 300) or 300)
        if pedido.paginas > paginas_grueso:
            monto = Parametro.get('precio_encuadernacion_grueso', 500)
        else:
            monto = Parametro.get('precio_encuadernacion', 500)
        ServicioPedido._crear_servicio_externo(
            pedido,
            'ENCUADERNADO',
            monto,
            proveedor_id,
        )

    @staticmethod
    def crear_servicio_cantos_pintados(pedido, proveedor_id=None):
        libro = getattr(pedido, 'libro', None)
        monto_editado = Decimal('0')
        if libro is not None and libro.edicion_especial:
            monto_editado = Decimal(str(libro.costo_cantos_pintados_edicion or 0))
        if monto_editado > 0:
            monto = monto_editado
            usar_monto_exacto = True
        else:
            monto = Parametro.get('precio_cantos_pintados', 2500)
            usar_monto_exacto = False
        ServicioPedido._crear_servicio_externo(
            pedido,
            'CANTOS_PINTADOS',
            monto,
            proveedor_id,
            usar_monto_exacto=usar_monto_exacto,
        )

    @staticmethod
    def cobrar_saldo(pedido):
        """Al entregar, registra el cobro del saldo en caja si queda pendiente."""
        from finanzas.services import ServicioFinanzas

        if pedido.saldo_pendiente > 0:
            ServicioFinanzas.registrar_saldo(pedido, monto=pedido.saldo_pendiente)

    @staticmethod
    def verificar_y_cerrar_lote(lote):
        """Si todos los servicios del lote están PAGADOS, cierra el lote como PAGADO."""
        if not lote:
            return False
        if lote.estado == 'PAGADO':
            return False
        total = lote.servicios.count()
        pagados = lote.servicios.filter(estado='PAGADO').count()
        if total > 0 and total == pagados:
            lote.estado = 'PAGADO'
            lote.fecha_pago = timezone.now()
            if not lote.fecha_cierre:
                lote.fecha_cierre = timezone.now()
            lote.save()
            return True
        return False


def cobrar_saldo_anticipado(
    pedido,
    monto=None,
    usuario=None,
    notas="",
    moneda_pago='CUP',
    tasa_cambio_aplicada=None,
):
    """
    Registra el cobro del saldo pendiente de un pedido antes de que esté entregado.
    - pedido: instancia de Pedido
    - monto: si es None, cobra todo el saldo_pendiente (o el mayor entero en USD).
    - moneda_pago: CUP o USD.
    - tasa_cambio_aplicada: obligatoria para pagos en USD; si falta se usa la actual.
    - Devuelve el MovimientoCaja creado.
    - Lanza ValueError si el pedido ya está pagado, está entregado, es histórico,
      o el monto es inválido.
    """
    from finanzas.services import ServicioFinanzas

    pedido_original = pedido

    with transaction.atomic():
        pedido = (
            Pedido.objects.select_for_update()
            .select_related('cliente', 'libro', 'estado')
            .get(pk=pedido.pk)
        )

        if pedido.es_historico:
            raise ValueError('No se puede cobrar el saldo de un pedido histórico.')

        if pedido.estado and pedido.estado.nombre == 'Entregado':
            raise ValueError('No se puede cobrar el saldo de un pedido entregado.')

        saldo = Decimal(str(pedido.saldo_pendiente or 0)).quantize(Decimal('0.01'))
        if saldo <= 0:
            raise ValueError('Este pedido ya está pagado en su totalidad')

        moneda = (moneda_pago or 'CUP').upper()

        if monto is None:
            if moneda == 'USD':
                tasa = (
                    Decimal(str(tasa_cambio_aplicada))
                    if tasa_cambio_aplicada not in (None, '')
                    else ServicioFinanzas.obtener_tasa_usd_cup()
                )
                if tasa <= 0:
                    raise ValueError('La tasa de cambio debe ser mayor que cero.')
                monto_cobro = (saldo / tasa).to_integral_value(
                    rounding=ROUND_FLOOR
                )
                if monto_cobro <= 0:
                    raise ValueError(
                        'El saldo pendiente es menor a 1 USD; cobra el resto en CUP.'
                    )
            else:
                monto_cobro = saldo
        else:
            try:
                monto_cobro = Decimal(str(monto))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError('El monto a cobrar no es válido.') from exc

        monto_cobro, monto_cup, moneda, tasa = ServicioFinanzas.normalizar_pago(
            monto_cobro,
            moneda_pago=moneda,
            tasa_cambio_aplicada=tasa_cambio_aplicada,
        )

        if monto_cup > saldo:
            raise ValueError('El monto a cobrar no puede superar el saldo pendiente.')

        cliente = pedido.cliente.nombre if pedido.cliente else 'Sin cliente'
        concepto = f'Saldo pedido #{pedido.id} - {cliente} - {pedido.libro.titulo}'
        if moneda == 'USD':
            concepto = f'{concepto} @ {tasa.normalize():f} CUP/USD'
        concepto = concepto[:200]

        movimiento = ServicioFinanzas.registrar_saldo(
            pedido,
            monto=monto_cobro,
            moneda=moneda,
            tasa_cambio_aplicada=tasa,
            concepto=concepto,
        )
        if movimiento is None:
            raise ValueError('No se pudo registrar el cobro del saldo.')

        logger.info(
            'Cobro anticipado de saldo registrado: pedido=%s monto=%s moneda=%s tasa=%s usuario=%s notas=%s',
            pedido.id,
            monto_cobro,
            moneda,
            tasa,
            usuario,
            notas,
        )

    pedido_original.anticipo_recibido = pedido.anticipo_recibido
    pedido_original.saldo_pendiente = pedido.saldo_pendiente

    return movimiento


# ============================================================
# CATÁLOGO DE LIBROS (PDF)
# ============================================================
class ServicioCatalogo:
    """Prepara el catálogo de libros y lo renderiza como PDF."""

    @staticmethod
    def obtener_contexto():
        libros = list(
            Book.objects.filter(oculto_catalogo=False).order_by('titulo')
        )
        return {
            'libros': [
                {
                    'titulo': libro.titulo,
                    'autor': libro.autor or '—',
                    'precio_formateado': f"${libro.precio:,.2f}",
                }
                for libro in libros
            ],
            'total_libros': len(libros),
            'fecha_generacion': timezone.localtime(timezone.now()),
        }

    @staticmethod
    def generar_pdf():
        from django.template.loader import render_to_string
        from weasyprint import HTML

        contexto = ServicioCatalogo.obtener_contexto()
        html = render_to_string('pedidos/catalogo_pdf.html', contexto)
        return HTML(string=html).write_pdf()


def _formatear_medida_lomo(valor):
    texto = format(valor.normalize(), 'f')
    if '.' in texto:
        texto = texto.rstrip('0').rstrip('.')
    return texto or '0'


def procesar_medidas_lomo(texto, usuario=''):
    lineas = []
    originales = []
    for original in str(texto or '').splitlines():
        linea = original.strip()
        if not linea:
            continue
        originales.append(linea)
        coincidencia = REGLA_LINEA_LOMO.match(linea)
        if not coincidencia:
            continue

        referencia = int(coincidencia.group(1))
        medida = Decimal(coincidencia.group(2).replace(',', '.'))
        nueva_medida = medida + MEDIDA_LOMO_INCREMENTO
        lineas.append({
            'original': linea,
            'referencia': referencia,
            'medida_original': _formatear_medida_lomo(medida),
            'nueva_medida': _formatear_medida_lomo(nueva_medida),
            'asterisco': coincidencia.group(3) or '',
        })

    pedidos = {}
    referencias = [linea['referencia'] for linea in lineas]
    if referencias:
        pedidos = {
            pedido.referencia_externa: pedido
            for pedido in Pedido.objects.filter(referencia_externa__in=referencias)
            .select_related('libro')
        }

    resultados = []
    with transaction.atomic():
        for linea in lineas:
            pedido = pedidos.get(linea['referencia'])
            titulo = pedido.libro.titulo if pedido and pedido.libro_id else 'No encontrado'
            linea['titulo'] = titulo
            linea['encontrado'] = bool(titulo)
            linea['resultado'] = (
                f"{linea['referencia']}-{titulo} "
                f"({linea['nueva_medida']} cm){linea['asterisco']}"
            )
            resultados.append(linea['resultado'])

            registro, creado = HistorialMedidaLomo.objects.get_or_create(
                referencia_externa=linea['referencia'],
                medida_original=Decimal(linea['medida_original']),
                nueva_medida=Decimal(linea['nueva_medida']),
                asterisco=bool(linea['asterisco']),
                defaults={
                    'pedido': pedido,
                    'titulo': titulo,
                    'usuario': usuario or '',
                },
            )
            if not creado:
                registro.veces += 1
                registro.titulo = titulo
                if usuario:
                    registro.usuario = usuario
                registro.save(
                    update_fields=['veces', 'titulo', 'usuario', 'ultima_fecha']
                )

    return {
        'lineas': lineas,
        'resultado': '\n'.join(resultados),
        'procesadas': len(lineas),
        'omitidas': len(originales) - len(lineas),
    }


def obtener_historial_medidas_lomo():
    registros = HistorialMedidaLomo.objects.select_related('pedido').order_by(
        'referencia_externa', '-ultima_fecha'
    )
    return [
        {
            'id': registro.id,
            'referencia_externa': registro.referencia_externa,
            'titulo': registro.titulo or 'No encontrado',
            'medida_original': _formatear_medida_lomo(registro.medida_original),
            'nueva_medida': _formatear_medida_lomo(registro.nueva_medida),
            'asterisco': bool(registro.asterisco),
            'veces': registro.veces,
            'fecha': timezone.localtime(registro.fecha).strftime('%d/%m/%Y %H:%M'),
            'ultima_fecha': timezone.localtime(
                registro.ultima_fecha
            ).strftime('%d/%m/%Y %H:%M'),
            'usuario': registro.usuario,
        }
        for registro in registros
    ]
