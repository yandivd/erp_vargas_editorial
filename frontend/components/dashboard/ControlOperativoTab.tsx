"use client";

import { useState } from "react";
import { CheckCircle2, Info } from "lucide-react";
import { KpiCard } from "./ui";
import type { ControlFinancieroIndicador } from "@/lib/dashboard";
import { formatDateTime } from "@/lib/format";

type Indicador = ControlFinancieroIndicador;

type CatalogoTop = { libro_id: number; titulo: string; autor: string; total: number; sesiones?: number };
type CatalogoAnalytics = {
  resumen?: { vistas?: number; agregados_cesta?: number; favoritos?: number; checkouts?: number; conversion_vista_a_cesta_pct?: number; conversion_cesta_a_checkout_pct?: number };
  mas_visitados?: CatalogoTop[];
  mas_agregados_cesta?: CatalogoTop[];
  mas_favoritos?: CatalogoTop[];
};

export type DashboardControlOperativo = {
  meta: { fecha_actualizacion: string; desde: string; hasta: string; modo?: string };
  pedidos_en_taller: Indicador;
  cuello_botella: Indicador;
  pedidos_estancados: Indicador;
  capacidad_taller: Indicador;
  materiales_criticos: Indicador;
  cumplimiento_entrega: Indicador;
  catalogo?: CatalogoAnalytics;
};

function esNum(v: unknown): v is number { return typeof v === "number" && Number.isFinite(v); }
function asObj(v: unknown): Record<string, unknown> { return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {}; }
function asArr(v: unknown): unknown[] { return Array.isArray(v) ? v : []; }

function estadoClasses(estado: string): string {
  switch (estado) {
    case "VERDE":
    case "OK": return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "AMARILLO":
    case "ALERTA": return "bg-amber-100 text-amber-800 border-amber-200";
    case "ROJO":
    case "CRITICO": return "bg-red-100 text-red-800 border-red-200";
    case "ESTIMADO": return "bg-sky-100 text-sky-800 border-sky-200";
    default: return "bg-zinc-100 text-zinc-700 border-zinc-200";
  }
}

function Badge({ estado }: { estado: string }) {
  return <span className={`inline-flex shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${estadoClasses(estado)}`}>{estado}</span>;
}

function Detalle({ indicador }: { indicador: Indicador }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3">
      <button type="button" onClick={() => setOpen((v) => !v)} className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline" title={indicador.formula_explicada}>
        <Info className="h-3.5 w-3.5" aria-hidden="true" />
        {open ? "Ocultar detalle" : "Ver desglose"}
      </button>
      {open ? (
        <div className="mt-2 space-y-2 border-t border-black/[0.06] pt-2 text-xs text-muted">
          <div><span className="font-semibold text-ink">Fórmula: </span>{indicador.formula_explicada}</div>
          {indicador.notas?.length ? <ul className="list-disc pl-4">{indicador.notas.map((n, i) => <li key={i}>{n}</li>)}</ul> : null}
          <details>
            <summary className="cursor-pointer font-semibold text-ink">Desglose</summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-zinc-50 p-2 text-[11px] text-zinc-700">{JSON.stringify(indicador.desglose ?? {}, null, 2)}</pre>
          </details>
        </div>
      ) : null}
    </div>
  );
}

function CardShell({ title, indicador, children }: { title: string; indicador: Indicador; children: React.ReactNode }) {
  const estado = String(indicador.estado || "INCOMPLETO");
  return (
    <div className="rounded-xl border border-black/[0.06] bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div className="text-xs font-medium uppercase tracking-wide text-muted">{title}</div>
        <Badge estado={estado} />
      </div>
      {children}
      <Detalle indicador={indicador} />
    </div>
  );
}

