export type DashboardTab =
  | "resumen"
  | "finanzas"
  | "flujo_caja_proyectado"
  | "produccion"
  | "clientes"
  | "fidelidad"
  | "leads";

export type DashboardPeriodMode =
  | "anual"
  | "mensual"
  | "semanal"
  | "personalizado"
  | "global";

export type DashboardMeta = {
  desde: string;
  hasta: string;
  modo?: DashboardPeriodMode;
  corte_financiero?: string;
  referencia_corte?: number;
  tasa_cambio?: number;
  advertencia_tasa?: boolean;
  formula_ganancia?: string;
  formula_punto_equilibrio?: string;
  fecha_inicio?: string;
  fecha_fin?: string;
  origen_saldo_inicial?: string;
  fecha_ultimo_arqueo?: string | null;
  origen_gastos_fijos?: string;
  gasto_fijo_mensual_cup?: number;
  gasto_fijo_semanal_cup?: number;
  origen_nomina?: string;
  nomina_mensual_cup?: number;
  nomina_semanal_cup?: number;
  bonos_adicionales_mensuales_cup?: number;
  metodo_anticipos?: string;
  metodo_liquidaciones?: string;
  metodo_materiales?: string;
  metodo_electricidad?: string;
  metodo_proveedores?: string;
};

export type ResumenKpis = {
  ingresos_brutos_cup: number;
  vuelto_clientes_cup: number;
  ingresos_cup: number;
  gastos_cup: number;
  gastos_totales_cup: number;
  saldo_neto_cup: number;
  flujo_neto_cup: number;
  ingresos_brutos_usd: number;
  vuelto_clientes_usd: number;
  ingresos_usd: number;
  gastos_usd: number;
  saldo_neto_usd: number;
  flujo_neto_usd: number;
  ingresos_brutos_equiv_cup: number;
  vuelto_clientes_equiv_cup: number;
  ingresos_equiv_cup: number;
  gastos_equiv_cup: number;
  gastos_totales_equiv_cup: number;
  depreciacion_activos_cup: number;
  saldo_neto_equiv_cup: number;
  saldo_neto_contable_cup: number;
  saldo_neto_equiv_usd: number;
  saldo_caja_cup: number;
  saldo_caja_usd: number;
  saldo_caja_usd_equiv_cup: number;
  total_disponible_cup: number;
  reserva_divisa_porcentaje: number;
  efectivo_ultimo_arqueo_cup: number;
  tarjeta_ultimo_arqueo_cup: number;
  total_ultimo_arqueo_cup: number;
  fecha_ultimo_arqueo: string | null;
  saldo_caja_equiv_cup: number;
  saldo_caja_equiv_usd: number;
  margen: number;
  margen_por_pedido_entregado: number;
  total_ingresos: number;
  total_gastos_operativos: number;
  utilidades: number;
  ingresos_operativos: number;
  ventas_operativas: number;
  gastos_operativos: number;
  utilidades_operativas: number;
  costo_produccion_operativo: number;
  gastos_operativos_generales: number;
  pagos_proveedores_operativo: number;
  depreciacion_operativa: number;
  propinas_operativas: number;
  gasto_fijo_operativo: number;
  mensajeria_operativa: number;
  total_recaudado_ventas: number;
  ganancia_promedio_pedido: number;
  total_pedidos: number;
  clientes_unicos: number;
  ventas: number;
  ganancia_promedio_cup: number;
  ganancia_promedio_usd: number;
  pasivos_cup: number;
  pasivos_activos: number;
  anticipos_cup: number;
  servicios_impagos_cup: number;
  pedidos_activos: number;
  deuda_clientes: number;
  dinero_proyectado: number;
  punto_equilibrio: number;
  margen_contribucion: number;
  sueldo_dueno: number;
  flujo_caja_neto_mes: number;
  ingresos_caja_mes: number;
  egresos_caja_mes: number;
  flujo_caja_neto: number;
  ingresos_caja: number;
  egresos_caja: number;
};

