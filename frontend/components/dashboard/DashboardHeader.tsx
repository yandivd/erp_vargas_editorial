"use client";

import Link from "next/link";
import type { MouseEvent } from "react";
import {
  BookOpen,
  Bot,
  CalendarClock,
  CalendarRange,
  CircleDollarSign,
  Filter,
  Gift,
  LayoutGrid,
  QrCode,
  Target,
  TrendingUp,
  Users,
  type LucideIcon,
} from "lucide-react";
import DashboardThemeSelector from "./DashboardThemeSelector";
import {
  DASHBOARD_TABS,
  type DashboardMeta,
  type DashboardPeriodMode,
  type DashboardTab,
} from "@/lib/dashboard";
import { formatDate, periodLabel } from "@/lib/format";
import { fechaHoyHavana, rangoPeriodoActual } from "@/lib/periodo";

const tabIcons: Record<DashboardTab, LucideIcon> = {
  resumen: TrendingUp,
  finanzas: CircleDollarSign,
  flujo_caja_proyectado: CalendarClock,
  produccion: BookOpen,
  clientes: Users,
  fidelidad: Gift,
  leads: Target,
};

function buildFilterQuery(
  desde: string,
  hasta: string,
  modo: DashboardPeriodMode,
): string {
  const params = new URLSearchParams();
  params.set("modo", modo);
  if (modo === "personalizado") {
    if (desde) {
      params.set("desde", desde);
    }
    if (hasta) {
      params.set("hasta", hasta);
    }
  }
  return params.toString();
}

function tabHref(
  tab: DashboardTab,
  desde: string,
  hasta: string,
  modo: DashboardPeriodMode,
): string {
  const filter = buildFilterQuery(desde, hasta, modo);
  return `/?tab=${tab}&${filter}`;
}

type DashboardFilters = {
  desde: string;
  hasta: string;
  modo: DashboardPeriodMode;
};

