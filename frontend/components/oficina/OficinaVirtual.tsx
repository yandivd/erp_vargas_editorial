"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, RefreshCw, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { OficinaAgente, OficinaPrioridad, InformeLunes } from "@/lib/oficina";
import { AGENTES, ORDEN, PRIORIDADES } from "./agentes";
import ChatOficina from "./ChatOficina";

function TarjetaAgente({
  agente,
  destacado = false,
}: {
  agente: OficinaAgente;
  destacado?: boolean;
}) {
  const config = AGENTES[agente.rol] ?? AGENTES.CEO;
  const prioridad =
    PRIORIDADES[agente.prioridad as OficinaPrioridad] ?? PRIORIDADES.media;
  const Icono = config.icon;
  const IconoPrioridad = prioridad.icon;

  return (
    <article
      className={`relative overflow-hidden rounded-2xl border p-6 shadow-[0_18px_45px_-30px_rgba(15,23,42,0.55)] ${prioridad.card} ${
        destacado ? "lg:col-span-3" : ""
      }`}
    >
      <span
        className={`absolute inset-x-0 top-0 h-1 ${prioridad.bar}`}
        aria-hidden="true"
      />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span
            className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br ${config.accent} text-white shadow-lg`}
          >
            <Icono className="h-6 w-6" aria-hidden="true" />
          </span>
          <div>
            <p className="text-[0.7rem] font-bold uppercase tracking-[0.18em] text-muted">
              {agente.rol}
            </p>
            <h2 className="text-lg font-bold text-ink">{config.area}</h2>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ring-1 ${prioridad.badge}`}
        >
          <IconoPrioridad className="h-3.5 w-3.5" aria-hidden="true" />
          {prioridad.etiqueta}
        </span>
      </div>

      <p
        className={`mt-5 whitespace-pre-line leading-relaxed text-slate-700 ${
          destacado ? "text-base md:text-lg" : "text-sm"
        }`}
      >
        {agente.mensaje}
      </p>

      {destacado ? (
        <p className="mt-4 text-xs text-muted">{config.descripcion}</p>
      ) : null}
    </article>
  );
}

function TarjetaEsqueleto({ destacado = false }: { destacado?: boolean }) {
  return (
    <div
      className={`animate-pulse rounded-2xl border border-line bg-white p-6 ${
        destacado ? "lg:col-span-3" : ""
      }`}
    >
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="h-12 w-12 rounded-2xl bg-gray-200" />
          <div className="space-y-2">
            <div className="h-3 w-16 rounded bg-gray-200" />
            <div className="h-4 w-40 rounded bg-gray-200" />
          </div>
        </div>
        <div className="h-6 w-24 rounded-full bg-gray-200" />
      </div>
      <div className="mt-5 space-y-2">
        <div className="h-3 w-full rounded bg-gray-200" />
        <div className="h-3 w-11/12 rounded bg-gray-200" />
        <div className="h-3 w-9/12 rounded bg-gray-200" />
      </div>
    </div>
  );
}