export type DesgloseIngreso = {
  categoria: string;
  total: number;
};

export type CostoUnitario = {
  material: string;
  unidad: string;
  cantidad: number;
  costo_total: number;
  costo_unitario: number;
};

export type TendenciaMes = {
  mes: string;
  ingresos_brutos: number;
  vuelto_clientes: number;
  ingresos: number;
  gastos: number;
};

export type VentaMensual = {
  mes: string;
  pedidos: number;
  dinero: number;
};

export type PuntoIngresoReconocido = {
  label: string;
  ingresos: number;
};

export type IngresosReconocidos = {
  anual: PuntoIngresoReconocido[];
  mensual: PuntoIngresoReconocido[];
  semanal: PuntoIngresoReconocido[];
};

export type DetalleIngresoOperativo = {
  tipo: "pedido" | "mensajeria" | "propina";
  fecha: string;
  referencia: string | number;
  cliente: string;
  libro: string;
  precio_venta: number;
  costo_mensajeria: number;
  propina: number;
  total: number;
};

export type DetalleGastoOperativo = {
  tipo: "produccion" | "gasto_operativo" | "proveedor" | "depreciacion";
  fecha: string;
  referencia: string | number;
  cliente: string;
  concepto: string;
  total: number;
};

export type PedidosCreadosMes = {
  mes: string;
  pedidos: number;
  [anio: string]: string | number;
};

export type PedidosCreadosPeriodoPunto = {
  etiqueta: string;
  desde: string;
  hasta: string;
  actual: number;
  anterior: number;
};

export type PedidosCreadosPeriodo = {
  modo: DashboardPeriodMode;
  granularidad: "dia" | "semana" | "mes";
  etiqueta_actual: string;
  etiqueta_anterior: string;
  permite_comparar: boolean;
  puntos: PedidosCreadosPeriodoPunto[];
};

export type ProyeccionMes = {
  mes: string;
  ingresos: number;
  gastos: number;
};

export type IngresoGastoMes = {
  mes: string;
  ingresos: number;
  gastos: number;
};

export type FlujoDineroMes = {
  mes: string;
  entradas: number;
  salidas: number;
};

export type GastoCajaLibroMes = {
  mes: string;
  gasto_caja: number;
  gasto_libros: number;
  pendiente: number;
};

export type GastoCajaLibroMaterial = {
  material_id: number | null;
  material: string;
  unidad: string;
  serie: GastoCajaLibroMes[];
  totales: {
    gasto_caja: number;
    gasto_libros: number;
    pendiente: number;
  };
};

export type GastoCajaVsGastoLibros = {
  resumen: GastoCajaLibroMes[];
  materiales: GastoCajaLibroMaterial[];
};

export type TendenciaMensual = IngresoGastoMes & {
  tipo: "real" | "proyeccion" | "sin_datos";
};

export type MapaCalorDia = {
  dia: string;
  total: number;
};

export type SemanaMovimiento = {
  semana: string;
  ingresos_brutos: number;
  vuelto_clientes: number;
  ingresos: number;
  gastos: number;
};

export type CalorDia = {
  dia: string;
  valores: number[];
};

export type Calor = {
  horas: string[];
  filas: CalorDia[];
  max: number;
};

export type Transaccion = {
  fecha: string;
  tipo: string;
  concepto: string;
  categoria: string;
  monto: number;
  moneda: string;
};

export type AnalisisCategoria = {
  categoria: string;
  tipo: string;
  moneda: string;
  total: number;
  cantidad: number;
};

export type TicketCategoria = {
  categoria: string;
  pedidos: number;
  ticket_promedio: number;
  precio_libro_promedio: number;
};

export type Consejo = {
  tipo: string;
  titulo: string;
  texto: string;
};

export type NivelConfianza = "alta" | "media" | "baja";

export type RecomendacionFinanciera = {
  recomendacion: string;
  monto_sugerido: number;
  justificacion: string;
  nivel_confianza: NivelConfianza;
};

