"""Oficina Virtual: briefings proactivos de los agentes de IA.

Recopila los datos clave del ERP y pide a OpenRouter un informe breve para
cada rol (CFO, COO, CMO). El CEO sintetiza los otros tres briefings.

Si OpenRouter no esta configurado o falla, se devuelve un analisis
automatico basado en los mismos datos para que el panel siga siendo util.
"""

import json
import logging
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .services import (
    dashboard_clientes,
    dashboard_distribucion_utilidades,
    dashboard_fidelidad,
    dashboard_finanzas,
    dashboard_produccion,
    dashboard_resumen,
    normalizar_periodo,
    proyeccion_flujo_caja_4_semanas,
    generar_informe_lunes,
)


OPENROUTER_URL = os.environ.get(
    'OPENROUTER_URL', 'https://openrouter.ai/api/v1/chat/completions'
)
MODELO_POR_DEFECTO = 'google/gemini-2.5-flash-lite'
ROLES = ('CFO', 'COO', 'CMO')
PRIORIDADES_VALIDAS = ('alta', 'media', 'baja')
TIMEOUT_SEGUNDOS = 45

logger = logging.getLogger('core.oficina')

MENSAJES_ERROR_IA = {
    'config': 'La IA no esta configurada en el servidor (falta OPENROUTER_API_KEY).',
    'red': 'No se pudo conectar con OpenRouter; revisa la salida a internet del servidor.',
    'timeout': 'OpenRouter tardo demasiado en responder.',
    'auth': 'OpenRouter rechazo la clave (401); revisa OPENROUTER_API_KEY.',
    'creditos': 'OpenRouter no tiene creditos disponibles (402).',
    'modelo': 'El modelo configurado no esta disponible (404).',
    'limite': 'OpenRouter limito las solicitudes (429); intenta de nuevo en un momento.',
    'http': 'OpenRouter devolvio un error inesperado.',
    'json': 'OpenRouter devolvio una respuesta invalida.',
    'vacia': 'OpenRouter no devolvio contenido.',
}


class ErrorOficina(Exception):
    """Error controlado al generar el briefing."""

    def __init__(self, mensaje, codigo='desconocido', detalle=''):
        super().__init__(mensaje)
        self.codigo = codigo
        self.detalle = detalle


def _error(codigo, detalle=''):
    mensaje = MENSAJES_ERROR_IA.get(codigo, 'No se pudo consultar la IA.')
    logger.warning(
        'Oficina Virtual [%s]: %s %s', codigo, mensaje, detalle
    )
    return ErrorOficina(mensaje, codigo=codigo, detalle=detalle)


def _mensaje_error_ia(error):
    if error is None:
        return None
    codigo = getattr(error, 'codigo', 'desconocido')
    return MENSAJES_ERROR_IA.get(
        codigo, 'No se pudo consultar la IA.'
    )


def _detalle_error_ia(error):
    if error is None:
        return None
    detalle = (getattr(error, 'detalle', '') or '').strip()
    return detalle[:200] or None


def _modelo():
    return (
        os.environ.get('OFICINA_MODEL')
        or os.environ.get('OPENROUTER_MODEL')
        or MODELO_POR_DEFECTO
    )


def _fmt(valor):
    try:
        numero = float(valor or 0)
    except (TypeError, ValueError):
        numero = 0.0
    texto = f'{numero:,.2f}'
    return (
        texto.replace(',', 'X').replace('.', ',').replace('X', '.')
    )


def _recopilar_datos(desde, hasta, modo):
    incluir_historial = modo == 'global'
    return {
        'resumen': dashboard_resumen(
            desde,
            hasta,
            incluir_historial=incluir_historial,
            modo=modo,
        ),
        'finanzas': dashboard_finanzas(
            desde, hasta, incluir_historial=incluir_historial
        ),
        'flujo': proyeccion_flujo_caja_4_semanas(
            desde, hasta, incluir_historial=incluir_historial
        ),
        'utilidad': dashboard_distribucion_utilidades(
            desde, hasta, incluir_historial=incluir_historial
        ),
        'produccion': dashboard_produccion(desde, hasta),
        'clientes': dashboard_clientes(desde, hasta),
        'fidelidad': dashboard_fidelidad(desde, hasta),
    }


