import { ApiError } from "@/lib/api";

export type EstadoPedido = {
  id: number;
  nombre: string;
  color: string;
  orden: number;
  es_final: boolean;
  activo: boolean;
  es_taller: boolean;
  permite_paralelo: boolean;
};

export type EstadoParaleloPedido = {
  id: number;
  estado_id: number;
  nombre: string;
  color: string;
  activo: boolean;
  fecha_inicio: string;
  fecha_fin: string | null;
  usuario_inicio: string;
  usuario_fin: string;
  notas: string;
};

export const ESTADOS_PARALELOS_PRODUCCION = [
  "Pendiente a Portada",
  "Pendiente a Carátula",
  "Pendiente a Cantos Pintados",
  "Pendiente a Encuadernado",
] as const;

export type PedidoListItem = {
  id: number;
  referencia_externa: number | null;
  cliente_id: number | null;
  cliente_nombre: string;
  cliente_direccion: string;
  cliente_provincia: string;
  cliente_municipio: string;
  cliente_costo_mensajeria: number;
  cliente_bono_saldo?: number | string;
  libro_id: number;
  libro_titulo: string;
  libro_autor: string;
  libro_edicion_especial?: boolean;
  cantidad: number;
  lleva_cantos_tintados: boolean;
  lleva_esquineros: boolean;
  estado_id: number;
  estado_nombre: string;
  estado_color: string;
  estado_es_final: boolean;
  estados_paralelos: EstadoParaleloPedido[];
  precio_usd?: string | number;
  tasa_cambio_pedido?: string | number | null;
  precio_venta: string;
  anticipo_requerido: string;
  anticipo_recibido: string;
  saldo_pendiente: string;
  fecha_pedido: string;
  fecha_entrega_prometida: string | null;
  fecha_entrega_real: string | null;
  es_historico: boolean;
};

export type AnticipoPedido = {
  id: number;
  tipo: string;
  monto: string;
  moneda: string;
  metodo: string;
  metodo_display: string;
  categoria: string;
  categoria_display: string;
  concepto: string;
  fecha: string;
};

export type ServicioExternoPedido = {
  id: number;
  proveedor_id: number;
  proveedor_nombre: string;
  tipo: string;
  tipo_display: string;
  monto: string;
  estado: string;
  estado_display: string;
  fecha_solicitud: string;
  fecha_recepcion: string | null;
  fecha_pago: string | null;
  notas: string;
  lote_id: number | null;
  lote_numero: string | null;
};

export type PedidoDetail = PedidoListItem & {
  lleva_cantos_tintados: boolean;
  lleva_esquineros: boolean;
  direccion_entrega: string;
  telefono_entrega: string;
  notas: string;
  descuento_aplicado: string;
  horas_invertidas: string | null;
  cliente_telefono: string;
  libro_paginas?: number;
  dias_para_entrega: number | null;
  esta_atrasado: boolean;
  costo_produccion?: string | null;
  ganancia_bruta: string;
  anticipos: AnticipoPedido[];
  servicios_externos: ServicioExternoPedido[];
};

export type ProveedorOpcion = {
  id: number;
  nombre: string;
  tipo: string;
  tipo_label: string;
};

export type ProveedoresRequeridos = {
  tipo_servicio: string;
  proveedores: ProveedorOpcion[];
};

export function extraerProveedoresRequeridos(
  error: unknown,
): ProveedoresRequeridos | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const detalles = error.details as { data?: ProveedoresRequeridos } | undefined;
  const datos = detalles?.data;
  if (!datos || !Array.isArray(datos.proveedores)) {
    return null;
  }
  return datos;
}

export type LotePendienteAsignacion = {
  lote_id: number;
  numero: string;
  tipo: string;
  tipo_label: string;
  proveedores: ProveedorOpcion[];
};

export type CambioEstadoMasivoResultado = {
  actualizados: number;
  estado: {
    id: number;
    nombre: string;
  };
  errores: string[];
  lotes_pendientes?: LotePendienteAsignacion[];
};

export type PedidoConfirmadoMensaje = {
  pedido_id: number;
  referencia_externa: number | null;
  cliente_id: number | null;
  cliente_nombre: string;
  cliente_telefono: string;
  tipo_entrega: string;
  direccion_entrega: string;
  nombre_receptor: string;
  telefono_receptor: string;
  libro_titulo: string;
  cantidad: number;
};

