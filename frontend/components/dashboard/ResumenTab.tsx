"use client";

import { useMemo, useState } from "react";
import { BarChart3, MapPin } from "lucide-react";
import type { DashboardResumen } from "@/lib/dashboard";
import { money } from "@/lib/format";
import GastoCajaVsGastoLibrosCard from "./GastoCajaVsGastoLibrosCard";
import RecomendacionesFinancierasCard from "./RecomendacionesFinancierasCard";
import {
  IngresosReconocidosChart,
  PedidosCreadosPeriodoChart,
} from "./charts";
import MapaClientesDynamic from "./MapaClientesDynamic";
import DetalleModal from "./DetalleModal";
import { KpiCard, ProjectedMoneyCard, SectionCard } from "./ui";

type DetalleAbierto = "ingresos" | "gastos" | "utilidades" | null;
type PeriodoIngresos = "anual" | "mensual" | "semanal";

const ETIQUETAS_PERIODO: Record<PeriodoIngresos, string> = {
  anual: "Anual",
  mensual: "Mensual",
  semanal: "Semanal",
};

const formatoFecha = (valor: string) => {
  if (!valor) {
    return "";
  }
  const fecha = new Date(
    valor.includes("T") ? valor : `${valor.slice(0, 10)}T00:00:00`,
  );
  if (Number.isNaN(fecha.getTime())) {
    return valor;
  }
  return fecha.toLocaleDateString("es-ES");
};