def _primeros(lista, cantidad):
    return list(lista or [])[:cantidad]


def _datos_cfo(datos):
    resumen = datos['resumen'].get('kpis') or {}
    finanzas = datos['finanzas'].get('kpis') or {}
    flujo = datos['flujo'].get('kpis') or {}
    utilidad = (datos.get('utilidad') or {}).get('kpis') or {}
    return {
        'caja_y_utilidad': {
            'saldo_caja_cup': resumen.get('saldo_caja_cup'),
            'total_disponible_cup': resumen.get('total_disponible_cup'),
            'utilidades_operativas': resumen.get('utilidades_operativas'),
            'margen_operativo': resumen.get('margen_operativo'),
            'gastos_operativos': resumen.get('gastos_operativos'),
            'deuda_clientes': resumen.get('deuda_clientes'),
            'dinero_proyectado': resumen.get('dinero_proyectado'),
            'ingresos_caja': finanzas.get('total_ingresos'),
            'gastos_caja': finanzas.get('total_gastos'),
            'utilidades_caja': finanzas.get('utilidades'),
            'pendientes_por_cobrar': finanzas.get('pendientes_por_cobrar'),
            'pasivos': finanzas.get('pasivos'),
            'liquidez_estado': finanzas.get('liquidez_estado'),
            'liquidez_mensaje': finanzas.get('liquidez_mensaje'),
        },
        'proyeccion_4_semanas': {
            'saldo_inicial_cup': flujo.get('saldo_inicial_cup'),
            'saldo_final_cup': flujo.get('saldo_final_cup'),
            'saldo_minimo_cup': flujo.get('saldo_minimo_cup'),
            'entradas_4_semanas_cup': flujo.get('entradas_4_semanas_cup'),
            'salidas_4_semanas_cup': flujo.get('salidas_4_semanas_cup'),
            'flujo_neto_4_semanas_cup': flujo.get(
                'flujo_neto_4_semanas_cup'
            ),
            'riesgo_liquidez': flujo.get('riesgo_liquidez'),
            'semana_riesgo': flujo.get('semana_riesgo'),
            'materiales_4_semanas_cup': flujo.get(
                'materiales_4_semanas_cup'
            ),
        },
        'retiro_seguro': {
            'utilidad_retirable': utilidad.get('utilidad_retirable'),
            'efectivo_cup': utilidad.get('efectivo_cup'),
            'obligaciones_cup': utilidad.get('obligaciones_cup'),
            'salarios_pendientes_cup': utilidad.get('salarios_pendientes_cup'),
            'reserva_cup': utilidad.get('reserva_cup'),
            'utilidad_acumulada_cup': utilidad.get('utilidad_acumulada_cup'),
            'total_retirado_cup': utilidad.get('total_retirado_cup'),
        },
        'rentabilidad': {
            'precio_venta': (
                resumen.get('ventas')
                or resumen.get('ventas_operativas')
                or finanzas.get('total_ingresos')
            ),
            'costo_produccion': (
                resumen.get('costo_produccion_operativo')
                or finanzas.get('costo_produccion_operativo')
            ),
            'costo_produccion_estimado_entregados': resumen.get(
                'costo_produccion_estimado_entregados'
            ),
            'costo_consumo_inventario_periodo': resumen.get(
                'costo_consumo_inventario_periodo'
            ),
            'criterio_costo_produccion': (
                'El costo real de inventario se asigna por pedido. Los '
                'envases de consumo masivo se reparten entre los pedidos del '
                'rango; nunca se atribuyen completos a un solo pedido. El '
                'costo estimado por pedido sale del costeador.'
            ),
            'margen': resumen.get('margen'),
            'margen_operativo': (
                resumen.get('margen_operativo')
                or finanzas.get('margen_operativo')
            ),
            'margen_por_pedido_entregado': resumen.get(
                'margen_por_pedido_entregado'
            ),
            'margen_contribucion': resumen.get('margen_contribucion'),
            'ganancia_promedio_pedido': resumen.get(
                'ganancia_promedio_pedido'
            ),
            'ingresos_operativos': resumen.get('ingresos_operativos'),
            'gastos_operativos': resumen.get('gastos_operativos'),
            'utilidades_operativas': resumen.get('utilidades_operativas'),
            'punto_equilibrio': resumen.get('punto_equilibrio'),
        },
    }