export type RecomendacionesFinancieras = {
  sueldos: RecomendacionFinanciera;
  marketing: RecomendacionFinanciera;
  utilidades: RecomendacionFinanciera;
};

export type DashboardResumen = {
  meta: DashboardMeta;
  kpis: ResumenKpis;
  desglose_ingresos: DesgloseIngreso[];
  categorias_ingreso: DesgloseIngreso[];
  categorias_ingresos: DesgloseIngreso[];
  categorias_gastos: DesgloseIngreso[];
  costo_unitario: CostoUnitario[];
  tendencia: TendenciaMes[];
  ventas_mensuales: VentaMensual[];
  ingresos_reconocidos: IngresosReconocidos;
  detalle_ingresos_operativos: DetalleIngresoOperativo[];
  detalle_gastos_operativos: DetalleGastoOperativo[];
  pedidos_creados_por_mes: PedidosCreadosMes[];
  pedidos_creados_anios: number[];
  pedidos_creados_periodo: PedidosCreadosPeriodo;
  gasto_caja_vs_gasto_libros: GastoCajaVsGastoLibros;
  ingresos_vs_gastos: IngresoGastoMes[];
  flujo_dinero_real: FlujoDineroMes[];
  tendencia_mensual: TendenciaMensual[];
  proyeccion: ProyeccionMes[];
  semanal: SemanaMovimiento[];
  mapa_calor_dias: MapaCalorDia[];
  calor: Calor;
  transacciones: Transaccion[];
  analisis_categorias: AnalisisCategoria[];
  ticket_por_categoria: TicketCategoria[];
  consejos: Consejo[];
  recomendaciones?: RecomendacionesFinancieras;
};

export type ProduccionKpis = {
  pedidos_totales: number;
  libros_unicos: number;
  libros_con_un_pedido: number;
  libros_repetidos: number;
  lead_time_dias: number;
  pedidos_estancados: number;
  capacidad_semanal: number;
  libros_producidos_30d: number;
  ejemplares_impresos: number;
  ejemplares_impresos_hoy: number;
};

export type TopLibro = {
  titulo: string;
  autor: string;
  total: number;
};

export type RankingLibro = {
  titulo: string;
  autor: string;
  paginas: number;
  pedidos: number;
  clientes: number;
  ventas: number;
};

export type PedidosMesSerie = {
  label: string;
  data: number[];
};

export type ComportamientoPedidoMes = {
  mes: string;
  pedidos: number;
  entregados: number;
  ventas: number;
  ingreso_total: number;
  ingreso_entregados: number;
};

export type TiempoEstado = {
  estado: string;
  color: string;
  promedio_horas: number;
  pedidos: number;
};

export type PedidoEstancado = {
  id: number;
  referencia: string;
  cliente: string;
  libro: string;
  estado: string;
  dias: number;
  fecha_estado: string;
};

export type MaterialCritico = {
  material: string;
  material_id: number | null;
  disponible: number;
  necesario: number;
  faltante: number;
  unidad: string;
  consumo_pct: number;
  estado: "OK" | "ALERTA" | "CRITICO";
};

export type CatalogoAnalyticsTopItem = {
  libro_id: number;
  titulo: string;
  autor: string;
  total: number;
  sesiones?: number;
};

export type DashboardCatalogoAnalytics = {
  resumen?: {
    vistas?: number;
    agregados_cesta?: number;
    favoritos?: number;
    checkouts?: number;
    conversion_vista_a_cesta_pct?: number;
    conversion_cesta_a_checkout_pct?: number;
  };
  mas_visitados?: CatalogoAnalyticsTopItem[];
  mas_agregados_cesta?: CatalogoAnalyticsTopItem[];
  mas_favoritos?: CatalogoAnalyticsTopItem[];
  vistas_por_dia?: { dia: string; total: number; sesiones: number }[];
};