export default function ResumenTab({ data }: { data: DashboardResumen }) {
  const [compararPedidos, setCompararPedidos] = useState(false);
  const [detalleAbierto, setDetalleAbierto] = useState<DetalleAbierto>(null);
  const [periodoIngresos, setPeriodoIngresos] =
    useState<PeriodoIngresos>("mensual");

  const kpis = data.kpis;
  const margenOperativo =
    kpis.ingresos_operativos > 0
      ? (kpis.utilidades_operativas / kpis.ingresos_operativos) * 100
      : 0;
  const detallesIngresos = useMemo(
    () => data.detalle_ingresos_operativos ?? [],
    [data.detalle_ingresos_operativos],
  );
  const detallesGastos = useMemo(
    () => data.detalle_gastos_operativos ?? [],
    [data.detalle_gastos_operativos],
  );
  const serieIngresos = data.ingresos_reconocidos?.[periodoIngresos] ?? [];

  return (
    <>
      <ProjectedMoneyCard valor={kpis.dinero_proyectado} />

      <div className="mb-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Ingresos operativos"
          value={money(kpis.ingresos_operativos)}
          tone="emerald"
          sub={`Ventas ${money(kpis.ventas_operativas)} · mensajería ${money(kpis.mensajeria_operativa)} · propinas ${money(kpis.propinas_operativas)}`}
          onClick={() => setDetalleAbierto("ingresos")}
          footer={
            <span className="inline-flex rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink">
              Ver detalle
            </span>
          }
        />
        <KpiCard
          label="Gastos operativos"
          value={money(kpis.gastos_operativos)}
          tone="red"
          sub={`Costo real ${money(kpis.costo_produccion_operativo)} · operativos ${money(kpis.gastos_operativos_generales)} · proveedores ${money(kpis.pagos_proveedores_operativo)} · depreciación ${money(kpis.depreciacion_operativa)}`}
          onClick={() => setDetalleAbierto("gastos")}
          footer={
            <span className="inline-flex rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink">
              Ver detalle
            </span>
          }
        />
        <KpiCard
          label="Utilidades operativas"
          value={money(kpis.utilidades_operativas)}
          tone={kpis.utilidades_operativas >= 0 ? "blue" : "red"}
          sub="Ingresos reconocidos menos gastos operativos"
          footer={
            <button
              type="button"
              onClick={() => setDetalleAbierto("utilidades")}
              className="cursor-pointer rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-brand hover:text-brand"
            >
              Ver detalle
            </button>
          }
        />
        <KpiCard
          label="Margen operativo"
          value={`${margenOperativo.toFixed(2)}%`}
          tone={margenOperativo >= 0 ? "blue" : "red"}
          sub={`${money(kpis.utilidades_operativas)} de ${money(kpis.ingresos_operativos)}`}
          footer={
            <span className="inline-flex rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink">
              Utilidad / ingresos
            </span>
          }
        />
      </div>

      <RecomendacionesFinancierasCard data={data.recomendaciones} />

      <SectionCard
        title="Ventas y clientes por ubicación"
        icon={<BarChart3 className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-line bg-app p-3">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h5 className="text-sm font-bold text-ink">
                Ingresos reconocidos
              </h5>
              <div className="flex gap-1">
                {(Object.keys(ETIQUETAS_PERIODO) as PeriodoIngresos[]).map(
                  (periodo) => (
                    <button
                      key={periodo}
                      type="button"
                      onClick={() => setPeriodoIngresos(periodo)}
                      aria-pressed={periodoIngresos === periodo}
                      className={`cursor-pointer rounded-full px-2.5 py-1 text-xs font-semibold transition ${
                        periodoIngresos === periodo
                          ? "bg-brand text-white"
                          : "border border-line bg-white text-ink hover:border-brand hover:text-brand"
                      }`}
                    >
                      {ETIQUETAS_PERIODO[periodo]}
                    </button>
                  ),
                )}
              </div>
            </div>
            <div className="h-[320px]">
              <IngresosReconocidosChart data={serieIngresos} />
            </div>
          </div>
          <div className="rounded-lg border border-line bg-app p-3">
            <h5 className="mb-3 flex items-center gap-2 text-sm font-bold text-ink">
              <MapPin className="h-4 w-4 text-brand" aria-hidden="true" />
              Clientes por municipio
            </h5>
            <MapaClientesDynamic compact />
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Pedidos creados"
        icon={<BarChart3 className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-muted">
            {data.pedidos_creados_periodo.etiqueta_actual}
          </span>
          {data.pedidos_creados_periodo.permite_comparar ? (
            <button
              type="button"
              onClick={() => setCompararPedidos((actual) => !actual)}
              aria-pressed={compararPedidos}
              className="cursor-pointer rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-brand hover:text-brand"
            >
              {compararPedidos
                ? `Ocultar ${data.pedidos_creados_periodo.etiqueta_anterior}`
                : `Comparar con ${data.pedidos_creados_periodo.etiqueta_anterior}`}
            </button>
          ) : null}
        </div>
        <div className="h-[320px]">
          <PedidosCreadosPeriodoChart
            data={data.pedidos_creados_periodo}
            compararAnterior={compararPedidos}
          />
        </div>
      </SectionCard>

      <GastoCajaVsGastoLibrosCard data={data.gasto_caja_vs_gasto_libros} />

      {detalleAbierto === "ingresos" ? (
        <DetalleModal
          title="Detalle de ingresos operativos"
          subtitle="Ventas entregadas, mensajería y propinas del período"
          onClose={() => setDetalleAbierto(null)}
        >
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead>
              <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                <th className="px-2 py-2">Fecha</th>
                <th className="px-2 py-2">Cliente</th>
                <th className="px-2 py-2">Libro</th>
                <th className="px-2 py-2 text-right">Precio venta</th>
                <th className="px-2 py-2 text-right">Mensajería</th>
                <th className="px-2 py-2 text-right">Propina</th>
                <th className="px-2 py-2 text-right">Total</th>
              </tr>
            </thead>
            <tbody>
              {detallesIngresos.map((item, indice) => (
                <tr
                  key={`ingreso-${indice}-${item.referencia}`}
                  className="border-b border-line/60"
                >
                  <td className="px-2 py-2">{formatoFecha(item.fecha)}</td>
                  <td className="px-2 py-2">{item.cliente}</td>
                  <td className="px-2 py-2">{item.libro}</td>
                  <td className="px-2 py-2 text-right">
                    {money(item.precio_venta)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    {money(item.costo_mensajeria)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    {money(item.propina ?? 0)}
                  </td>
                  <td className="px-2 py-2 text-right font-semibold">
                    {money(item.total)}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={6} className="px-2 py-3 text-right font-bold">
                  Total
                </td>
                <td className="px-2 py-3 text-right font-bold">
                  {money(kpis.ingresos_operativos)}
                </td>
              </tr>
            </tfoot>
          </table>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "gastos" ? (
        <DetalleModal
          title="Detalle de gastos operativos"
          subtitle="COGS real, gastos operativos, pagos a proveedores y depreciación"
          onClose={() => setDetalleAbierto(null)}
        >
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead>
              <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                <th className="px-2 py-2">Tipo</th>
                <th className="px-2 py-2">Fecha</th>
                <th className="px-2 py-2">Referencia</th>
                <th className="px-2 py-2">Cliente</th>
                <th className="px-2 py-2">Concepto</th>
                <th className="px-2 py-2 text-right">Total</th>
              </tr>
            </thead>
            <tbody>
              {detallesGastos.map((item, indice) => (
                <tr
                  key={`${item.tipo}-${indice}-${item.referencia}`}
                  className="border-b border-line/60"
                >
                  <td className="px-2 py-2 capitalize">
                    {
                      {
                        produccion: "Producción",
                        gasto_operativo: "Gasto operativo",
                        proveedor: "Proveedor",
                        depreciacion: "Depreciación",
                      }[item.tipo]
                    }
                  </td>
                  <td className="px-2 py-2">{formatoFecha(item.fecha)}</td>
                  <td className="px-2 py-2">{item.referencia || "—"}</td>
                  <td className="px-2 py-2">{item.cliente || "—"}</td>
                  <td className="px-2 py-2">{item.concepto}</td>
                  <td className="px-2 py-2 text-right font-semibold">
                    {money(item.total)}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={5} className="px-2 py-3 text-right font-bold">
                  Total
                </td>
                <td className="px-2 py-3 text-right font-bold">
                  {money(kpis.gastos_operativos)}
                </td>
              </tr>
            </tfoot>
          </table>
        </DetalleModal>
      ) : null}

      {detalleAbierto === "utilidades" ? (
        <DetalleModal
          title="Composición de utilidades operativas"
          subtitle="Resultado devengado del período seleccionado"
          onClose={() => setDetalleAbierto(null)}
        >
          <dl className="grid gap-3 text-sm">
            <div className="flex items-center justify-between border-b border-line/60 py-2">
              <dt>Ingresos operativos</dt>
              <dd className="font-semibold text-emerald-600">
                {money(kpis.ingresos_operativos)}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b border-line/60 py-2">
              <dt>Costo real de producción (inventario)</dt>
              <dd className="font-semibold text-red-600">
                -{money(kpis.costo_produccion_operativo)}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b border-line/60 py-2">
              <dt>Gastos operativos</dt>
              <dd className="font-semibold text-red-600">
                -{money(kpis.gastos_operativos_generales)}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b border-line/60 py-2">
              <dt>Pagos a proveedores</dt>
              <dd className="font-semibold text-red-600">
                -{money(kpis.pagos_proveedores_operativo)}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b border-line/60 py-2">
              <dt>Depreciación de activos</dt>
              <dd className="font-semibold text-red-600">
                -{money(kpis.depreciacion_operativa)}
              </dd>
            </div>
            <div className="flex items-center justify-between py-2 text-base">
              <dt className="font-bold">Utilidades operativas</dt>
              <dd
                className={`font-bold ${
                  kpis.utilidades_operativas >= 0
                    ? "text-emerald-600"
                    : "text-red-600"
                }`}
              >
                {money(kpis.utilidades_operativas)}
              </dd>
            </div>
          </dl>
        </DetalleModal>
      ) : null}
    </>
  );
}
