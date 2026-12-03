import { useState } from "react";
import { AlertTriangle, Lightbulb, PieChart, TrendingUp, Wallet } from "lucide-react";
import {
  GastosCajaChart,
  LiquidezRealChart,
  ProyeccionCajaChart,
  TrendProjectionChart,
} from "./charts";
import DetalleModal from "./DetalleModal";
import { KpiCard, SectionCard } from "./ui";
import type { DashboardFinanzas } from "@/lib/dashboard";
import { formatDate, formatDateTime, money, number } from "@/lib/format";

type DetalleFinanzas =
  | "ingresos"
  | "gastos"
  | "flujo"
  | "margen"
  | "recaudado"
  | "ganancia"
  | "pendientes"
  | "pasivos"
  | "liquidez"
  | null;

const footerDetalle = (
  <span className="inline-flex rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink">
    Ver detalle
  </span>
);

function FilaResumen({
  label,
  value,
  tone = "ink",
}: {
  label: string;
  value: string;
  tone?: "ink" | "emerald" | "red" | "brand";
}) {
  const toneClass = {
    ink: "text-ink",
    emerald: "text-emerald-600",
    red: "text-red-600",
    brand: "text-brand",
  }[tone];

  return (
    <div className="flex items-center justify-between gap-3 border-b border-line/60 py-2">
      <span className="text-muted">{label}</span>
      <strong className={toneClass}>{value}</strong>
    </div>
  );
}