export type DashboardProduccion = {
  kpis: ProduccionKpis;
  top10_data: TopLibro[];
  ranking_data: RankingLibro[];
  comportamiento_pedidos_mes: ComportamientoPedidoMes[];
  tiempos_por_estado: TiempoEstado[];
  pedidos_estancados_data: PedidoEstancado[];
  materiales_criticos: MaterialCritico[];
  pedidos_mes_data: {
    labels: string[];
    series: PedidosMesSerie[];
  };
  catalogo?: DashboardCatalogoAnalytics;
};

export type ClientesKpis = {
  clientes_unicos_total: number;
  clientes_nuevos: number;
  clientes_recurrentes: number;
  clientes_vip: number;
  clientes_en_riesgo: number;
  promedio_pedidos: number;
};

export type TipoCliente = {
  tipo: string;
  total: number;
};

export type FrecuenciaData = {
  labels: string[];
  data: number[];
};

export type ClienteResumen = {
  id: number;
  nombre: string;
  telefono: string;
  pedidos: number;
  total_gastado: number;
  ultimo_pedido: string;
  dias_sin_comprar: number | null;
  tipo: string;
};

export type DashboardClientes = {
  kpis: ClientesKpis;
  tipo_cliente_data: TipoCliente[];
  frecuencia_data: FrecuenciaData;
  clientes_vip_lista: ClienteResumen[];
  clientes_riesgo_lista: ClienteResumen[];
};

export type LiquidezReal = {
  origen: "arqueo" | "sistema";
  saldo_cup: number;
  efectivo_cup: number;
  transferencia_cup: number;
  saldo_usd: number;
  usd_equiv_cup: number;
  total_cup: number;
  saldo_sistema_cup: number;
  saldo_sistema_usd: number;
  diferencia_cup: number;
  fecha_ultimo_arqueo: string | null;
};

export type FinanzasKpis = {
  total_ingresos: number;
  total_gastos: number;
  utilidades: number;
  margen_ganancia: number;
  total_recaudado_ventas: number;
  ganancia_promedio_pedido: number;
  pendientes_por_cobrar: number;
  pasivos: number;
  dinero_proyectado: number;
  gastos_caja: number;
  efectivo_arqueo: number;
  liquidez_estado: "perfecta" | "comprometida" | "riesgo";
  liquidez_mensaje: string;
  proyeccion_riesgo: boolean;
};

export type GastoCajaCategoria = {
  categoria: string;
  total: number;
};

export type MovimientoCajaDetalle = {
  id: number;
  fecha: string;
  categoria: string;
  categoria_clave: string;
  concepto: string;
  metodo: string;
  moneda: string;
  monto: number;
  monto_cup: number;
  cliente: string;
  proveedor: string;
  pedido: string;
};

export type PedidoRecaudadoDetalle = {
  pedido_id: number;
  referencia: string;
  cliente: string;
  fecha_entrega: string | null;
  precio_venta: number;
};

export type GananciaPedidoDetalle = {
  pedido_id: number;
  referencia: string;
  cliente: string;
  fecha_entrega: string | null;
  ingreso_neto: number;
  costo_estimado: number;
  ganancia: number;
};

export type PendienteCobrarDetalle = {
  pedido_id: number;
  referencia: string;
  cliente: string;
  estado: string;
  fecha_pedido: string | null;
  fecha_entrega_prometida: string | null;
  saldo_pendiente: number;
};

export type PasivoDetalle = {
  categoria: string;
  concepto: string;
  total: number;
};

export type PuntoProyeccionCaja = {
  semana: string;
  saldo_real: number | null;
  saldo_proyectado: number | null;
};

export type ProyeccionCaja = {
  puntos: PuntoProyeccionCaja[];
  riesgo: boolean;
  semana_riesgo: string | null;
  saldo_minimo: number;
};