function TopLista({ title, items, empty }: { title: string; items: CatalogoTop[]; empty: string }) {
  return (
    <div className="rounded-xl border border-black/[0.06] bg-white p-4 shadow-sm">
      <div className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">{title}</div>
      {items.length === 0 ? <div className="text-xs text-muted">{empty}</div> : (
        <div className="space-y-1.5">
          {items.slice(0, 8).map((it, i) => (
            <div key={`${it.libro_id}-${i}`} className="flex items-center justify-between gap-2 text-xs">
              <div className="min-w-0">
                <div className="truncate font-medium text-ink">{i + 1}. {it.titulo || `Libro #${it.libro_id}`}</div>
                {it.autor ? <div className="truncate text-muted">{it.autor}</div> : null}
              </div>
              <div className="shrink-0 text-right">
                <div className="font-semibold text-ink">{it.total}</div>
                {typeof it.sesiones === "number" ? <div className="text-[10px] text-muted">{it.sesiones} sesiones</div> : null}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ControlOperativoTab({ data }: { data: DashboardControlOperativo }) {
  const { pedidos_en_taller, cuello_botella, pedidos_estancados, capacidad_taller, materiales_criticos, cumplimiento_entrega, meta } = data;
  const catalogo = data.catalogo;
  const taller = asObj(pedidos_en_taller.valor);
  const porEstado = asArr(taller.por_estado) as Record<string, unknown>[];
  const cuello = asObj(cuello_botella.valor);
  const cuelloNombre = typeof cuello.cuello_botella === "string" ? cuello.cuello_botella : null;
  const leadPorEstado = asArr(cuello.por_estado) as Record<string, unknown>[];
  const est = asObj(pedidos_estancados.valor);
  const estLista = asArr(est.pedidos) as Record<string, unknown>[];
  const cap = asObj(capacidad_taller.valor);
  const mats = asObj(materiales_criticos.valor);
  const matsLista = asArr(mats.materiales) as Record<string, unknown>[];
  const cumpl = asObj(cumplimiento_entrega.valor);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-black/[0.06] bg-white px-4 py-3 text-sm">
        <div className="text-muted"><span className="font-medium text-ink">Control Operativo</span> — taller y producción.</div>
        <div className="text-xs text-muted">Actualización: <span className="font-medium text-ink">{formatDateTime(meta.fecha_actualizacion)}</span></div>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard label="Pedidos en taller" value={esNum(taller.total) ? taller.total : "—"} sub="Activos (sin entregados/cancelados)" tone="blue" valueClassName="text-brand" />
        <KpiCard label="Cuello de botella" value={cuelloNombre ?? "—"} sub="Mayor lead time promedio" tone="amber" valueClassName="text-amber-700" />
        <KpiCard label="Pedidos estancados" value={esNum(est.cantidad) ? est.cantidad : 0} sub="> 5 días sin cambio" tone={esNum(est.cantidad) && est.cantidad > 0 ? "red" : "emerald"} valueClassName={esNum(est.cantidad) && est.cantidad > 0 ? "text-red-500" : "text-emerald-600"} />
        <KpiCard label="Cumplimiento entrega" value={esNum(cumpl.porcentaje) ? `${cumpl.porcentaje}%` : "—"} sub={esNum(cumpl.total) ? `${cumpl.cumplidas}/${cumpl.total} a tiempo` : "Sin entregas en período"} tone={esNum(cumpl.porcentaje) ? (cumpl.porcentaje >= 90 ? "emerald" : "amber") : "neutral"} valueClassName={esNum(cumpl.porcentaje) ? (cumpl.porcentaje >= 90 ? "text-emerald-600" : "text-amber-600") : "text-zinc-500"} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <CardShell title="Pedidos en taller (por estado)" indicador={pedidos_en_taller}>
          <div className="space-y-1.5">
            {porEstado.map((r, i) => {
              const nombre = String(r.estado ?? "");
              const cant = Number(r.cantidad ?? 0);
              const total = esNum(taller.total) && taller.total > 0 ? taller.total : 1;
              const pct = Math.round((cant / total) * 100);
              return (
                <div key={i} className="flex items-center gap-2 text-xs">
                  <div className="w-40 shrink-0 truncate text-muted" title={nombre}>{nombre}</div>
                  <div className="h-2 flex-1 rounded bg-zinc-100">
                    <div className="h-2 rounded bg-brand/70" style={{ width: `${pct}%` }} />
                  </div>
                  <div className="w-8 text-right font-semibold text-ink">{cant}</div>
                </div>
              );
            })}
          </div>
        </CardShell>

        <CardShell title="Cuello de botella (lead time por etapa)" indicador={cuello_botella}>
          <div className="space-y-1.5">
            {leadPorEstado.length === 0 ? <div className="text-xs text-muted">Sin datos de historial.</div> : leadPorEstado.slice(0, 10).map((r, i) => {
              const nombre = String(r.estado ?? "");
              const prom = Number(r.promedio_dias ?? 0);
              const isMax = nombre === cuelloNombre;
              return (
                <div key={i} className={`flex items-center justify-between gap-2 rounded px-2 py-1 text-xs ${isMax ? "bg-red-50 text-red-700" : "text-muted"}`}>
                  <span className={`truncate ${isMax ? "font-semibold" : ""}`}>{nombre}{isMax ? " (más lento)" : ""}</span>
                  <span className={`shrink-0 font-semibold ${isMax ? "text-red-700" : "text-ink"}`}>{prom.toFixed(2)} días</span>
                </div>
              );
            })}
          </div>
        </CardShell>

        <CardShell title="Pedidos estancados (> 5 días)" indicador={pedidos_estancados}>
          {estLista.length === 0 ? (
            <div className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> Sin pedidos estancados.</div>
          ) : (
            <div className="max-h-64 overflow-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-muted"><th className="py-1 pr-2">Pedido</th><th className="py-1 pr-2">Cliente</th><th className="py-1 pr-2">Estado</th><th className="py-1 text-right">Días</th></tr></thead>
                <tbody>
                  {estLista.slice(0, 20).map((p, i) => (
                    <tr key={i} className="border-t border-black/[0.04]">
                      <td className="py-1 pr-2 font-medium text-ink">{String(p.referencia ?? p.pedido_id ?? "")}</td>
                      <td className="py-1 pr-2 text-muted">{String(p.cliente ?? "")}</td>
                      <td className="py-1 pr-2 text-muted">{String(p.estado ?? "")}</td>
                      <td className="py-1 text-right font-semibold text-red-600">{String(p.dias_en_estado ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardShell>

        <CardShell title="Capacidad del taller" indicador={capacidad_taller}>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg bg-zinc-50 p-3">
              <div className="text-xs text-muted">Promedio / semana</div>
              <div className="mt-1 text-2xl font-bold text-ink">{esNum(cap.promedio_libros_semana) ? cap.promedio_libros_semana : "—"}</div>
              <div className="text-xs text-muted">libros</div>
            </div>
            <div className="rounded-lg bg-zinc-50 p-3">
              <div className="text-xs text-muted">Últimos 30 días</div>
              <div className="mt-1 text-2xl font-bold text-ink">{esNum(cap.total_libros_30_dias) ? cap.total_libros_30_dias : "—"}</div>
              <div className="text-xs text-muted">{esNum(cap.pedidos_30_dias) ? `${cap.pedidos_30_dias} pedidos` : ""}</div>
            </div>
          </div>
        </CardShell>

        <CardShell title="Materiales críticos" indicador={materiales_criticos}>
          <div className="space-y-2">
            {matsLista.map((m, i) => {
              const estMat = String(m.estado ?? "INCOMPLETO");
              return (
                <div key={i} className="flex items-center justify-between gap-2 rounded-lg border border-black/[0.05] px-3 py-2 text-xs">
                  <div className="min-w-0">
                    <div className="font-medium text-ink">{String(m.material ?? "")}</div>
                    <div className="text-muted">Stock: {String(m.stock_actual ?? "—")} / Req: {String(m.requerido ?? "—")} {m.unidad ? String(m.unidad) : ""}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    {esNum(m.deficit) && m.deficit > 0 ? <span className="text-red-600">Déficit: {m.deficit}</span> : null}
                    <Badge estado={estMat} />
                  </div>
                </div>
              );
            })}
          </div>
        </CardShell>

        <CardShell title="Cumplimiento de entrega (%)" indicador={cumplimiento_entrega}>
          <div className="flex items-center gap-4">
            <div className={`flex h-20 w-20 items-center justify-center rounded-full border-4 ${esNum(cumpl.porcentaje) ? (cumpl.porcentaje >= 90 ? "border-emerald-400 text-emerald-700" : "border-amber-400 text-amber-700") : "border-zinc-200 text-zinc-500"}`}>
              <span className="text-lg font-bold">{esNum(cumpl.porcentaje) ? `${cumpl.porcentaje}%` : "—"}</span>
            </div>
            <div className="text-sm text-muted">
              <div><span className="font-semibold text-ink">{String(cumpl.cumplidas ?? 0)}</span> entregas a tiempo</div>
              <div><span className="font-semibold text-ink">{String(cumpl.total ?? 0)}</span> total con fecha prometida</div>
              {!esNum(cumpl.porcentaje) ? <div className="mt-1 text-xs">Sin entregas con fecha prometida en el período.</div> : null}
            </div>
          </div>
        </CardShell>
      </div>

      <div className="mt-6 mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">Catálogo (analytics)</h3>
        <div className="text-xs text-muted">Vistas / cesta / favoritos / checkout</div>
      </div>
      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard label="Vistas de libros" value={catalogo?.resumen?.vistas ?? 0} sub="Eventos view_libro" tone="blue" valueClassName="text-brand" />
        <KpiCard label="Agregados a cesta" value={catalogo?.resumen?.agregados_cesta ?? 0} sub={catalogo?.resumen?.conversion_vista_a_cesta_pct != null ? `${catalogo.resumen.conversion_vista_a_cesta_pct}% desde vistas` : "Eventos add_to_cart"} tone="amber" valueClassName="text-amber-700" />
        <KpiCard label="Favoritos" value={catalogo?.resumen?.favoritos ?? 0} sub="Eventos add_favorito" tone="emerald" valueClassName="text-emerald-600" />
        <KpiCard label="Checkouts" value={catalogo?.resumen?.checkouts ?? 0} sub={catalogo?.resumen?.conversion_cesta_a_checkout_pct != null ? `${catalogo.resumen.conversion_cesta_a_checkout_pct}% desde cesta` : "Eventos checkout"} tone="neutral" valueClassName="text-zinc-700" />
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <TopLista title="Libros más visitados" items={catalogo?.mas_visitados ?? []} empty="Aún no hay visitas registradas." />
        <TopLista title="Más agregados a cesta" items={catalogo?.mas_agregados_cesta ?? []} empty="Aún no hay eventos de cesta." />
        <TopLista title="Más agregados a favoritos" items={catalogo?.mas_favoritos ?? []} empty="Aún no hay favoritos registrados." />
      </div>
    </>
  );
}