export default function DashboardHeader({
  tab,
  desde,
  hasta,
  modo,
  meta,
  onTabSelect,
  onFiltersChange,
}: {
  tab: DashboardTab;
  desde: string;
  hasta: string;
  modo: DashboardPeriodMode;
  meta?: DashboardMeta;
  onTabSelect?: (
    tab: DashboardTab,
    event: MouseEvent<HTMLAnchorElement>,
  ) => void;
  onFiltersChange?: (filters: DashboardFilters) => void;
}) {
  const filterQuery = buildFilterQuery(desde, hasta, modo);
  const exportHref = `/api/bff/exportar-ia?${filterQuery}`;

  const aplicarModo = (nuevoModo: DashboardPeriodMode) => {
    if (
      nuevoModo === "anual" ||
      nuevoModo === "mensual" ||
      nuevoModo === "semanal"
    ) {
      onFiltersChange?.({
        ...rangoPeriodoActual(nuevoModo),
        modo: nuevoModo,
      });
      return;
    }
    if (nuevoModo === "global") {
      onFiltersChange?.({ desde: "", hasta: "", modo: nuevoModo });
      return;
    }
    const fecha = hasta || desde || fechaHoyHavana();
    onFiltersChange?.({
      desde: desde || fecha,
      hasta: hasta || fecha,
      modo: nuevoModo,
    });
  };

  const aplicarDesde = (valor: string) => {
    if (!valor) {
      const nuevoModo = hasta ? modo : "anual";
      onFiltersChange?.({ desde: "", hasta, modo: nuevoModo });
      return;
    }
    const nuevoHasta = valor;
    onFiltersChange?.({ desde: valor, hasta: nuevoHasta, modo: "personalizado" });
  };

  const aplicarHasta = (valor: string) => {
    if (!valor) {
      const nuevoModo = desde ? modo : "anual";
      onFiltersChange?.({ desde, hasta: "", modo: nuevoModo });
      return;
    }
    const nuevoDesde = desde && desde <= valor ? desde : valor;
    onFiltersChange?.({ desde: nuevoDesde, hasta: valor, modo: "personalizado" });
  };

  return (
    <>
      <div className="mb-4 flex flex-col justify-between gap-3 lg:flex-row lg:items-center">
        <div>
          <h1 className="mb-0 flex items-center gap-2 text-2xl font-bold text-ink">
            <LayoutGrid className="h-6 w-6 text-brand" aria-hidden="true" />
            Dashboard
          </h1>
          <p className="mb-0 text-muted">{periodLabel(meta)}</p>
        </div>

        <div className="flex flex-col items-stretch gap-2 sm:flex-row sm:items-end">
          <form
            method="get"
            onSubmit={(event) => event.preventDefault()}
            className="flex flex-col items-stretch gap-2 sm:flex-row sm:items-end"
          >
            <input type="hidden" name="tab" value={tab} />
            <div>
              <label
                htmlFor="modo"
                className="mb-0 block text-sm text-muted"
              >
                Período
              </label>
              <select
                id="modo"
                name="modo"
                value={modo}
                onChange={(event) =>
                  aplicarModo(event.target.value as DashboardPeriodMode)
                }
                className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
              >
                <option value="anual">Año actual</option>
                <option value="mensual">Mes actual</option>
                <option value="semanal">Semana actual</option>
                <option value="personalizado">Personalizado</option>
                <option value="global">Global</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="desde"
                className="mb-0 block text-sm text-muted"
              >
                Desde
              </label>
              <input
                id="desde"
                type="date"
                name="desde"
                value={desde}
                onChange={(event) => aplicarDesde(event.target.value)}
                className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
              />
            </div>
            <div>
              <label
                htmlFor="hasta"
                className="mb-0 block text-sm text-muted"
              >
                Hasta
              </label>
              <input
                id="hasta"
                type="date"
                name="hasta"
                value={hasta}
                onChange={(event) => aplicarHasta(event.target.value)}
                className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1.5 rounded-md bg-brand px-3 py-1.5 text-sm font-semibold text-white transition hover:bg-brand-dark"
            >
              <Filter className="h-4 w-4" aria-hidden="true" />
              Filtrar
            </button>
          </form>

          <DashboardThemeSelector />

          <a
            href="/api/bff/tarjeta/qr/"
            download="qr-tarjeta.png"
            className="inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
            title="Descargar QR de Tarjeta"
          >
            <QrCode className="h-4 w-4" aria-hidden="true" />
            Descargar QR de Tarjeta
          </a>

          <a
            href={exportHref}
            className="inline-flex items-center justify-center gap-1.5 rounded-md bg-slate-900 px-3 py-1.5 text-sm font-semibold text-white transition hover:bg-slate-800"
            title="Descargar JSON para IA"
          >
            <Bot className="h-4 w-4" aria-hidden="true" />
            Exportar para IA
          </a>

          <Link
            href={tabHref(tab, desde, hasta, "anual")}
            className="inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            <CalendarRange className="h-4 w-4" aria-hidden="true" />
            Año actual
          </Link>
        </div>
      </div>

      {meta?.advertencia_tasa ? (
        <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <strong>La tasa de cambio no está configurada o es igual a 1.00.</strong>{" "}
          Configura <strong>Tasa_cambio</strong> en Parámetros para que los totales
          consolidados sean correctos.
        </div>
      ) : null}

      <div className="mb-4 flex flex-col justify-between gap-2 rounded-lg border border-line bg-white px-4 py-3 text-sm text-slate-700 md:flex-row">
        <span>
          <strong className="text-brand">Datos financieros</strong> desde el{" "}
          <strong>{formatDate(meta?.corte_financiero) || "02/08/2026"}</strong>
          {meta?.referencia_corte ? ` (referencia ${meta.referencia_corte})` : ""}.
        </span>
        <span className="text-muted">
          {modo === "global"
            ? "Global incluye el historial anterior al corte."
            : modo === "anual"
              ? "El año actual aplica a todos los KPIs."
              : modo === "mensual"
                ? "El mes actual aplica a todos los KPIs."
                : modo === "semanal"
                  ? "La semana actual (lunes a hoy) aplica a todos los KPIs."
                  : "El rango elegido aplica a todos los KPIs. Marca una fecha en Desde para filtrar solo ese día."}
        </span>
      </div>

      <nav className="mb-4 flex flex-nowrap gap-1 overflow-x-auto overscroll-x-contain border-b border-line">
        {DASHBOARD_TABS.map((item) => {
          const Icon = tabIcons[item.id];
          const active = item.id === tab;

          return (
            <Link
              key={item.id}
              href={tabHref(item.id, desde, hasta, modo)}
              onClick={
                onTabSelect ? (event) => onTabSelect(item.id, event) : undefined
              }
              className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 px-4 py-3 text-sm font-semibold transition ${
                active
                  ? "border-brand text-brand"
                  : "border-transparent text-muted hover:text-slate-700"
              }`}
              aria-current={active ? "page" : undefined}
            >
              <Icon className="hidden h-4 w-4 sm:block" aria-hidden="true" />
              {item.label}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
