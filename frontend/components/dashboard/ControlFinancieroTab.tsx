"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from "lucide-react";
import { KpiCard, SectionCard } from "./ui";
import type { ControlFinancieroIndicador, DashboardControlFinanciero } from "@/lib/dashboard";
import { formatDateTime, money } from "@/lib/format";

function esNumero(valor: unknown): valor is number {
  return typeof valor === "number" && Number.isFinite(valor);
}

function fmtValor(valor: ControlFinancieroIndicador["valor"], moneda = true): string {
  if (esNumero(valor)) return moneda ? money(valor) : String(valor);
  if (valor && typeof valor === "object" && !Array.isArray(valor)) {
    const obj = valor as Record<string, unknown>;
    if (esNumero(obj.total_cup)) return money(obj.total_cup);
    if (esNumero(obj.saldo_minimo_proyectado_cup)) return money(obj.saldo_minimo_proyectado_cup);
    if (typeof obj.nivel === "string") return obj.nivel;
    if (esNumero(obj.porcentaje)) return `${obj.porcentaje}%`;
  }
  if (valor === null || valor === undefined || valor === "") return "—";
  return String(valor);
}

function estadoClasses(estado: string): string {
  switch (estado) {
    case "VERDE":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "AMARILLO":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "ROJO":
      return "bg-red-100 text-red-800 border-red-200";
    case "ESTIMADO":
      return "bg-sky-100 text-sky-800 border-sky-200";
    case "INCOMPLETO":
      return "bg-zinc-100 text-zinc-700 border-zinc-200";
    default:
      return "bg-zinc-100 text-zinc-700 border-zinc-200";
  }
}

function estadoKpiTone(estado: string): "emerald" | "amber" | "red" | "blue" | "neutral" {
  if (estado === "VERDE") return "emerald";
  if (estado === "AMARILLO") return "amber";
  if (estado === "ROJO") return "red";
  if (estado === "ESTIMADO") return "blue";
  return "neutral";
}

function IndicadorCard({
  label,
  indicador,
  sub,
  moneda = true,
}: {
  label: string;
  indicador: ControlFinancieroIndicador;
  sub?: string;
  moneda?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const estado = String(indicador.estado || "INCOMPLETO");
  return (
    <div className="rounded-xl border border-black/[0.06] bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase tracking-wide text-muted">{label}</div>
          <div className="mt-1 text-2xl font-bold text-ink">{fmtValor(indicador.valor, moneda)}</div>
          {sub ? <div className="mt-1 text-xs text-muted">{sub}</div> : null}
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${estadoClasses(estado)}`}>
          {estado}
        </span>
      </div>
      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="text-xs font-medium text-brand hover:underline"
          title={indicador.formula_explicada}
        >
          {open ? "Ocultar detalle" : "Ver detalle"}
        </button>
        <span className="text-muted" title={indicador.formula_explicada}>
          <Info className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </div>
      {open ? (
        <div className="mt-3 space-y-2 border-t border-black/[0.06] pt-3 text-xs text-muted">
          <div>
            <span className="font-semibold text-ink">Fórmula: </span>
            <span>{indicador.formula_explicada}</span>
          </div>
          {indicador.notas?.length ? (
            <div>
              <span className="font-semibold text-ink">Notas: </span>
              <ul className="mt-1 list-disc pl-4">
                {indicador.notas.map((n, i) => <li key={i}>{n}</li>)}
              </ul>
            </div>
          ) : null}
          <details>
            <summary className="cursor-pointer font-semibold text-ink">Desglose</summary>
            <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded bg-zinc-50 p-2 text-[11px] text-zinc-700">
              {JSON.stringify(indicador.desglose ?? {}, null, 2)}
            </pre>
          </details>
        </div>
      ) : null}
    </div>
  );
}

function AlertaLiquidez({ indicador }: { indicador: ControlFinancieroIndicador }) {
  const estado = String(indicador.estado || "INCOMPLETO");
  const styles =
    estado === "ROJO"
      ? "border-red-200 bg-red-50 text-red-800"
      : estado === "AMARILLO"
        ? "border-amber-200 bg-amber-50 text-amber-800"
        : estado === "VERDE"
          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
          : "border-zinc-200 bg-zinc-50 text-zinc-800";
  const Icon = estado === "VERDE" ? CheckCircle2 : estado === "AMARILLO" ? AlertTriangle : ShieldAlert;
  const desgloseObj = (indicador.desglose && typeof indicador.desglose === "object" && !Array.isArray(indicador.desglose))
    ? (indicador.desglose as Record<string, unknown>)
    : {};
  const valorObj = (indicador.valor && typeof indicador.valor === "object" && !Array.isArray(indicador.valor))
    ? (indicador.valor as Record<string, unknown>)
    : {};
  const minimo = desgloseObj.minimo_proyectado_cup ?? valorObj.saldo_minimo_proyectado_cup;
  const gastosFijos = desgloseObj.gastos_fijos_mes_cup ?? valorObj.gastos_fijos_mes_cup;
  return (
    <div className={`mb-4 rounded-lg border px-4 py-3 text-sm ${styles}`} role={estado === "ROJO" ? "alert" : undefined}>
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <strong>Alerta de liquidez: {estado}</strong>
            <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${estadoClasses(estado)}`}>{estado}</span>
          </div>
          <div className="mt-1">
            Saldo mínimo proyectado: <strong>{esNumero(minimo) ? money(minimo) : "—"}</strong>
            {" · "}Gastos fijos del mes (referencia): <strong>{esNumero(gastosFijos) ? money(gastosFijos) : "—"}</strong>
          </div>
          <div className="mt-1 text-xs opacity-90" title={indicador.formula_explicada}>
            Regla: ROJO si cae por debajo de 0 · AMARILLO si no cubre gastos fijos del mes · VERDE si cubre.
          </div>
        </div>
      </div>
    </div>
  );
}