export type DashboardFinanzas = {
  meta?: DashboardMeta;
  kpis: FinanzasKpis;
  tendencia_mensual: TendenciaMensual[];
  liquidez_real: LiquidezReal;
  gastos_caja_por_categoria: GastoCajaCategoria[];
  ingresos_caja_por_categoria: GastoCajaCategoria[];
  detalle_ingresos_caja: MovimientoCajaDetalle[];
  detalle_gastos_caja: MovimientoCajaDetalle[];
  detalle_recaudado_ventas: PedidoRecaudadoDetalle[];
  detalle_ganancia_pedidos: GananciaPedidoDetalle[];
  detalle_pendientes_cobrar: PendienteCobrarDetalle[];
  detalle_pasivos: PasivoDetalle[];
  proyeccion_caja: ProyeccionCaja;
};

export type MaterialFaltanteDetalle = {
  clave: string;
  material_id: number | null;
  material: string;
  unidad: string;
  requerido: number;
  ya_consumido: number;
  stock_aplicado: number;
  falta: number;
  costo_unitario: number;
  costo_estimado_cup: number;
  costo_cubierto_cup: number;
  costo_falta_cup: number;
};

export type MaterialFaltanteResumen = {
  clave: string;
  material: string;
  unidad: string;
  cantidad: number;
  costo_unitario: number;
  costo_falta_cup: number;
};

export type PedidoMaterialesDetalle = {
  pedido_id: number;
  pedido: string;
  cliente: string | null;
  libro: string | null;
  estado: string | null;
  fecha_entrega: string | null;
  paginas: number;
  cantidad: number;
  costo_estimado_cup: number;
  costo_cubierto_cup: number;
  material_faltante_cup: number;
  suma_a_proyeccion: boolean;
  materiales: MaterialFaltanteDetalle[];
};

export type MaterialesDetalle = {
  criterio: string;
  stock_inicial: {
    material_id: number;
    nombre: string;
    unidad: string;
    stock_actual: number;
    costo_promedio: number;
  }[];
  pedidos: PedidoMaterialesDetalle[];
  total_estimado_cup: number;
  total_cubierto_cup: number;
  total_faltante_cup: number;
};

export type InventarioAlerta = {
  necesita_comprar: boolean;
  criterio: string;
  pedidos_en_taller: number;
  pedidos_con_falta: number;
  total_a_comprar_cup: number;
  materiales_faltantes: MaterialFaltanteResumen[];
  pedidos_afectados: {
    pedido_id: number;
    pedido: string;
    material_faltante_cup: number;
  }[];
};

export type SemanaFlujoCaja = {
  numero: number;
  semana: string;
  desde: string;
  hasta: string;
  pedidos_anticipo: number;
  pedidos_liquidacion: number;
  pedidos_produccion: number;
  servicios_proveedor: number;
  anticipos_cup: number;
  liquidaciones_cup: number;
  materiales_cup: number;
  electricidad_cup: number;
  proveedores_cup: number;
  gastos_fijos_cup: number;
  nomina_cup: number;
  entradas_cup: number;
  salidas_cup: number;
  flujo_neto_cup: number;
  saldo_acumulado_cup: number;
  riesgo_liquidez: boolean;
};

export type DashboardFlujoCajaProyectado = {
  meta?: DashboardMeta;
  kpis: {
    saldo_inicial_cup: number;
    saldo_final_cup: number;
    saldo_minimo_cup: number;
    entradas_4_semanas_cup: number;
    salidas_4_semanas_cup: number;
    flujo_neto_4_semanas_cup: number;
    materiales_4_semanas_cup: number;
    pedidos_materiales_revisados: number;
    pedidos_con_material_faltante: number;
    materiales_stock_suficiente: boolean;
    pedidos_en_taller: number;
    pedidos_en_taller_con_falta: number;
    compras_materiales_necesarias_cup: number;
    electricidad_4_semanas_cup: number;
    proveedores_4_semanas_cup: number;
    gastos_fijos_4_semanas_cup: number;
    nomina_4_semanas_cup: number;
    riesgo_liquidez: boolean;
    semana_riesgo: string | null;
  };
  materiales_detalle?: MaterialesDetalle;
  inventario_alerta?: InventarioAlerta;
  semanas: SemanaFlujoCaja[];
};