function formatCup(value: number | null | undefined) {
  const n = Number(value ?? 0);
  return n.toLocaleString("es-CU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function InformeSemanalLunes({ informe }: { informe: InformeLunes | null }) {
  if (!informe) return null;
  const meta = informe.meta || {};
  const ceo = informe.ceo || {};
  const coo = informe.coo || {};
  const cfo = informe.cfo || {};
  const cmo = informe.cmo || {};
  return (
    <section className="mb-6 rounded-2xl border border-line bg-white p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-bold text-ink">Informe semanal (lunes)</h2>
          <p className="text-xs text-muted">
            Semana {meta.semana_desde || "—"} a {meta.semana_hasta || "—"} · referencia {meta.lunes_referencia || "—"}
          </p>
        </div>
        {informe.error_envio ? (
          <span className="rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-700 ring-1 ring-amber-200">
            Generado (correo no enviado)
          </span>
        ) : (
          <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-200">
            Listo
          </span>
        )}
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-line bg-slate-50 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">CEO</p>
          <p className="mt-1 text-sm text-ink">Ingresos: <strong>${formatCup(ceo.ingresos_registrados as number)}</strong></p>
          <p className="text-sm text-ink">Gastos: <strong>${formatCup(ceo.gastos_reales as number)}</strong></p>
          <p className="text-sm text-ink">Margen: <strong>{ceo.margen_pct == null ? "—" : `${Number(ceo.margen_pct).toFixed(2)}%`}</strong></p>
        </div>
        <div className="rounded-xl border border-line bg-slate-50 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">COO</p>
          <p className="mt-1 text-sm text-ink">Atascados &gt;5 días: <strong>{coo.pedidos_atascados?.cantidad ?? 0}</strong></p>
          <p className="text-sm text-ink">Entregas retrasadas: <strong>{coo.entregas_retrasadas?.cantidad ?? 0}</strong></p>
        </div>
        <div className="rounded-xl border border-line bg-slate-50 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">CFO</p>
          <p className="mt-1 text-sm text-ink">Flujo semanal: <strong>${formatCup(cfo.flujo_caja_semanal?.flujo_neto)}</strong></p>
          <p className="text-sm text-ink">Deuda proveedores: <strong>${formatCup(cfo.deuda_proveedores)}</strong></p>
          <p className="text-sm text-ink">Caja disponible: <strong>${formatCup(cfo.caja_disponible)}</strong></p>
        </div>
        <div className="rounded-xl border border-line bg-slate-50 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">CMO</p>
          <p className="mt-1 text-sm text-ink">Leads nuevos (semana): <strong>{cmo.clientes_nuevos?.cantidad ?? 0}</strong></p>
          <p className="text-sm text-ink">Clientes recurrentes: <strong>{cmo.clientes_recurrentes?.cantidad ?? 0}</strong></p>
        </div>
      </div>
    </section>
  );
}

export default function OficinaVirtual() {
  const [agentes, setAgentes] = useState<OficinaAgente[]>([]);
  const [informeLunes, setInformeLunes] = useState<InformeLunes | null>(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actualizado, setActualizado] = useState<string | null>(null);
  const cargaInicial = useRef(false);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);

    try {
      const [briefingRes, informeRes] = await Promise.allSettled([
        apiFetch<OficinaAgente[]>("oficina/briefing/"),
        apiFetch<InformeLunes>("oficina/informe-lunes/"),
      ]);

      if (briefingRes.status === "fulfilled") {
        const lista = Array.isArray(briefingRes.value) ? briefingRes.value : [];
        setAgentes(
          [...lista].sort(
            (a, b) => ORDEN.indexOf(a.rol) - ORDEN.indexOf(b.rol),
          ),
        );
      } else {
        const e = briefingRes.reason;
        setError(
          e instanceof Error ? e.message : "No se pudo generar el briefing ejecutivo.",
        );
      }

      if (informeRes.status === "fulfilled") {
        setInformeLunes(informeRes.value ?? null);
      }

      setActualizado(
        new Intl.DateTimeFormat("es-CU", {
          hour: "2-digit",
          minute: "2-digit",
        }).format(new Date()),
      );
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "No se pudo generar el briefing ejecutivo.",
      );
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    if (cargaInicial.current) {
      return;
    }
    cargaInicial.current = true;
    void cargar();
  }, [cargar]);

  const mostrarEsqueletos = cargando && agentes.length === 0;

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-brand to-brand-dark text-white shadow-lg">
              <Sparkles className="h-6 w-6" aria-hidden="true" />
            </span>
            <h1 className="text-2xl font-bold text-ink md:text-3xl">
              Oficina Virtual
            </h1>
          </div>
          <p className="mt-3 max-w-2xl text-sm text-muted">
            Tus cuatro directores de IA analizan los datos del ERP y te
            entregan un briefing ejecutivo con alertas y recomendaciones
            personalizadas.
          </p>
        </div>

        <div className="flex items-center gap-3">
          {actualizado ? (
            <span className="text-xs text-muted">
              Actualizado {actualizado}
            </span>
          ) : null}
          <button
            type="button"
            onClick={() => void cargar()}
            disabled={cargando}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-brand-dark px-4 py-2.5 text-sm font-semibold text-white shadow-md transition hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-70"
          >
            <RefreshCw
              className={`h-4 w-4 ${cargando ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {cargando ? "Analizando..." : "Actualizar Briefing"}
          </button>
        </div>
      </div>

      <InformeSemanalLunes informe={informeLunes} />

      {error ? (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <strong>No se pudo actualizar el briefing.</strong>
            <div>{error}</div>
          </div>
        </div>
      ) : null}

      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        {mostrarEsqueletos ? (
          <>
            <TarjetaEsqueleto destacado />
            <TarjetaEsqueleto />
            <TarjetaEsqueleto />
            <TarjetaEsqueleto />
          </>
        ) : (
          agentes.map((agente) => (
            <TarjetaAgente
              key={agente.rol}
              agente={agente}
              destacado={agente.rol === "CEO"}
            />
          ))
        )}
      </div>

      {!cargando && !error && agentes.length === 0 ? (
        <p className="mt-6 rounded-xl border border-line bg-white px-4 py-6 text-center text-sm text-muted">
          No hay briefings disponibles. Pulsa «Actualizar Briefing» para
          intentarlo de nuevo.
        </p>
      ) : null}

      <ChatOficina />
    </div>
  );
}