function TablaMovimientosCaja({
  rows,
  total,
}: {
  rows: DashboardFinanzas["detalle_ingresos_caja"];
  total: number;
}) {
  if (!rows.length) {
    return <p className="text-sm text-muted">Sin movimientos en el período.</p>;
  }

  return (
    <table className="w-full min-w-[980px] text-left text-sm">
      <thead>
        <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
          <th className="px-2 py-2">Fecha</th>
          <th className="px-2 py-2">Categoría</th>
          <th className="px-2 py-2">Concepto</th>
          <th className="px-2 py-2">Cliente / Proveedor</th>
          <th className="px-2 py-2">Pedido</th>
          <th className="px-2 py-2">Método</th>
          <th className="px-2 py-2">Moneda</th>
          <th className="px-2 py-2 text-right">Monto</th>
          <th className="px-2 py-2 text-right">Total CUP</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((item) => {
          const contraparte =
            [item.cliente, item.proveedor].filter(Boolean).join(" · ") || "—";
          return (
            <tr key={item.id} className="border-b border-line/60">
              <td className="px-2 py-2 whitespace-nowrap">
                {formatDate(item.fecha) || "—"}
              </td>
              <td className="px-2 py-2">{item.categoria}</td>
              <td className="px-2 py-2">{item.concepto || "—"}</td>
              <td className="px-2 py-2">{contraparte}</td>
              <td className="px-2 py-2">{item.pedido || "—"}</td>
              <td className="px-2 py-2">{item.metodo}</td>
              <td className="px-2 py-2">{item.moneda}</td>
              <td className="px-2 py-2 text-right whitespace-nowrap">
                {item.moneda === "USD"
                  ? money(item.monto, "USD")
                  : money(item.monto)}
              </td>
              <td className="px-2 py-2 text-right font-semibold whitespace-nowrap">
                {money(item.monto_cup)}
              </td>
            </tr>
          );
        })}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={8} className="px-2 py-3 text-right font-bold">
            Total
          </td>
          <td className="px-2 py-3 text-right font-bold">{money(total)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

function TablaRecaudado({
  rows,
  total,
}: {
  rows: DashboardFinanzas["detalle_recaudado_ventas"];
  total: number;
}) {
  if (!rows.length) {
    return <p className="text-sm text-muted">No hay pedidos entregados en el período.</p>;
  }

  return (
    <table className="w-full min-w-[620px] text-left text-sm">
      <thead>
        <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
          <th className="px-2 py-2">Fecha</th>
          <th className="px-2 py-2">Pedido</th>
          <th className="px-2 py-2">Cliente</th>
          <th className="px-2 py-2 text-right">Precio venta</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((item) => (
          <tr key={item.pedido_id} className="border-b border-line/60">
            <td className="px-2 py-2">{formatDate(item.fecha_entrega) || "—"}</td>
            <td className="px-2 py-2">{item.referencia}</td>
            <td className="px-2 py-2">{item.cliente || "—"}</td>
            <td className="px-2 py-2 text-right font-semibold">
              {money(item.precio_venta)}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={3} className="px-2 py-3 text-right font-bold">
            Total
          </td>
          <td className="px-2 py-3 text-right font-bold">{money(total)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

function TablaGanancia({
  rows,
  promedio,
}: {
  rows: DashboardFinanzas["detalle_ganancia_pedidos"];
  promedio: number;
}) {
  if (!rows.length) {
    return <p className="text-sm text-muted">No hay pedidos entregados en el período.</p>;
  }

  return (
    <table className="w-full min-w-[760px] text-left text-sm">
      <thead>
        <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
          <th className="px-2 py-2">Fecha</th>
          <th className="px-2 py-2">Pedido</th>
          <th className="px-2 py-2">Cliente</th>
          <th className="px-2 py-2 text-right">Ingreso neto</th>
          <th className="px-2 py-2 text-right">Costo estimado</th>
          <th className="px-2 py-2 text-right">Ganancia</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((item) => (
          <tr key={item.pedido_id} className="border-b border-line/60">
            <td className="px-2 py-2">{formatDate(item.fecha_entrega) || "—"}</td>
            <td className="px-2 py-2">{item.referencia}</td>
            <td className="px-2 py-2">{item.cliente || "—"}</td>
            <td className="px-2 py-2 text-right">{money(item.ingreso_neto)}</td>
            <td className="px-2 py-2 text-right">{money(item.costo_estimado)}</td>
            <td className="px-2 py-2 text-right font-semibold">
              {money(item.ganancia)}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={5} className="px-2 py-3 text-right font-bold">
            Ganancia promedio
          </td>
          <td className="px-2 py-3 text-right font-bold">{money(promedio)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

function TablaPendientes({
  rows,
  total,
}: {
  rows: DashboardFinanzas["detalle_pendientes_cobrar"];
  total: number;
}) {
  if (!rows.length) {
    return <p className="text-sm text-muted">No hay saldos pendientes de cobro.</p>;
  }

  return (
    <table className="w-full min-w-[720px] text-left text-sm">
      <thead>
        <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
          <th className="px-2 py-2">Pedido</th>
          <th className="px-2 py-2">Cliente</th>
          <th className="px-2 py-2">Estado</th>
          <th className="px-2 py-2">Fecha pedido</th>
          <th className="px-2 py-2">Entrega</th>
          <th className="px-2 py-2 text-right">Saldo</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((item) => (
          <tr key={item.pedido_id} className="border-b border-line/60">
            <td className="px-2 py-2">{item.referencia}</td>
            <td className="px-2 py-2">{item.cliente || "—"}</td>
            <td className="px-2 py-2">{item.estado || "—"}</td>
            <td className="px-2 py-2">{formatDate(item.fecha_pedido) || "—"}</td>
            <td className="px-2 py-2">
              {formatDate(item.fecha_entrega_prometida) || "—"}
            </td>
            <td className="px-2 py-2 text-right font-semibold">
              {money(item.saldo_pendiente)}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={5} className="px-2 py-3 text-right font-bold">
            Total
          </td>
          <td className="px-2 py-3 text-right font-bold">{money(total)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

function TablaPasivos({
  rows,
  total,
}: {
  rows: DashboardFinanzas["detalle_pasivos"];
  total: number;
}) {
  if (!rows.length) {
    return <p className="text-sm text-muted">No hay pasivos registrados.</p>;
  }

  return (
    <table className="w-full min-w-[620px] text-left text-sm">
      <thead>
        <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
          <th className="px-2 py-2">Categoría</th>
          <th className="px-2 py-2">Concepto</th>
          <th className="px-2 py-2 text-right">Total</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((item, index) => (
          <tr
            key={`${item.categoria}-${index}-${item.concepto}`}
            className="border-b border-line/60"
          >
            <td className="px-2 py-2">{item.categoria}</td>
            <td className="px-2 py-2">{item.concepto}</td>
            <td className="px-2 py-2 text-right font-semibold">
              {money(item.total)}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={2} className="px-2 py-3 text-right font-bold">
            Total
          </td>
          <td className="px-2 py-3 text-right font-bold">{money(total)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

const liquidezConfig = {
  perfecta: {
    label: "Liquidez perfecta",
    tone: "emerald" as const,
    valueClassName: "text-emerald-600",
    box: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  comprometida: {
    label: "Liquidez comprometida",
    tone: "amber" as const,
    valueClassName: "text-amber-600",
    box: "border-amber-200 bg-amber-50 text-amber-800",
  },
  riesgo: {
    label: "Riesgo de liquidez",
    tone: "red" as const,
    valueClassName: "text-red-500",
    box: "border-red-200 bg-red-50 text-red-800",
  },
};

export default function FinanzasTab({ data }: { data: DashboardFinanzas }) {
  const [detalleAbierto, setDetalleAbierto] = useState<DetalleFinanzas>(null);
  const { kpis } = data;
  const liquidez = liquidezConfig[kpis.liquidez_estado] ?? liquidezConfig.riesgo;
  const liquidezReal = data.liquidez_real;
  const detalleRecaudado = data.detalle_recaudado_ventas ?? [];
  const detalleGanancia = data.detalle_ganancia_pedidos ?? [];
  const detallePendientes = data.detalle_pendientes_cobrar ?? [];
  const detallePasivos = data.detalle_pasivos ?? [];
  const detalleIngresos = data.detalle_ingresos_caja ?? [];
  const detalleGastos = data.detalle_gastos_caja ?? [];
  const desgloseLiquidez = [
    { categoria: "Efectivo", total: liquidezReal?.efectivo_cup ?? 0 },
    { categoria: "Transferencia", total: liquidezReal?.transferencia_cup ?? 0 },
    { categoria: "USD", total: liquidezReal?.usd_equiv_cup ?? 0 },
  ];
  const origenLiquidez =
    liquidezReal?.origen === "arqueo"
      ? `Último arqueo: ${formatDateTime(liquidezReal?.fecha_ultimo_arqueo) || "—"}`
      : "Saldo del sistema (sin arqueos registrados)";

  return (
    <>
      <SectionCard
        title="Liquidez Real"
        icon={<Wallet className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="mb-4 text-[0.7rem] text-muted">{origenLiquidez}</div>
        <div className="grid grid-cols-1 gap-2 md:grid-cols-4 md:gap-3">
          <KpiCard
            label="Saldo en CUP"
            value={money(liquidezReal?.saldo_cup ?? 0)}
            sub={`Efectivo ${money(liquidezReal?.efectivo_cup ?? 0)} · Transferencia ${money(liquidezReal?.transferencia_cup ?? 0)}`}
            tone="emerald"
            valueClassName="text-emerald-600"
            onClick={() => setDetalleAbierto("liquidez")}
            footer={footerDetalle}
          />
          <KpiCard
            label="Saldo en USD"
            value={money(liquidezReal?.saldo_usd ?? 0, "USD")}
            sub="Disponible en divisa"
            tone="cyan"
            onClick={() => setDetalleAbierto("liquidez")}
            footer={footerDetalle}
          />
          <KpiCard
            label="Equivalente USD en CUP"
            value={money(liquidezReal?.usd_equiv_cup ?? 0)}
            sub={`Tasa: ${number(data.meta?.tasa_cambio ?? 0)}`}
            tone="blue"
            valueClassName="text-brand"
            onClick={() => setDetalleAbierto("liquidez")}
            footer={footerDetalle}
          />
          <KpiCard
            label="Total en CUP"
            value={money(liquidezReal?.total_cup ?? 0)}
            sub="CUP contado + USD convertido"
            tone="violet"
            valueClassName="text-violet-600"
            onClick={() => setDetalleAbierto("liquidez")}
            footer={footerDetalle}
          />
        </div>

        <div className="mt-5 grid gap-4 border-t border-line pt-4 md:grid-cols-2">
          <div>
            <h5 className="mb-3 text-sm font-bold text-ink">
              Composición de la liquidez
            </h5>
            <div className="h-[220px] w-full md:h-[260px]">
              <LiquidezRealChart data={desgloseLiquidez} />
            </div>
          </div>
          <div className="flex flex-col justify-center gap-2 text-sm">
            <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-app px-3 py-2">
              <span className="text-muted">Efectivo</span>
              <strong>{money(liquidezReal?.efectivo_cup ?? 0)}</strong>
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-app px-3 py-2">
              <span className="text-muted">Transferencia</span>
              <strong>{money(liquidezReal?.transferencia_cup ?? 0)}</strong>
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-app px-3 py-2">
              <span className="text-muted">USD (equivalente)</span>
              <strong>{money(liquidezReal?.usd_equiv_cup ?? 0)}</strong>
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-800">
              <span>Total en CUP</span>
              <strong>{money(liquidezReal?.total_cup ?? 0)}</strong>
            </div>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Salidas de Caja"
        icon={<Wallet className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <KpiCard
              label="Gastos de caja del período"
              value={money(kpis.gastos_caja ?? 0)}
              sub="Todo el dinero que salió: inventario, activos, proveedores, nómina y operativos"
              tone="red"
              valueClassName="text-red-500"
              onClick={() => setDetalleAbierto("gastos")}
              footer={footerDetalle}
            />
            <p className="mt-3 text-xs leading-relaxed text-muted">
              Refleja el flujo de caja puro: la compra de material se registra
              al pagar, no cuando se abre para producir; la compra de activos
              también cuenta como salida.
            </p>
          </div>
          <div className="h-[260px]">
            <GastosCajaChart data={data.gastos_caja_por_categoria ?? []} />
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Flujo de caja proyectado (4 semanas)"
        icon={<TrendingUp className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        {data.proyeccion_caja?.riesgo ? (
          <div className="mb-4 flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <div>
              <strong>Riesgo de liquidez proyectado</strong>
              <div>
                El saldo mínimo proyectado es{" "}
                <strong>{money(data.proyeccion_caja.saldo_minimo)}</strong>
                {data.proyeccion_caja.semana_riesgo
                  ? ` (${data.proyeccion_caja.semana_riesgo})`
                  : ""}
                .
              </div>
            </div>
          </div>
        ) : null}
        <div className="h-[240px] w-full md:h-[300px]">
          <ProyeccionCajaChart data={data.proyeccion_caja?.puntos ?? []} />
        </div>
        <p className="mt-2 text-xs text-muted">
          Línea sólida: saldo real de las últimas 4 semanas. Línea punteada:
          proyección a 4 semanas.
        </p>
      </SectionCard>

      <div className="mb-4 grid grid-cols-1 gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard
          label="Total de ingresos de caja"
          value={money(kpis.total_ingresos)}
          sub="Todo el dinero que entró; incluye anticipos y envíos"
          tone="emerald"
          valueClassName="text-emerald-600"
          onClick={() => setDetalleAbierto("ingresos")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Total de gastos de caja"
          value={money(kpis.total_gastos)}
          sub="Todo el dinero que salió; incluye compra de inventario y activos"
          tone="red"
          valueClassName="text-red-500"
          onClick={() => setDetalleAbierto("gastos")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Flujo neto de caja"
          value={money(kpis.utilidades)}
          sub="Ingresos de caja - gastos de caja"
          tone={(kpis.utilidades ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.utilidades ?? 0) >= 0 ? "text-brand" : "text-red-500"}
          onClick={() => setDetalleAbierto("flujo")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Margen de caja"
          value={`${Number(kpis.margen_ganancia ?? 0).toFixed(2)}%`}
          sub="(Ingresos de caja - gastos de caja) / ingresos de caja"
          tone={(kpis.margen_ganancia ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.margen_ganancia ?? 0) >= 0 ? "text-brand" : "text-red-500"}
          onClick={() => setDetalleAbierto("margen")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Total recaudado por ventas"
          value={money(kpis.total_recaudado_ventas)}
          sub="Anticipos + saldos de pedidos entregados"
          tone="blue"
          valueClassName="text-brand"
          onClick={() => setDetalleAbierto("recaudado")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Ganancia promedio por pedido"
          value={money(kpis.ganancia_promedio_pedido)}
          sub="(Ingreso neto - costo costeador) / pedidos entregados"
          tone={(kpis.ganancia_promedio_pedido ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.ganancia_promedio_pedido ?? 0) >= 0 ? "text-brand" : "text-red-500"}
          onClick={() => setDetalleAbierto("ganancia")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Pendientes por cobrar"
          value={money(kpis.pendientes_por_cobrar)}
          sub="Saldo pendiente de pedidos activos"
          tone="amber"
          valueClassName="text-amber-600"
          onClick={() => setDetalleAbierto("pendientes")}
          footer={footerDetalle}
        />
        <KpiCard
          label="Pasivos"
          value={money(kpis.pasivos)}
          sub="Servicios impagos + carátula/encuadernado/cantos proyectados"
          tone="red"
          valueClassName="text-red-500"
          onClick={() => setDetalleAbierto("pasivos")}
          footer={footerDetalle}
        />
      </div>

      <SectionCard
        title="Alerta de liquidez"
        icon={<Lightbulb className="h-5 w-5 text-amber-500" aria-hidden="true" />}
      >
        <div className={`rounded-lg border px-4 py-3 text-sm ${liquidez.box}`}>
          <strong>{liquidez.label}</strong>
          <div className="mt-1">{kpis.liquidez_mensaje}</div>
          <div className="mt-1">
            Efectivo en arqueo: <strong>{money(kpis.efectivo_arqueo)}</strong> · Pasivos:{" "}
            <strong>{money(kpis.pasivos)}</strong>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Ingresos vs gastos de caja y proyección 6 meses"
        icon={<TrendingUp className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="h-[240px] w-full md:h-[300px]">
          <TrendProjectionChart data={data.tendencia_mensual} />
        </div>
      </SectionCard>

      {detalleAbierto === "liquidez" ? (
        <DetalleModal
          title="Desglose de liquidez real"
          subtitle={origenLiquidez}
          onClose={() => setDetalleAbierto(null)}
        >
          <div className="grid gap-2 text-sm">
            <FilaResumen
              label="Efectivo en CUP"
              value={money(liquidezReal?.efectivo_cup ?? 0)}
              tone="emerald"
            />
            <FilaResumen
              label="Transferencia en CUP"
              value={money(liquidezReal?.transferencia_cup ?? 0)}
              tone="emerald"
            />
            <FilaResumen
              label="Saldo en USD"
              value={money(liquidezReal?.saldo_usd ?? 0, "USD")}
              tone="brand"
            />
            <FilaResumen
              label="Equivalente USD en CUP"
              value={money(liquidezReal?.usd_equiv_cup ?? 0)}
              tone="brand"
            />
            <FilaResumen
              label="Total en CUP"
              value={money(liquidezReal?.total_cup ?? 0)}
            />
            <FilaResumen
              label="Saldo del sistema CUP"
              value={money(liquidezReal?.saldo_sistema_cup ?? 0)}
            />
            <FilaResumen
              label="Saldo del sistema USD"
              value={money(liquidezReal?.saldo_sistema_usd ?? 0, "USD")}
            />
            <FilaResumen
              label="Diferencia con arqueo"
              value={money(liquidezReal?.diferencia_cup ?? 0)}
              tone={(liquidezReal?.diferencia_cup ?? 0) >= 0 ? "emerald" : "red"}
            />
          </div>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "ingresos" ? (
        <DetalleModal
          title="Detalle de ingresos de caja"
          subtitle="Listado completo de entradas de caja del período"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaMovimientosCaja
            rows={detalleIngresos}
            total={kpis.total_ingresos}
          />
        </DetalleModal>
      ) : null}

      {detalleAbierto === "gastos" ? (
        <DetalleModal
          title="Detalle de gastos de caja"
          subtitle="Listado completo de salidas de caja del período"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaMovimientosCaja rows={detalleGastos} total={kpis.total_gastos} />
        </DetalleModal>
      ) : null}

      {detalleAbierto === "flujo" ? (
        <DetalleModal
          title="Flujo neto de caja"
          subtitle="Diferencia entre entradas y salidas de caja del período"
          onClose={() => setDetalleAbierto(null)}
        >
          <div className="grid gap-2 text-sm">
            <FilaResumen
              label="Ingresos de caja"
              value={money(kpis.total_ingresos)}
              tone="emerald"
            />
            <FilaResumen
              label="Gastos de caja"
              value={`-${money(kpis.total_gastos)}`}
              tone="red"
            />
            <FilaResumen
              label="Flujo neto"
              value={money(kpis.utilidades)}
              tone={(kpis.utilidades ?? 0) >= 0 ? "brand" : "red"}
            />
          </div>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "margen" ? (
        <DetalleModal
          title="Margen de caja"
          subtitle="(Ingresos de caja - gastos de caja) / ingresos de caja"
          onClose={() => setDetalleAbierto(null)}
        >
          <div className="grid gap-2 text-sm">
            <FilaResumen
              label="Ingresos de caja"
              value={money(kpis.total_ingresos)}
              tone="emerald"
            />
            <FilaResumen
              label="Gastos de caja"
              value={`-${money(kpis.total_gastos)}`}
              tone="red"
            />
            <FilaResumen
              label="Flujo neto"
              value={money(kpis.utilidades)}
              tone={(kpis.utilidades ?? 0) >= 0 ? "brand" : "red"}
            />
            <FilaResumen
              label="Margen de caja"
              value={`${Number(kpis.margen_ganancia ?? 0).toFixed(2)}%`}
              tone={(kpis.margen_ganancia ?? 0) >= 0 ? "brand" : "red"}
            />
          </div>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "recaudado" ? (
        <DetalleModal
          title="Total recaudado por ventas"
          subtitle="Pedidos entregados en el período y su precio de venta"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaRecaudado
            rows={detalleRecaudado}
            total={kpis.total_recaudado_ventas}
          />
        </DetalleModal>
      ) : null}

      {detalleAbierto === "ganancia" ? (
        <DetalleModal
          title="Ganancia promedio por pedido"
          subtitle="Ingreso neto menos costo estimado del costeador, por pedido entregado"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaGanancia
            rows={detalleGanancia}
            promedio={kpis.ganancia_promedio_pedido}
          />
          <p className="mt-3 text-xs text-muted">
            El costo es una estimación del costeador de pedidos, no el costo real
            de inventario.
          </p>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "pendientes" ? (
        <DetalleModal
          title="Pendientes por cobrar"
          subtitle="Saldo pendiente de pedidos activos"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaPendientes rows={detallePendientes} total={kpis.pendientes_por_cobrar} />
        </DetalleModal>
      ) : null}

      {detalleAbierto === "pasivos" ? (
        <DetalleModal
          title="Detalle de pasivos"
          subtitle="Servicios impagos y costos proyectados de carátula, encuadernado y cantos"
          onClose={() => setDetalleAbierto(null)}
        >
          <TablaPasivos rows={detallePasivos} total={kpis.pasivos} />
        </DetalleModal>
      ) : null}
    </>
  );
}