export type FidelidadKpis = {
  total_clientes: number;
  tarjetas_total: number;
  adopcion_tarjeta: number;
  tarjetas_activas: number;
  tarjetas_completas: number;
  clientes_con_bono: number;
  bono_pendiente_total: number;
  sellos_promedio: number;
  sellos_totales: number;
  meta_sellos: number;
  bono_monto: number;
  dias_expiracion: number;
  ticket_medio_activo: number;
  ticket_medio_inactivo: number;
  pedidos_activos: number;
  pedidos_inactivos: number;
  ingresos_activos: number;
  ingresos_inactivos: number;
  ingresos_activos_30d: number;
  ingresos_activos_90d: number;
  bono_canjeado_total: number;
  pedidos_con_bono: number;
  clientes_en_riesgo: number;
  clientes_por_expirar: number;
  tasa_conversion_bono: number;
  tarjetas_convertidas: number;
  tasa_canje: number;
  monto_bono_otorgado: number;
  monto_bono_canjeado: number;
  tiempo_medio_bono: number;
  bonos_otorgados: number;
  sellos_expirados: number;
  eventos_expiracion: number;
};

export type DistribucionSellos = {
  sellos: number;
  cantidad: number;
};

export type ComposicionIngresos = {
  tipo: string;
  total: number;
};

export type TicketMedioFidelidad = {
  tipo: string;
  ticket: number;
  pedidos: number;
};

export type TendenciaFidelidad = {
  mes: string;
  activos: number;
  inactivos: number;
};

export type ClienteFidelidadRiesgo = {
  id: number;
  nombre: string;
  telefono: string;
  sellos: number;
  ultima_compra: string;
  dias_restantes: number;
  urgencia: "alta" | "media" | "baja";
};

export type TarjetaFidelidadResumen = {
  id: number;
  nombre: string;
  telefono: string;
  sellos: number;
  bono_saldo: number;
  ultima_compra: string;
  meta: number;
};

export type DashboardFidelidad = {
  kpis: FidelidadKpis;
  distribucion_sellos: DistribucionSellos[];
  composicion_ingresos: ComposicionIngresos[];
  ticket_medio_data: TicketMedioFidelidad[];
  tendencia_mensual: TendenciaFidelidad[];
  clientes_riesgo_lista: ClienteFidelidadRiesgo[];
  tarjetas_destacadas: TarjetaFidelidadResumen[];
  bonos_pendientes_lista: TarjetaFidelidadResumen[];
};

export type DashboardLeads = {
  meta?: DashboardMeta;
  kpis: {
    total: number; convertidos: number; tasa_conversion: number; nuevos: number;
    contactados: number; interesados: number; perdidos: number;
    mes_total: number; mes_convertidos: number; ultimos_30: number;
  };
  por_estado: { estado: string; label: string; total: number }[];
  por_via: { via: string; label: string; total: number }[];
  tendencia: { dia: string; total: number }[];
  tendencia_mensual: { mes: string; total: number; convertidos: number; perdidos: number; tasa_conversion: number }[];
  conversion_por_via: { via: string; label: string; total: number; convertidos: number; tasa: number }[];
  embudo: { etapa: string; total: number }[];
  recientes: {
    id: number; nombre: string; telefono: string; via_contacto: string; estado: string;
    interes: string; fecha_creacion: string | null; cliente_nombre: string | null;
  }[];
};

export type ParticipacionUtilidad = {
  id: number;
  nombre: string;
  porcentaje: number;
  monto_disponible: number;
};

export type RetiroUtilidadItem = {
  id: number;
  origen: "RetiroUtilidad" | "PagoNomina";
  fecha: string;
  propietario_id: number;
  propietario: string;
  importe: number;
  moneda: "CUP" | "USD";
  tasa_cambio: number;
  monto_cup_equivalente: number;
  metodo: string;
  observaciones: string;
};