type GrupoConfirmacion = {
  nombre: string;
  telefono: string;
  tipoEntrega: string;
  direccion: string;
  receptorNombre: string;
  receptorTelefono: string;
  libros: Map<string, number>;
};

export function construirMensajeConfirmacion(
  pedidos: PedidoConfirmadoMensaje[],
): string {
  if (pedidos.length === 0) return "";

  const grupos = new Map<string, GrupoConfirmacion>();
  const orden: string[] = [];

  for (const pedido of pedidos) {
    const clave =
      pedido.cliente_id != null
        ? `id:${pedido.cliente_id}`
        : `nombre:${pedido.cliente_nombre}|${pedido.cliente_telefono}`;

    let grupo = grupos.get(clave);
    if (!grupo) {
      grupo = {
        nombre: pedido.cliente_nombre || "Cliente",
        telefono: pedido.cliente_telefono || "",
        tipoEntrega: pedido.tipo_entrega,
        direccion: pedido.direccion_entrega || "",
        receptorNombre: pedido.nombre_receptor || "",
        receptorTelefono: pedido.telefono_receptor || "",
        libros: new Map<string, number>(),
      };
      grupos.set(clave, grupo);
      orden.push(clave);
    }

    if (!grupo.telefono && pedido.cliente_telefono) {
      grupo.telefono = pedido.cliente_telefono;
    }
    if (!grupo.direccion && pedido.direccion_entrega) {
      grupo.direccion = pedido.direccion_entrega;
    }
    if (!grupo.receptorNombre && pedido.nombre_receptor) {
      grupo.receptorNombre = pedido.nombre_receptor;
    }
    if (!grupo.receptorTelefono && pedido.telefono_receptor) {
      grupo.receptorTelefono = pedido.telefono_receptor;
    }
    if (pedido.tipo_entrega === "DOMICILIO_OTRO") {
      grupo.tipoEntrega = "DOMICILIO_OTRO";
    }

    const titulo = pedido.libro_titulo || "Libro";
    grupo.libros.set(
      titulo,
      (grupo.libros.get(titulo) || 0) + (pedido.cantidad || 0),
    );
  }

  const bloques = orden.map((clave) => {
    const grupo = grupos.get(clave)!;
    const lineas: string[] = [];

    const contacto = grupo.telefono
      ? `${grupo.nombre} - Tel: ${grupo.telefono}`
      : grupo.nombre;
    lineas.push(`👤 Cliente: ${contacto}`);
    lineas.push("");

    const direccion =
      grupo.tipoEntrega === "LOCAL"
        ? "Recoger en el local"
        : grupo.direccion || "—";
    lineas.push(`📍 Entrega: ${direccion}`);
    lineas.push("");

    if (
      grupo.tipoEntrega === "DOMICILIO_OTRO" ||
      grupo.receptorNombre ||
      grupo.receptorTelefono
    ) {
      const receptor = [
        grupo.receptorNombre,
        grupo.receptorTelefono && `Tel: ${grupo.receptorTelefono}`,
      ]
        .filter(Boolean)
        .join(" - ");
      lineas.push(`📦 Receptor: ${receptor || "—"}`);
      lineas.push("");
    }

    lineas.push("📚 Libros:");
    for (const [titulo, cantidad] of grupo.libros) {
      lineas.push(`- ${titulo} (${cantidad})`);
    }

    return lineas.join("\n");
  });

  return [
    "✅ Pedidos confirmados exitosamente:",
    "",
    bloques.join("\n\n"),
  ].join("\n");
}

export type MetodoPago = {
  value: string;
  label: string;
};

export const METODOS_PAGO: MetodoPago[] = [
  { value: "EFECTIVO", label: "Efectivo" },
  { value: "TRANSFERENCIA", label: "Transferencia" },
  { value: "TARJETA", label: "Tarjeta" },
  { value: "OTRO", label: "Otro" },
];

export function estadoStyle(color: string): {
  backgroundColor: string;
  color: string;
  borderColor: string;
} {
  return {
    backgroundColor: `${color}18`,
    color,
    borderColor: `${color}45`,
  };
}