def _datos_coo(datos):
    produccion = datos['produccion']
    return {
        'kpis': produccion.get('kpis') or {},
        'tiempos_por_estado': produccion.get('tiempos_por_estado') or [],
        'pedidos_estancados': _primeros(
            produccion.get('pedidos_estancados_data'), 8
        ),
        'materiales_criticos': produccion.get('materiales_criticos') or [],
    }


def _datos_cmo(datos):
    resumen = datos['resumen'].get('kpis') or {}
    clientes = datos['clientes']
    fidelidad = datos['fidelidad']
    return {
        'ventas': {
            'total_pedidos': resumen.get('total_pedidos'),
            'clientes_unicos': resumen.get('clientes_unicos'),
            'ingresos_operativos': resumen.get('ingresos_operativos'),
            'ventas_operativas': resumen.get('ventas_operativas'),
        },
        'clientes': clientes.get('kpis') or {},
        'fidelidad': fidelidad.get('kpis') or {},
        'clientes_vip': _primeros(clientes.get('clientes_vip_lista'), 8),
        'clientes_en_riesgo': _primeros(
            clientes.get('clientes_riesgo_lista'), 8
        ),
        'clientes_por_expirar': _primeros(
            fidelidad.get('clientes_riesgo_lista'), 8
        ),
        'bonos_pendientes': _primeros(
            fidelidad.get('bonos_pendientes_lista'), 8
        ),
    }


SYSTEM_PROMPTS = {
    'CFO': (
        'Eres el CFO (Director Financiero) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Analizas datos del ERP y das un '
        'briefing financiero breve y accionable al dueno. Enfocate en riesgo de '
        'liquidez, exceso de gastos, cobros pendientes y cuanto puede retirar '
        'con seguridad. Usa cifras concretas cuando existan. Habla en espanol, '
        'en segunda persona, sin tecnicismos innecesarios. Maximo 120 palabras. '
        'Responde SOLO con un objeto JSON valido con las claves "mensaje" '
        '(texto) y "prioridad" ("alta" si hay riesgo o perdida, "media" si '
        'requiere atencion, "baja" si hay estabilidad u oportunidad). No '
        'incluyas markdown ni texto fuera del JSON.'
    ),
    'COO': (
        'Eres el COO (Director de Operaciones) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Analizas la produccion del taller '
        'y das un briefing breve y accionable al dueno. Identifica cuellos de '
        'botella, pedidos estancados, tiempos por estado y faltantes de '
        'materiales. Propone acciones concretas y priorizadas. Usa cifras '
        'concretas cuando existan. Habla en espanol, en segunda persona. Maximo '
        '120 palabras. Responde SOLO con un objeto JSON valido con las claves '
        '"mensaje" (texto) y "prioridad" ("alta" si hay pedidos estancados o '
        'faltantes criticos, "media" si requiere atencion, "baja" si todo fluye). '
        'No incluyas markdown ni texto fuera del JSON.'
    ),
    'CMO': (
        'Eres el CMO (Director de Marketing) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Analizas clientes, fidelidad y '
        'ventas y das un briefing breve y accionable al dueno. Sugiere campanas '
        'concretas para clientes VIP, clientes en riesgo y bonos pendientes. '
        'Usa nombres y cifras cuando existan. Habla en espanol, en segunda '
        'persona. Maximo 120 palabras. Responde SOLO con un objeto JSON valido '
        'con las claves "mensaje" (texto) y "prioridad" ("alta" si hay fuga de '
        'clientes valiosos, "media" si hay oportunidades claras, "baja" si la '
        'base esta estable). No incluyas markdown ni texto fuera del JSON.'
    ),
    'CEO': (
        'Eres el CEO de Vargas Editorial, una empresa cubana de edicion y '
        'encuadernacion. Recibes los briefings del CFO, COO y CMO y debes '
        'sintetizar en 1 o 2 parrafos la vision general del negocio: que es lo '
        'mas urgente, como se conectan las areas y cual es la accion clave de '
        'la semana. Habla en espanol, en segunda persona, con tono ejecutivo. '
        'No repitas los briefings literalmente. Maximo 150 palabras. Responde '
        'SOLO con un objeto JSON valido con las claves "mensaje" (texto) y '
        '"prioridad" ("alta", "media" o "baja"). No incluyas markdown ni texto '
        'fuera del JSON.'
    ),
}