export type DashboardDistribucionUtilidades = {
  meta?: DashboardMeta;
  kpis: {
    utilidad_retirable: number;
    efectivo_cup: number;
    obligaciones_cup: number;
    salarios_pendientes_cup: number;
    reserva_cup: number;
    utilidad_acumulada_cup: number;
    total_retirado_cup: number;
  };
  desglose: {
    utilidad_retirable: number;
    efectivo: {
      saldo_cup: number;
      saldo_usd: number;
      tasa_cambio: number;
      total_cup: number;
    };
    obligaciones: {
      deuda_proveedores: number;
      salarios_brutos: number;
      salarios_pagados: number;
      salarios_pendientes: number;
      gasto_fijo_mensual: number;
      total: number;
      reserva_porcentaje: number;
      reserva: number;
      total_con_reserva: number;
    };
    utilidad_acumulada: {
      ingresos: number;
      costos_produccion: number;
      gastos_operativos: number;
      distribuciones: number;
      total: number;
    };
    participaciones: {
      propietarios: ParticipacionUtilidad[];
      total_porcentaje: number;
      valido: boolean;
    };
  };
  participaciones: {
    propietarios: ParticipacionUtilidad[];
    total_porcentaje: number;
    valido: boolean;
  };
  historial: RetiroUtilidadItem[];
  parametros: {
    porcentaje_reserva_seguridad: number;
    gasto_operativo_fijo_mensual: number;
    tasa_cambio: number;
    participacion_dueno_1: number;
    participacion_dueno_2: number;
  };
};


export type ControlFinancieroEstado = "VERDE" | "AMARILLO" | "ROJO" | "ESTIMADO" | "INCOMPLETO";

export type ControlFinancieroIndicador = {
  valor: number | string | null | Record<string, unknown>;
  formula_explicada: string;
  desglose: unknown;
  estado: ControlFinancieroEstado | string;
  notas: string[];
};

export type DashboardControlFinanciero = {
  meta: DashboardMeta & {
    fecha_actualizacion: string;
    metodo_costo: string;
  };
  liquidez: {
    saldo_disponible_total: ControlFinancieroIndicador;
    saldo_cup: ControlFinancieroIndicador;
    saldo_usd: ControlFinancieroIndicador;
    reserva_divisa: ControlFinancieroIndicador;
    flujo_proyectado_4_semanas: ControlFinancieroIndicador;
    minimo_proyectado: ControlFinancieroIndicador;
    alerta: ControlFinancieroIndicador;
    dinero_comprometido: ControlFinancieroIndicador;
  };
  rentabilidad: {
    ingresos_reconocidos: ControlFinancieroIndicador;
    cogs: ControlFinancieroIndicador;
    utilidad_operativa: ControlFinancieroIndicador;
    margen_por_pedido: ControlFinancieroIndicador;
    punto_equilibrio: ControlFinancieroIndicador;
  };
};
export type DashboardData =
  | DashboardResumen
  | DashboardFinanzas
  | DashboardFlujoCajaProyectado
  | DashboardControlFinanciero
  | DashboardProduccion
  | DashboardClientes
  | DashboardFidelidad
  | DashboardLeads;

export const DASHBOARD_TABS: { id: DashboardTab; label: string }[] = [
  { id: "resumen", label: "Resumen" },
  { id: "finanzas", label: "Finanzas" },
  { id: "flujo_caja_proyectado", label: "Flujo de Caja Proyectado" },
  { id: "produccion", label: "Producción" },
  { id: "clientes", label: "Clientes" },
  { id: "fidelidad", label: "Fidelidad" },
  { id: "leads", label: "Leads" },
];

export function isDashboardTab(value: string | undefined): value is DashboardTab {
  return (
    value === "resumen" ||
    value === "finanzas" ||
    value === "flujo_caja_proyectado" ||
    value === "produccion" ||
    value === "clientes" ||
    value === "fidelidad" ||
    value === "leads"
  );
}