export default function ControlFinancieroTab({ data }: { data: DashboardControlFinanciero }) {
  const { liquidez, rentabilidad, meta } = data;
  const minimo = liquidez.minimo_proyectado;
  const minimoValor = esNumero(minimo.valor) ? minimo.valor : null;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-black/[0.06] bg-white px-4 py-3 text-sm">
        <div className="text-muted">
          <span className="font-medium text-ink">Control Financiero</span> — liquidez y rentabilidad con trazabilidad.
        </div>
        <div className="text-xs text-muted">
          Fecha de actualización: <span className="font-medium text-ink">{formatDateTime(meta.fecha_actualizacion)}</span>
        </div>
      </div>

      <AlertaLiquidez indicador={liquidez.alerta} />

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard
          label="Saldo mínimo proyectado"
          value={minimoValor === null ? "—" : money(minimoValor)}
          sub="Próximas 4 semanas"
          tone={minimoValor !== null && minimoValor < 0 ? "red" : "emerald"}
          valueClassName={minimoValor !== null && minimoValor < 0 ? "text-red-500" : "text-emerald-600"}
        />
        <KpiCard
          label="Saldo disponible total"
          value={fmtValor(liquidez.saldo_disponible_total.valor)}
          sub="CUP + USD convertido"
          tone={estadoKpiTone(String(liquidez.saldo_disponible_total.estado))}
          valueClassName={String(liquidez.saldo_disponible_total.estado) === "ROJO" ? "text-red-500" : "text-ink"}
        />
        <KpiCard
          label="Utilidad operativa"
          value={fmtValor(rentabilidad.utilidad_operativa.valor)}
          sub="Período seleccionado"
          tone={esNumero(rentabilidad.utilidad_operativa.valor) && rentabilidad.utilidad_operativa.valor < 0 ? "red" : "emerald"}
          valueClassName={esNumero(rentabilidad.utilidad_operativa.valor) && rentabilidad.utilidad_operativa.valor < 0 ? "text-red-500" : "text-emerald-600"}
        />
        <KpiCard
          label="Alerta"
          value={String(liquidez.alerta.estado)}
          sub={minimoValor !== null ? `Mínimo: ${money(minimoValor)}` : "Sin mínimo"}
          tone={estadoKpiTone(String(liquidez.alerta.estado))}
          valueClassName={String(liquidez.alerta.estado) === "ROJO" ? "text-red-500" : String(liquidez.alerta.estado) === "AMARILLO" ? "text-amber-600" : "text-emerald-600"}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard title="Liquidez">
          <p className="mb-3 text-xs text-muted">Disponibilidad real y riesgo de caja</p>
          <div className="grid gap-3 md:grid-cols-2">
            <IndicadorCard label="Saldo disponible total" indicador={liquidez.saldo_disponible_total} />
            <IndicadorCard label="Saldo CUP" indicador={liquidez.saldo_cup} />
            <IndicadorCard label="Saldo USD" indicador={liquidez.saldo_usd} moneda={false} />
            <IndicadorCard label="Reserva en divisa" indicador={liquidez.reserva_divisa} />
            <IndicadorCard label="Flujo proyectado (4 semanas)" indicador={liquidez.flujo_proyectado_4_semanas} />
            <IndicadorCard label="Dinero comprometido" indicador={liquidez.dinero_comprometido} />
          </div>
        </SectionCard>

        <SectionCard title="Rentabilidad">
          <p className="mb-3 text-xs text-muted">Ventas reconocidas y costo real (no estimado)</p>
          <div className="grid gap-3 md:grid-cols-2">
            <IndicadorCard label="Ingresos reconocidos" indicador={rentabilidad.ingresos_reconocidos} />
            <IndicadorCard label="Costo de ventas (COGS)" indicador={rentabilidad.cogs} />
            <IndicadorCard label="Utilidad operativa" indicador={rentabilidad.utilidad_operativa} />
            <IndicadorCard label="Margen por pedido" indicador={rentabilidad.margen_por_pedido} moneda={false} />
            <IndicadorCard label="Punto de equilibrio" indicador={rentabilidad.punto_equilibrio} moneda={false} />
          </div>
        </SectionCard>
      </div>
    </>
  );
}
