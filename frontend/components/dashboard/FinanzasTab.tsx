import { Lightbulb, PieChart, TrendingUp, Wallet } from "lucide-react";
import { LiquidezRealChart, TrendProjectionChart } from "./charts";
import { KpiCard, SectionCard } from "./ui";
import type { DashboardFinanzas } from "@/lib/dashboard";
import { formatDateTime, money, number } from "@/lib/format";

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
  const { kpis } = data;
  const liquidez = liquidezConfig[kpis.liquidez_estado] ?? liquidezConfig.riesgo;
  const liquidezReal = data.liquidez_real;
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
          />
          <KpiCard
            label="Saldo en USD"
            value={money(liquidezReal?.saldo_usd ?? 0, "USD")}
            sub="Disponible en divisa"
            tone="cyan"
          />
          <KpiCard
            label="Equivalente USD en CUP"
            value={money(liquidezReal?.usd_equiv_cup ?? 0)}
            sub={`Tasa: ${number(data.meta?.tasa_cambio ?? 0)}`}
            tone="blue"
            valueClassName="text-brand"
          />
          <KpiCard
            label="Total en CUP"
            value={money(liquidezReal?.total_cup ?? 0)}
            sub="CUP contado + USD convertido"
            tone="violet"
            valueClassName="text-violet-600"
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

      <div className="mb-4 grid grid-cols-1 gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard
          label="Total de ingresos"
          value={money(kpis.total_ingresos)}
          sub="Ingresos reales; anticipos cuentan solo si el pedido fue entregado"
          tone="emerald"
          valueClassName="text-emerald-600"
        />
        <KpiCard
          label="Total de gastos"
          value={money(kpis.total_gastos)}
          sub="Gastos reales; compra de inventario no cuenta, sí su salida/consumo"
          tone="red"
          valueClassName="text-red-500"
        />
        <KpiCard
          label="Utilidades"
          value={money(kpis.utilidades)}
          sub="Total de ingresos - total de gastos"
          tone={(kpis.utilidades ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.utilidades ?? 0) >= 0 ? "text-brand" : "text-red-500"}
        />
        <KpiCard
          label="Margen de ganancia"
          value={`${Number(kpis.margen_ganancia ?? 0).toFixed(2)}%`}
          sub="(Ingresos - gastos) / ingresos"
          tone={(kpis.margen_ganancia ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.margen_ganancia ?? 0) >= 0 ? "text-brand" : "text-red-500"}
        />
        <KpiCard
          label="Total recaudado por ventas"
          value={money(kpis.total_recaudado_ventas)}
          sub="Anticipos + saldos de pedidos entregados"
          tone="blue"
          valueClassName="text-brand"
        />
        <KpiCard
          label="Ganancia promedio por pedido"
          value={money(kpis.ganancia_promedio_pedido)}
          sub="(Ingreso neto - costo costeador) / pedidos entregados"
          tone={(kpis.ganancia_promedio_pedido ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis.ganancia_promedio_pedido ?? 0) >= 0 ? "text-brand" : "text-red-500"}
        />
        <KpiCard
          label="Pendientes por cobrar"
          value={money(kpis.pendientes_por_cobrar)}
          sub="Saldo pendiente de pedidos activos"
          tone="amber"
          valueClassName="text-amber-600"
        />
        <KpiCard
          label="Pasivos"
          value={money(kpis.pasivos)}
          sub="Servicios impagos + carátula/encuadernado/cantos proyectados"
          tone="red"
          valueClassName="text-red-500"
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
        title="Ingresos vs gastos y proyección 6 meses"
        icon={<TrendingUp className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="h-[240px] w-full md:h-[300px]">
          <TrendProjectionChart data={data.tendencia_mensual} />
        </div>
      </SectionCard>
    </>
  );
}
