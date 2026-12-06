"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  ComportamientoPedidoMes,
  ComposicionIngresos,
  GastoCajaCategoria,
  GastoCajaLibroMes,
  DesgloseIngreso,
  DistribucionSellos,
  FlujoDineroMes,
  FrecuenciaData,
  IngresoGastoMes,
  MapaCalorDia,
  PedidosCreadosMes,
  PedidosCreadosPeriodo,
  PedidosMesSerie,
  ProyeccionMes,
  PuntoIngresoReconocido,
  PuntoProyeccionCaja,
  SemanaMovimiento,
  TendenciaFidelidad,
  TendenciaMes,
  TendenciaMensual,
  TicketMedioFidelidad,
  TiempoEstado,
  TipoCliente,
  TopLibro,
  VentaMensual,
} from "@/lib/dashboard";
import { money } from "@/lib/format";

const chartColors = [
  "#10b981",
  "#3b82f6",
  "#f59e0b",
  "#8b5cf6",
  "#ef4444",
  "#06b6d4",
  "#ec4899",
  "#84cc16",
  "#f97316",
  "#6366f1",
];

const axisTick = { fontSize: 12, fill: "#64748b" };

function EmptyChart({ message = "Sin datos" }: { message?: string }) {
  return (
    <div className="flex h-full items-center justify-center text-sm text-muted">
      {message}
    </div>
  );
}

function tooltipMoney(value: unknown) {
  return money(Number(value ?? 0));
}

function tooltipVentasMensuales(value: unknown, name: unknown) {
  if (name === "Pedidos") {
    return Number(value ?? 0);
  }
  return money(Number(value ?? 0));
}

type OrderBehaviorTooltipProps = {
  active?: boolean;
  label?: string;
  payload?: {
    dataKey?: string | number;
    name?: string;
    value?: number;
    payload?: ComportamientoPedidoMes;
  }[];
};

function OrderBehaviorTooltip({
  active,
  label,
  payload,
}: OrderBehaviorTooltipProps) {
  if (!active || !payload?.length) {
    return null;
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-semibold text-ink">{label}</p>
      {payload.map((item) => {
        const fila = item.payload;
        if (!fila) {
          return null;
        }
        const esEntregado = item.dataKey === "entregados";
        const monto = esEntregado
          ? fila.ingreso_entregados
          : fila.ingreso_total;
        return (
          <p key={String(item.dataKey)} className="text-slate-600">
            {item.name}: {Number(item.value ?? 0)} pedidos | {money(monto)} CUP
          </p>
        );
      })}
    </div>
  );
}