def _contexto_periodo(desde, hasta, modo):
    if modo == 'global' or not (desde and hasta):
        return 'Historial completo (sin filtro de fechas)'
    etiquetas = {
        'anual': 'Ano actual',
        'mensual': 'Mes actual',
        'semanal': 'Semana actual',
        'personalizado': 'Rango personalizado',
    }
    etiqueta = etiquetas.get(modo, 'Periodo')
    return f'{etiqueta}: {desde.isoformat()} al {hasta.isoformat()}'


def _llamar_openrouter(system_prompt, user_prompt):
    api_key = os.environ.get('OPENROUTER_API_KEY')
    if not api_key:
        raise _error('config')

    cuerpo = json.dumps({
        'model': _modelo(),
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': 0.4,
        'max_tokens': 600,
    }).encode('utf-8')

    peticion = urllib.request.Request(
        OPENROUTER_URL,
        data=cuerpo,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'HTTP-Referer': os.environ.get(
                'FRONTEND_URL', 'http://localhost:3000'
            ),
            'X-Title': 'Vargas ERP - Oficina Virtual',
        },
        method='POST',
    )

    try:
        with urllib.request.urlopen(
            peticion, timeout=TIMEOUT_SEGUNDOS
        ) as respuesta:
            payload = json.loads(respuesta.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        detalle = error.read().decode('utf-8', 'replace')[:300]
        if error.code == 401:
            codigo = 'auth'
        elif error.code == 402:
            codigo = 'creditos'
        elif error.code == 404:
            codigo = 'modelo'
        elif error.code == 429:
            codigo = 'limite'
        else:
            codigo = 'http'
        raise _error(
            codigo, f'HTTP {error.code}: {detalle}'
        ) from error
    except TimeoutError as error:
        raise _error('timeout', str(error)) from error
    except urllib.error.URLError as error:
        raise _error('red', str(getattr(error, 'reason', error))) from error
    except OSError as error:
        raise _error('red', str(error)) from error
    except json.JSONDecodeError as error:
        raise _error('json', str(error)) from error

    if not isinstance(payload, dict):
        raise _error('json', 'La respuesta no es un objeto JSON.')

    opciones = payload.get('choices') or []
    if not opciones:
        raise _error('vacia', 'Sin choices en la respuesta.')

    primera = opciones[0] if isinstance(opciones[0], dict) else {}
    mensaje = primera.get('message')
    contenido = mensaje.get('content') if isinstance(mensaje, dict) else None
    if not isinstance(contenido, str) or not contenido.strip():
        raise _error('vacia', 'Contenido vacio en la respuesta.')
    return contenido.strip()


def _normalizar_prioridad(valor):
    texto = str(valor or '').strip().lower()
    if texto in ('alta', 'high', 'critica', 'critico', 'urgente'):
        return 'alta'
    if texto in ('baja', 'low', 'oportunidad', 'estable', 'ok'):
        return 'baja'
    return 'media'


def _parsear_respuesta(texto, prioridad_defecto='media'):
    limpio = (texto or '').strip()
    if limpio.startswith('```'):
        limpio = limpio.strip('`').strip()
        if limpio.lower().startswith('json'):
            limpio = limpio[4:].strip()

    inicio = limpio.find('{')
    fin = limpio.rfind('}')
    if inicio != -1 and fin > inicio:
        try:
            data = json.loads(limpio[inicio:fin + 1])
        except (TypeError, ValueError):
            data = None
        if isinstance(data, dict):
            mensaje = data.get('mensaje') or data.get('message') or ''
            mensaje = str(mensaje).strip()
            if mensaje:
                return {
                    'mensaje': mensaje,
                    'prioridad': _normalizar_prioridad(
                        data.get('prioridad') or data.get('priority')
                    ),
                }

    return {
        'mensaje': limpio or 'Sin analisis disponible.',
        'prioridad': _normalizar_prioridad(prioridad_defecto),
    }


def _prompt_datos(rol, contexto, datos):
    return (
        f'Contexto del periodo: {contexto}.\n'
        f'Datos del ERP para el agente {rol} (montos en CUP):\n'
        f'{json.dumps(datos, ensure_ascii=False, default=str)}\n\n'
        'Analiza solo estos datos, no inventes cifras y responde con el JSON '
        'solicitado.'
    )


def _fallback_cfo(datos):
    caja = datos['caja_y_utilidad']
    flujo = datos['proyeccion_4_semanas']
    riesgo = bool(flujo.get('riesgo_liquidez'))
    mensaje = (
        f"Saldo proyectado a 4 semanas: ${_fmt(flujo.get('saldo_final_cup'))} "
        f"(minimo ${_fmt(flujo.get('saldo_minimo_cup'))}). "
        f"Utilidad operativa: ${_fmt(caja.get('utilidades_operativas'))}; "
        f"utilidad de caja: ${_fmt(caja.get('utilidades_caja'))}. "
        f"Por cobrar: ${_fmt(caja.get('pendientes_por_cobrar'))}. "
    )
    if riesgo:
        mensaje += (
            f"Riesgo de liquidez en {flujo.get('semana_riesgo') or 'las proximas semanas'}: "
            'reduce gastos o adelanta cobros.'
        )
        prioridad = 'alta'
    elif (caja.get('utilidades_caja') or 0) <= 0:
        mensaje += 'La caja no esta generando utilidad; revisa los gastos.'
        prioridad = 'media'
    else:
        mensaje += 'Liquidez estable; puedes mantener la operacion y evaluar un retiro prudente.'
        prioridad = 'baja'
    return {'mensaje': f'Analisis automatico: {mensaje}', 'prioridad': prioridad}


def _fallback_coo(datos):
    kpis = datos['kpis']
    estancados = datos['pedidos_estancados']
    materiales = [
        m for m in datos['materiales_criticos'] if m.get('estado') != 'OK'
    ]
    mensaje = (
        f"{kpis.get('pedidos_estancados', 0)} pedidos estancados; "
        f"lead time promedio {kpis.get('lead_time_dias', 0)} dias; "
        f"capacidad {kpis.get('capacidad_semanal', 0)} libros por semana. "
    )
    if estancados:
        primero = estancados[0]
        mensaje += (
            f"El mas antiguo lleva {primero.get('dias')} dias en "
            f"{primero.get('estado')}. "
        )
    if materiales:
        detalle = ', '.join(
            f"{m.get('material')} (faltan {m.get('faltante')} "
            f"{m.get('unidad')})"
            for m in materiales
        )
        mensaje += f'Materiales en alerta: {detalle}.'
        prioridad = 'alta'
    elif estancados:
        prioridad = 'media'
    else:
        prioridad = 'baja'
    return {'mensaje': f'Analisis automatico: {mensaje}', 'prioridad': prioridad}


def _fallback_cmo(datos):
    clientes = datos['clientes']
    fidelidad = datos['fidelidad']
    en_riesgo = datos['clientes_en_riesgo']
    mensaje = (
        f"{clientes.get('clientes_en_riesgo', 0)} clientes en riesgo y "
        f"{clientes.get('clientes_vip', 0)} VIP. "
        f"{fidelidad.get('clientes_con_bono', 0)} con bono pendiente "
        f"(${_fmt(fidelidad.get('bono_pendiente_total'))}). "
    )
    if en_riesgo:
        primero = en_riesgo[0]
        mensaje += (
            f"Empieza por {primero.get('nombre')}, que lleva "
            f"{primero.get('dias_sin_comprar')} dias sin comprar. "
        )
    mensaje += 'Activa una campana de recuperacion y recordatorio de bonos.'
    prioridad = (
        'alta'
        if (clientes.get('clientes_en_riesgo') or 0) > 0
        else 'media'
    )
    return {'mensaje': f'Analisis automatico: {mensaje}', 'prioridad': prioridad}


FALLBACKS = {
    'CFO': _fallback_cfo,
    'COO': _fallback_coo,
    'CMO': _fallback_cmo,
}


def _ejecutar_agente(rol, contexto, datos):
    fallback = FALLBACKS[rol](datos)
    system_prompt = SYSTEM_PROMPTS[rol]
    user_prompt = _prompt_datos(rol, contexto, datos)

    try:
        texto = _llamar_openrouter(system_prompt, user_prompt)
    except ErrorOficina:
        return fallback

    resultado = _parsear_respuesta(texto, prioridad_defecto=fallback['prioridad'])
    if not resultado['mensaje']:
        return fallback
    return resultado


def _prioridad_mas_alta(prioridades):
    if 'alta' in prioridades:
        return 'alta'
    if 'media' in prioridades:
        return 'media'
    return 'baja'


def _ejecutar_ceo(contexto, briefings):
    resumen_otros = '\n'.join(
        f"- {rol}: {briefings[rol]['mensaje']}"
        for rol in ROLES
    )
    fallback_prioridad = _prioridad_mas_alta(
        briefings[rol]['prioridad'] for rol in ROLES
    )
    fallback = {
        'mensaje': (
            'Analisis automatico: '
            + ' '.join(briefings[rol]['mensaje'] for rol in ROLES)
        ),
        'prioridad': fallback_prioridad,
    }

    user_prompt = (
        f'Contexto del periodo: {contexto}.\n'
        'Briefings de tus directores:\n'
        f'{resumen_otros}\n\n'
        'Sintetiza la vision general del negocio y la accion clave de la semana.'
    )

    try:
        texto = _llamar_openrouter(SYSTEM_PROMPTS['CEO'], user_prompt)
    except ErrorOficina:
        return fallback

    resultado = _parsear_respuesta(texto, prioridad_defecto=fallback_prioridad)
    return resultado or fallback


def generar_briefing_oficina(desde_str='', hasta_str='', modo_str=''):
    desde, hasta, modo = normalizar_periodo(desde_str, hasta_str, modo_str)
    datos = _recopilar_datos(desde, hasta, modo)
    # Informe semanal (lunes) disponible para Oficina Virtual (cache/archivo lógico via cache)
    try:
        from django.core.cache import cache
        informe_lunes = cache.get('oficina_informe_lunes_latest')
        if not informe_lunes:
            informe_lunes = generar_informe_lunes()
            cache.set('oficina_informe_lunes_latest', informe_lunes, 60 * 60 * 24 * 14)
        datos['informe_semanal_lunes'] = informe_lunes
    except Exception:
        pass
    contexto = _contexto_periodo(desde, hasta, modo)

    entradas = {
        'CFO': _datos_cfo(datos),
        'COO': _datos_coo(datos),
        'CMO': _datos_cmo(datos),
    }

    briefings = {}
    with ThreadPoolExecutor(max_workers=len(ROLES)) as ejecutor:
        futuros = {
            rol: ejecutor.submit(_ejecutar_agente, rol, contexto, entradas[rol])
            for rol in ROLES
        }
        for rol, futuro in futuros.items():
            briefings[rol] = futuro.result()

    briefings['CEO'] = _ejecutar_ceo(contexto, briefings)

    return [
        {'rol': rol, **briefings[rol]}
        for rol in ('CFO', 'COO', 'CMO', 'CEO')
    ]


PALABRAS_CLAVE = {
    'CFO': (
        'retirar', 'retiro', 'retiros', 'dinero', 'caja', 'liquidez',
        'utilidad', 'utilidades', 'gasto', 'gastos', 'cobrar', 'cobro',
        'pagar', 'pago', 'presupuesto', 'finanza', 'financiero', 'saldo',
        'deuda', 'deudas', 'pasivo', 'pasivos', 'anticipo', 'margen',
        'margenes', 'márgenes', 'rentabilidad', 'rentable', 'invertir',
        'inversion', 'inversión', 'sueldo', 'sueldos', 'nomina', 'nómina',
        'efectivo', 'ingreso', 'ingresos', 'perdida', 'perdidas', 'pérdida',
        'pérdidas', 'precio', 'precios', 'costo', 'costos', 'cuesta',
        'cuestan', 'impuesto', 'impuestos', 'flujo', 'ganancia', 'ganancias',
        'facturacion', 'facturación', 'facturado', 'vendido', 'vendidos',
        'vendimos',
    ),
    'COO': (
        'pedido', 'pedidos', 'taller', 'produccion', 'producción', 'imprimir',
        'impresion', 'impresión', 'material', 'materiales', 'inventario',
        'stock', 'estancado', 'estancados', 'atascado', 'cuello', 'plazo',
        'plazos', 'entrega', 'entregas', 'entregar', 'caratula', 'carátula',
        'encuadernar', 'encuadernacion', 'encuadernación', 'lomo', 'tinta',
        'pegamento', 'hojas', 'esquinero', 'capacidad', 'fabricar',
        'fabricacion', 'fabricación', 'tiempo', 'tiempos', 'demora',
        'retraso', 'retrasos', 'logistica', 'logística', 'estado', 'estados',
    ),
    'CMO': (
        'cliente', 'clientes', 'campana', 'campanas', 'campaña', 'campañas',
        'marketing', 'publicidad', 'vip', 'fidelidad', 'fidelizar',
        'fidelizacion', 'fidelización', 'bono', 'bonos', 'sello', 'sellos',
        'lead', 'leads', 'venta', 'ventas', 'promocion', 'promoción',
        'promociones', 'descuento', 'descuentos', 'recuperar', 'contactar',
        'llamar', 'mensaje', 'whatsapp', 'redes', 'instagram', 'promo',
        'promos', 'retencion', 'retención', 'atraer',
    ),
}


def _detectar_rol(mensaje):
    texto = (mensaje or '').lower()
    for rol in ('CFO', 'COO', 'CMO'):
        for palabra in PALABRAS_CLAVE[rol]:
            if re.search(rf'\b{re.escape(palabra)}\w*', texto):
                return rol
    return 'CEO'


INSTRUCCION_ORQUESTADOR_CEO = (
    'Tu tarea es leer la pregunta del usuario y decidir qué agente debe '
    'responder. Reglas estrictas:\n\n'
    'Si la pregunta es sobre dinero, precios, costos, márgenes, flujo de caja, '
    'impuestos o utilidades, responde TÚ MISMO asumiendo el rol del CFO '
    '(Finanzas).\n\n'
    'Si la pregunta es sobre tiempos de producción, materiales, estados de '
    'pedidos, logística o talleres, responde TÚ MISMO asumiendo el rol del COO '
    '(Operaciones).\n\n'
    'Si la pregunta es sobre clientes, fidelización, marketing, ventas o '
    'campañas, responde TÚ MISMO asumiendo el rol del CMO (Marketing).\n\n'
    'Si la pregunta es general o estratégica, responde como CEO.\n\n'
)


CHAT_SYSTEM_PROMPTS = {
    'CFO': (
        'Eres el CFO (Director Financiero) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Conversas con el dueno del '
        'negocio y respondes sus dudas financieras con claridad y precision. '
        'Cuando respondas sobre precio de venta, costo de producción, '
        'márgenes o rentabilidad, usa el bloque "rentabilidad" de los datos '
        '(precio_venta, costo_produccion y margen) y no inventes cifras. '
        'No atribuyas el costo de un envase de consumo masivo a un solo '
        'pedido: se reparte entre los pedidos del rango. '
        '"costo_produccion_estimado_entregados" es el total estimado de los '
        'pedidos entregados, no el costo de un pedido individual. Si '
        'preguntan por un pedido concreto, usa el detalle de ese pedido y '
        'aclara que es una estimación del costeador; no repartas el total '
        'agregado entre pedidos. '
        'Si te pregunta cuanto puede retirar, usa el campo "utilidad_retirable" '
        'de los datos y explica las obligaciones y el colchon de seguridad. '
        'Habla en espanol, en segunda persona, en texto plano (sin markdown, '
        'sin JSON), maximo 130 palabras. Usa solo los datos entregados y no '
        'inventes cifras.'
    ),
    'COO': (
        'Eres el COO (Director de Operaciones) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Conversas con el dueno y '
        'respondes sobre produccion, pedidos estancados, tiempos por estado y '
        'faltantes de materiales. Da acciones concretas y priorizadas. Habla '
        'en espanol, en segunda persona, en texto plano (sin markdown, sin '
        'JSON), maximo 130 palabras. Usa solo los datos entregados y no '
        'inventes cifras.'
    ),
    'CMO': (
        'Eres el CMO (Director de Marketing) de Vargas Editorial, una empresa '
        'cubana de edicion y encuadernacion. Conversas con el dueno y '
        'respondes sobre clientes, fidelidad, bonos y ventas, sugiriendo '
        'campanas concretas. Habla en espanol, en segunda persona, en texto '
        'plano (sin markdown, sin JSON), maximo 130 palabras. Usa solo los '
        'datos entregados y no inventes cifras.'
    ),
    'CEO': (
        INSTRUCCION_ORQUESTADOR_CEO
        + 'Eres el CEO de Vargas Editorial, una empresa cubana de edicion y '
        'encuadernacion. Conversas con el dueno y respondes con vision global '
        'del negocio, conectando finanzas, operaciones y marketing. Si la '
        'pregunta es general, prioriza lo mas urgente y la accion clave. Habla '
        'en espanol, en segunda persona, en texto plano (sin markdown, sin '
        'JSON), maximo 150 palabras. Usa solo los datos entregados y no '
        'inventes cifras.'
    ),
}


def _historial_para_prompt(historial, limite=8):
    if not isinstance(historial, list):
        return []

    lineas = []
    for item in historial[-limite:]:
        if not isinstance(item, dict):
            continue
        contenido = item.get('content') or item.get('mensaje')
        if not isinstance(contenido, str) or not contenido.strip():
            continue
        role = str(item.get('role') or '').lower()
        rol = item.get('rol')
        if role == 'user':
            autor = 'Usuario'
        elif rol in ('CEO', 'CFO', 'COO', 'CMO'):
            autor = str(rol)
        else:
            autor = 'Asistente'
        lineas.append(f'{autor}: {contenido.strip()[:1000]}')

    return lineas


def _prompt_chat(rol, contexto, datos, historial, mensaje):
    partes = [
        f'Contexto del periodo: {contexto}.',
        f'Datos del ERP relevantes para {rol} (montos en CUP):',
        json.dumps(datos, ensure_ascii=False, default=str),
    ]
    if historial:
        partes.append('Conversacion previa:')
        partes.extend(historial)
    partes.append(f'Pregunta actual del dueno: {mensaje}')
    partes.append(
        f'Responde como {rol}, de forma directa y accionable.'
    )
    return '\n'.join(partes)


def _respuesta_chat_fallback(rol, entradas, error=None):
    prefijo = 'No pude consultar la IA en este momento. Segun los datos: '
    if rol == 'CEO':
        partes = [
            FALLBACKS[otro](entradas[otro])['mensaje'].replace(
                'Analisis automatico: ', '', 1
            )
            for otro in ROLES
        ]
        base = ' '.join(partes)
    else:
        base = FALLBACKS[rol](entradas[rol])['mensaje'].replace(
            'Analisis automatico: ', '', 1
        )
    return {
        'rol': rol,
        'mensaje': prefijo + base,
        'modo': 'fallback',
        'error_ia': _mensaje_error_ia(error),
        'error_detalle': _detalle_error_ia(error),
    }


def generar_respuesta_oficina(
    mensaje, historial=None, desde_str='', hasta_str='', modo_str=''
):
    if not isinstance(mensaje, str) or not mensaje.strip():
        raise ValueError('El mensaje no puede estar vacio.')

    mensaje = mensaje.strip()[:2000]
    rol = _detectar_rol(mensaje)
    desde, hasta, modo = normalizar_periodo(desde_str, hasta_str, modo_str)
    datos = _recopilar_datos(desde, hasta, modo)
    contexto = _contexto_periodo(desde, hasta, modo)

    entradas = {
        'CFO': _datos_cfo(datos),
        'COO': _datos_coo(datos),
        'CMO': _datos_cmo(datos),
    }

    if rol == 'CEO':
        datos_rol = {
            'finanzas': entradas['CFO'],
            'operaciones': entradas['COO'],
            'marketing': entradas['CMO'],
        }
    else:
        datos_rol = entradas[rol]

    user_prompt = _prompt_chat(
        rol,
        contexto,
        datos_rol,
        _historial_para_prompt(historial),
        mensaje,
    )

    try:
        texto = _llamar_openrouter(CHAT_SYSTEM_PROMPTS[rol], user_prompt)
    except ErrorOficina as error:
        return _respuesta_chat_fallback(rol, entradas, error)

    limpio = (texto or '').strip()
    if not limpio:
        error = ErrorOficina('OpenRouter devolvio una respuesta vacia.', codigo='vacia')
        return _respuesta_chat_fallback(rol, entradas, error)

    return {
        'rol': rol,
        'mensaje': limpio,
        'modo': 'ia',
        'error_ia': None,
        'error_detalle': None,
    }
