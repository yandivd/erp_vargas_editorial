export type OficinaRol = "CEO" | "CFO" | "COO" | "CMO";

export type OficinaPrioridad = "alta" | "media" | "baja";

export type OficinaAgente = {
  rol: OficinaRol;
  mensaje: string;
  prioridad: OficinaPrioridad;
};

export type OficinaModo = "ia" | "fallback";

export type OficinaRespuestaChat = {
  rol: OficinaRol;
  mensaje: string;
  modo?: OficinaModo;
  error_ia?: string | null;
  error_detalle?: string | null;
};

export type OficinaHistorialItem = {
  role: "user" | "assistant";
  content: string;
  rol?: OficinaRol;
};

export type InformeLunes = {
  meta?: {
    generado_en?: string;
    semana_desde?: string;
    semana_hasta?: string;
    lunes_referencia?: string;
    zona?: string;
  };
  ceo?: {
    ingresos_registrados?: number;
    gastos_reales?: number;
    margen_pct?: number | null;
    desglose?: Record<string, unknown>;
  };
  coo?: {
    pedidos_atascados?: { cantidad?: number; pedidos?: unknown[] };
    entregas_retrasadas?: { cantidad?: number; entregas?: unknown[] };
  };
  cfo?: {
    flujo_caja_semanal?: { ingresos_reales?: number; egresos_reales?: number; flujo_neto?: number };
    deuda_proveedores?: number;
    caja_disponible?: number;
  };
  cmo?: {
    clientes_nuevos?: { cantidad?: number; clientes?: unknown[] };
    clientes_recurrentes?: { cantidad?: number; clientes?: unknown[] };
  };
  html?: string;
  asunto?: string;
  error_envio?: string | null;
};