export function IncomeBreakdownChart({
  data,
  emptyMessage = "Sin ingresos operativos",
}: {
  data: DesgloseIngreso[];
  emptyMessage?: string;
}) {
  if (!data.length) {
    return <EmptyChart message={emptyMessage} />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={data}
          dataKey="total"
          nameKey="categoria"
          innerRadius={55}
          outerRadius={90}
          paddingAngle={2}
        >
          {data.map((entry, index) => (
            <Cell
              key={`${entry.categoria}-${index}`}
              fill={chartColors[index % chartColors.length]}
            />
          ))}
        </Pie>
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function LiquidezRealChart({ data }: { data: DesgloseIngreso[] }) {
  const total = data.reduce((acc, item) => acc + Number(item.total || 0), 0);
  if (!data.length || total <= 0) {
    return <EmptyChart message="Sin liquidez registrada" />;
  }

  const chartData = data.map((item) => ({
    ...item,
    etiqueta: `${item.categoria} · ${(Number(item.total || 0) / total * 100).toFixed(1)}%`,
  }));
  const colores: Record<string, string> = {
    Efectivo: '#10b981',
    Transferencia: '#3b82f6',
    USD: '#f59e0b',
  };

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={chartData}
          dataKey="total"
          nameKey="etiqueta"
          innerRadius={55}
          outerRadius={90}
          paddingAngle={2}
          labelLine={false}
          label={({ percent }) => `${((percent ?? 0) * 100).toFixed(1)}%`}
        >
          {chartData.map((entry, index) => (
            <Cell
              key={`${entry.categoria}-${index}`}
              fill={colores[entry.categoria] ?? chartColors[index % chartColors.length]}
            />
          ))}
        </Pie>
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function TrendChart({ data }: { data: TendenciaMes[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Area
          type="monotone"
          dataKey="ingresos"
          name="Ingresos"
          stroke="#10b981"
          strokeWidth={2}
          fill="rgba(16,185,129,.12)"
          dot={false}
        />
        <Area
          type="monotone"
          dataKey="gastos"
          name="Gastos"
          stroke="#ef4444"
          strokeWidth={2}
          fill="rgba(239,68,68,.10)"
          dot={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function VentasMensualesChart({ data }: { data: VentaMensual[] }) {
  if (!data.length) {
    return <EmptyChart message="Sin ventas en el período seleccionado" />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis
          yAxisId="dinero"
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <YAxis
          yAxisId="pedidos"
          orientation="right"
          tick={axisTick}
          width={40}
          allowDecimals={false}
        />
        <Tooltip formatter={tooltipVentasMensuales} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Line
          yAxisId="pedidos"
          type="monotone"
          dataKey="pedidos"
          name="Pedidos"
          stroke="#3b82f6"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4 }}
        />
        <Line
          yAxisId="dinero"
          type="monotone"
          dataKey="dinero"
          name="Ingresos reconocidos"
          stroke="#10b981"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4 }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function IngresosReconocidosChart({
  data,
}: {
  data: PuntoIngresoReconocido[];
}) {
  if (!data.length) {
    return <EmptyChart message="Sin ingresos reconocidos en el período" />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="label" tick={axisTick} interval="preserveStartEnd" />
        <YAxis
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Line
          type="monotone"
          dataKey="ingresos"
          name="Ingresos reconocidos"
          stroke="#10b981"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4 }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function GastosCajaChart({ data }: { data: GastoCajaCategoria[] }) {
  if (!data.length) {
    return <EmptyChart message="Sin gastos de caja en el período" />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={data}
          dataKey="total"
          nameKey="categoria"
          innerRadius={55}
          outerRadius={90}
          paddingAngle={2}
        >
          {data.map((entry, index) => (
            <Cell
              key={`${entry.categoria}-${index}`}
              fill={chartColors[index % chartColors.length]}
            />
          ))}
        </Pie>
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function ProyeccionCajaChart({
  data,
}: {
  data: PuntoProyeccionCaja[];
}) {
  if (!data.length) {
    return <EmptyChart message="Sin datos de proyección de caja" />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="semana" tick={axisTick} />
        <YAxis
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <ReferenceLine y={0} stroke="#ef4444" strokeDasharray="4 4" />
        <Line
          type="monotone"
          dataKey="saldo_real"
          name="Saldo real"
          stroke="#10b981"
          strokeWidth={2}
          connectNulls
          dot={{ r: 3 }}
        />
        <Line
          type="monotone"
          dataKey="saldo_proyectado"
          name="Saldo proyectado"
          stroke="#3b82f6"
          strokeWidth={2}
          strokeDasharray="6 4"
          connectNulls
          dot={{ r: 3 }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function PedidosCreadosPorMesChart({
  data,
  anios,
  compararAnteriores = false,
}: {
  data: PedidosCreadosMes[];
  anios: number[];
  compararAnteriores?: boolean;
}) {
  if (!data.length) {
    return <EmptyChart message="Sin pedidos creados en el período seleccionado" />;
  }

  const desplazarAnio = (etiqueta: string, desplazamiento: number) =>
    etiqueta.replace(/\d{4}$/, (anio) => String(Number(anio) - desplazamiento));
  const nombreSerie = (desplazamiento: number) =>
    `${desplazarAnio(data[0].mes, desplazamiento)} – ${desplazarAnio(
      data[data.length - 1].mes,
      desplazamiento,
    )}`;
  const aniosVisibles = compararAnteriores ? anios : anios.slice(0, 1);
  const series = aniosVisibles.length
    ? aniosVisibles.map((anio, indice) => ({
        clave: String(anio),
        nombre: nombreSerie(indice),
      }))
    : [{ clave: "pedidos", nombre: nombreSerie(0) }];
  const colores = ["#3b82f6", "#94a3b8", "#cbd5e1"];

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} interval={0} />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        {series.map((serie, indice) => (
          <Bar
            key={serie.clave}
            dataKey={serie.clave}
            name={serie.nombre}
            fill={colores[indice % colores.length]}
            radius={[3, 3, 0, 0]}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function PedidosCreadosPeriodoChart({
  data,
  compararAnterior = false,
}: {
  data: PedidosCreadosPeriodo;
  compararAnterior?: boolean;
}) {
  if (!data.puntos.length) {
    return <EmptyChart message="Sin pedidos creados en el período seleccionado" />;
  }

  const mostrarAnterior = compararAnterior && data.permite_comparar;

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={data.puntos}
        margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis
          dataKey="etiqueta"
          tick={axisTick}
          interval={
            data.granularidad === "dia" && data.puntos.length > 10 ? 1 : 0
          }
        />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar
          dataKey="actual"
          name={data.etiqueta_actual}
          fill="#3b82f6"
          radius={[3, 3, 0, 0]}
        />
        {mostrarAnterior ? (
          <Bar
            dataKey="anterior"
            name={data.etiqueta_anterior}
            fill="#94a3b8"
            radius={[3, 3, 0, 0]}
          />
        ) : null}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function GastoCajaVsGastoLibrosChart({
  data,
}: {
  data: GastoCajaLibroMes[];
}) {
  if (!data.length) {
    return (
      <EmptyChart message="Sin gastos ni consumos en el período seleccionado" />
    );
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis
          yAxisId="mensual"
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <YAxis
          yAxisId="pendiente"
          orientation="right"
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar
          yAxisId="mensual"
          dataKey="gasto_caja"
          name="Gasto en caja"
          fill="#ef4444"
          radius={[3, 3, 0, 0]}
        />
        <Bar
          yAxisId="mensual"
          dataKey="gasto_libros"
          name="Gasto en libros"
          fill="#f59e0b"
          radius={[3, 3, 0, 0]}
        />
        <Line
          yAxisId="pendiente"
          type="monotone"
          dataKey="pendiente"
          name="Pendiente por imputar"
          stroke="#3b82f6"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4 }}
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function ProjectionChart({ data }: { data: ProyeccionMes[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Line
          type="monotone"
          dataKey="ingresos"
          name="Ingresos proyectados"
          stroke="#3b82f6"
          strokeWidth={2}
          strokeDasharray="6 4"
          dot={false}
        />
        <Line
          type="monotone"
          dataKey="gastos"
          name="Gastos proyectados"
          stroke="#f59e0b"
          strokeWidth={2}
          strokeDasharray="6 4"
          dot={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function WeeklyChart({ data }: { data: SemanaMovimiento[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="semana" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="ingresos" name="Ingresos" fill="#10b981" radius={[3, 3, 0, 0]} />
        <Bar dataKey="gastos" name="Gastos" fill="#ef4444" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function MonthlyFinanceChart({ data }: { data: IngresoGastoMes[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="ingresos" name="Ingresos" fill="#10b981" radius={[3, 3, 0, 0]} />
        <Bar dataKey="gastos" name="Gastos" fill="#ef4444" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function FlujoDineroRealChart({ data }: { data: FlujoDineroMes[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={tooltipMoney} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="entradas" name="Entradas" fill="#10b981" radius={[3, 3, 0, 0]} />
        <Bar dataKey="salidas" name="Salidas reales" fill="#ef4444" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendProjectionChart({ data }: { data: TendenciaMensual[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  const chartData = data.map((item) => {
    const isProjected = item.tipo === "proyeccion";
    return {
      mes: item.mes,
      ingresos: isProjected ? null : item.ingresos,
      gastos: isProjected ? null : item.gastos,
      ingresos_proyectados: isProjected ? item.ingresos : null,
      gastos_proyectados: isProjected ? item.gastos : null,
    };
  });

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Line
          type="monotone"
          dataKey="ingresos"
          name="Ingresos"
          stroke="#10b981"
          strokeWidth={2}
          connectNulls
          dot={false}
        />
        <Line
          type="monotone"
          dataKey="gastos"
          name="Gastos"
          stroke="#ef4444"
          strokeWidth={2}
          connectNulls
          dot={false}
        />
        <Line
          type="monotone"
          dataKey="ingresos_proyectados"
          name="Ingresos proyectados"
          stroke="#10b981"
          strokeWidth={2}
          strokeDasharray="6 4"
          connectNulls
          dot={false}
        />
        <Line
          type="monotone"
          dataKey="gastos_proyectados"
          name="Gastos proyectados"
          stroke="#ef4444"
          strokeWidth={2}
          strokeDasharray="6 4"
          connectNulls
          dot={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function WeekdayIncomeChart({ data }: { data: MapaCalorDia[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="dia" tick={axisTick} />
        <YAxis tick={axisTick} width={70} tickFormatter={(value) => money(Number(value))} />
        <Tooltip formatter={tooltipMoney} />
        <Bar dataKey="total" name="Ingresos" fill="#3b82f6" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function OrderBehaviorChart({
  data,
}: {
  data: ComportamientoPedidoMes[];
}) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip content={<OrderBehaviorTooltip />} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="pedidos" name="Pedidos" fill="#3b82f6" radius={[3, 3, 0, 0]} />
        <Bar dataKey="entregados" name="Entregados" fill="#10b981" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function BottleneckFunnelChart({ data }: { data: TiempoEstado[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  const chartData = data.map((item) => {
    const promedioDias = item.promedio_horas / 24;
    let fill = "#10b981";
    if (promedioDias > 14) {
      fill = "#ef4444";
    } else if (promedioDias >= 7) {
      fill = "#f59e0b";
    }
    return {
      ...item,
      promedio_dias: promedioDias,
      tiempoLabel: `${promedioDias.toFixed(1)} d`,
      fill,
    };
  });

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={chartData}
        layout="vertical"
        margin={{ top: 8, right: 56, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
        <XAxis
          type="number"
          tick={axisTick}
          tickFormatter={(value) => `${Number(value ?? 0).toFixed(0)}d`}
        />
        <YAxis
          dataKey="estado"
          type="category"
          width={140}
          tick={axisTick}
          tickFormatter={(value: string) =>
            value.length > 22 ? `${value.slice(0, 22)}…` : value
          }
        />
        <Tooltip
          cursor={{ fill: "rgba(148,163,184,0.12)" }}
          content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const p = payload[0].payload as {
              estado: string;
              promedio_dias: number;
            };
            return (
              <div className="rounded-md border border-line bg-white px-3 py-2 text-xs shadow-sm">
                {`Estado: ${p.estado} | Tiempo Promedio: ${p.promedio_dias.toFixed(1)} días`}
              </div>
            );
          }}
        />
        <ReferenceLine x={7} stroke="#ef4444" strokeDasharray="4 4" />
        <Bar dataKey="promedio_dias" name="Tiempo promedio (días)" radius={[0, 4, 4, 0]}>
          <LabelList
            dataKey="tiempoLabel"
            position="right"
            fill="#475569"
            fontSize={11}
          />
          {chartData.map((entry, index) => (
            <Cell key={`${entry.estado}-${index}`} fill={entry.fill} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TopBooksChart({ data }: { data: TopLibro[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={data}
        layout="vertical"
        margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
        <XAxis type="number" tick={axisTick} />
        <YAxis
          dataKey="titulo"
          type="category"
          width={130}
          tick={axisTick}
          tickFormatter={(value: string) =>
            value.length > 24 ? `${value.slice(0, 24)}…` : value
          }
        />
        <Tooltip />
        <Bar dataKey="total" name="Pedidos" fill="#3b82f6" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function MonthlyOrdersChart({
  labels,
  series,
}: {
  labels: string[];
  series: PedidosMesSerie[];
}) {
  if (!labels.length || !series.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart
        data={labels.map((label, index) => {
          const row: Record<string, string | number> = { mes: label };
          series.forEach((item) => {
            row[item.label] = item.data[index] ?? 0;
          });
          return row;
        })}
        margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 11 }} />
        {series.map((item, index) => (
          <Line
            key={item.label}
            type="monotone"
            dataKey={item.label}
            name={item.label}
            stroke={chartColors[index % chartColors.length]}
            strokeWidth={2}
            dot={false}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function ClientTypeChart({ data }: { data: TipoCliente[] }) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={data}
          dataKey="total"
          nameKey="tipo"
          innerRadius={50}
          outerRadius={85}
          paddingAngle={2}
        >
          {data.map((entry, index) => (
            <Cell
              key={`${entry.tipo}-${index}`}
              fill={chartColors[index % chartColors.length]}
            />
          ))}
        </Pie>
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function ClientFrequencyChart({ data }: { data: FrecuenciaData }) {
  if (!data.labels.length || !data.data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={data.labels.map((label, index) => ({
          label,
          clientes: data.data[index] ?? 0,
        }))}
        margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="label" tick={axisTick} />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip />
        <Bar dataKey="clientes" name="Clientes" fill="#10b981" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function formatMesCorto(value: unknown): string {
  const [year, month] = String(value ?? "").split("-");
  if (!year || !month) {
    return String(value ?? "");
  }
  return `${month}/${year.slice(2)}`;
}

function segmentoLabel(tipo: string): string {
  if (tipo === "Activos") {
    return "Clientes Activos";
  }
  if (tipo === "Inactivos") {
    return "Clientes Inactivos";
  }
  return tipo;
}

export function DistribucionSellosChart({
  data,
}: {
  data: DistribucionSellos[];
}) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="sellos" tick={axisTick} />
        <YAxis tick={axisTick} width={40} allowDecimals={false} />
        <Tooltip />
        <Bar
          dataKey="cantidad"
          name="Tarjetas"
          fill="#3b82f6"
          radius={[3, 3, 0, 0]}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function ComposicionIngresosChart({
  data,
}: {
  data: ComposicionIngresos[];
}) {
  const chartData = data.map((item) => ({
    ...item,
    tipo: segmentoLabel(item.tipo),
  }));
  const total = chartData.reduce((acc, item) => acc + Number(item.total || 0), 0);

  if (!chartData.length || total <= 0) {
    return <EmptyChart message="Sin ingresos en el período" />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={chartData}
          dataKey="total"
          nameKey="tipo"
          innerRadius={55}
          outerRadius={90}
          paddingAngle={2}
        >
          {chartData.map((entry, index) => (
            <Cell
              key={`${entry.tipo}-${index}`}
              fill={chartColors[index % chartColors.length]}
            />
          ))}
        </Pie>
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function TicketMedioFidelidadChart({
  data,
}: {
  data: TicketMedioFidelidad[];
}) {
  const chartData = data.map((item) => ({
    ...item,
    tipo: segmentoLabel(item.tipo),
  }));

  if (!chartData.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={chartData}
        margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="tipo" tick={axisTick} />
        <YAxis
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <Tooltip formatter={tooltipMoney} />
        <Bar dataKey="ticket" name="Ticket medio" radius={[3, 3, 0, 0]}>
          {chartData.map((entry, index) => (
            <Cell
              key={`${entry.tipo}-${index}`}
              fill={chartColors[index % chartColors.length]}
            />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TendenciaFidelidadChart({
  data,
}: {
  data: TendenciaFidelidad[];
}) {
  if (!data.length) {
    return <EmptyChart />;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} tickFormatter={formatMesCorto} />
        <YAxis
          tick={axisTick}
          width={70}
          tickFormatter={(value) => money(Number(value))}
        />
        <Tooltip formatter={tooltipMoney} />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Line
          type="monotone"
          dataKey="activos"
          name="Clientes Activos"
          stroke="#10b981"
          strokeWidth={2}
          dot={false}
        />
        <Line
          type="monotone"
          dataKey="inactivos"
          name="Clientes Inactivos"
          stroke="#3b82f6"
          strokeWidth={2}
          dot={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}


export function LeadsMensualChart({ data }: { data: { mes: string; total: number; convertidos: number; perdidos: number }[] }) {
  if (!data.length) return <EmptyChart />;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="mes" tick={axisTick} />
        <YAxis tick={axisTick} allowDecimals={false} />
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="total" name="Leads" fill="#3b82f6" radius={[3,3,0,0]} />
        <Bar dataKey="convertidos" name="Convertidos" fill="#10b981" radius={[3,3,0,0]} />
        <Bar dataKey="perdidos" name="Perdidos" fill="#ef4444" radius={[3,3,0,0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function LeadsConversionViaChart({ data }: { data: { label: string; total: number; convertidos: number; tasa: number }[] }) {
  if (!data.length) return <EmptyChart />;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="label" tick={axisTick} />
        <YAxis yAxisId="left" tick={axisTick} allowDecimals={false} />
        <YAxis yAxisId="right" orientation="right" tick={axisTick} unit="%" />
        <Tooltip />
        <Legend verticalAlign="bottom" wrapperStyle={{ fontSize: 12 }} />
        <Bar yAxisId="left" dataKey="total" name="Leads" fill="#94a3b8" radius={[3,3,0,0]} />
        <Bar yAxisId="left" dataKey="convertidos" name="Convertidos" fill="#10b981" radius={[3,3,0,0]} />
        <Line yAxisId="right" type="monotone" dataKey="tasa" name="Tasa %" stroke="#f59e0b" strokeWidth={2} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function LeadsEmbudoChart({ data }: { data: { etapa: string; total: number }[] }) {
  if (!data.length) return <EmptyChart />;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 8, right: 16, left: 20, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis type="number" tick={axisTick} allowDecimals={false} />
        <YAxis type="category" dataKey="etapa" tick={axisTick} width={90} />
        <Tooltip />
        <Bar dataKey="total" name="Leads" fill="#8b5cf6" radius={[0,3,3,0]}>
          {data.map((_, i) => <Cell key={i} fill={chartColors[i % chartColors.length]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function LeadsTendenciaDiariaChart({ data }: { data: { dia: string; total: number }[] }) {
  if (!data.length) return <EmptyChart />;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        <XAxis dataKey="dia" tick={axisTick} />
        <YAxis tick={axisTick} allowDecimals={false} />
        <Tooltip />
        <Area type="monotone" dataKey="total" name="Leads" stroke="#3b82f6" fill="rgba(59,130,246,.12)" strokeWidth={2} />
      </AreaChart>
    </ResponsiveContainer>
  );
}
