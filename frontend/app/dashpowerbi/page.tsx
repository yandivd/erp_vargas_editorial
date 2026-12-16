"use client";

import dynamic from "next/dynamic";
import { AlertTriangle, BarChart3 } from "lucide-react";
import { useEffect, useState } from "react";
import Skeleton from "@/components/ui/Skeleton";
import { apiFetch } from "@/lib/api";
import type { DashboardControlFinanciero } from "@/lib/dashboard";
import type { DashboardControlOperativo } from "@/components/dashboard/ControlOperativoTab";

const ControlFinancieroTab = dynamic(() => import("@/components/dashboard/ControlFinancieroTab"), { ssr: false, loading: () => <Loading /> });
const ControlOperativoTab = dynamic(() => import("@/components/dashboard/ControlOperativoTab"), { ssr: false, loading: () => <Loading /> });

function Loading() {
  return (
    <div role="status" aria-label="Cargando">
      <div className="mb-4 grid gap-3 md:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-28" />
            <Skeleton className="mb-3 h-7 w-32" />
            <Skeleton className="h-3 w-40" />
          </div>
        ))}
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {Array.from({ length: 2 }, (_, i) => (
          <div key={i} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-36" />
            <Skeleton className="h-40 w-full" />
          </div>
        ))}
      </div>
    </div>
  );
}

type Tab = "control_financiero" | "control_operativo";

export default function DashPowerBIPage() {
  const [tab, setTab] = useState<Tab>("control_financiero");
  const [fin, setFin] = useState<DashboardControlFinanciero | null>(null);
  const [op, setOp] = useState<DashboardControlOperativo | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let activo = true;
    const endpoint = tab === "control_financiero" ? "dashboard/control-financiero/?modo=anual" : "dashboard/control-operativo/?modo=anual";
    apiFetch<DashboardControlFinanciero | DashboardControlOperativo>(endpoint)
      .then((valor) => {
        if (!activo) return;
        if (tab === "control_financiero") setFin(valor as DashboardControlFinanciero);
        else setOp(valor as DashboardControlOperativo);
      })
      .catch((e: unknown) => {
        if (activo) setError(e instanceof Error ? e.message : "No se pudo cargar el dashboard.");
      });
    return () => { activo = false; };
  }, [tab]);

  const data = tab === "control_financiero" ? fin : op;
  const cargando = !data && !error;

  return (
    <div className="mx-auto max-w-7xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-ink">
            <BarChart3 className="h-7 w-7 text-brand" aria-hidden="true" />
            DashPowerBI
          </h1>
          <p className="mt-1 text-sm text-muted">Dashboard ejecutivo: Control Financiero y Control Operativo.</p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => { setError(""); setTab("control_financiero"); }} className={`rounded-lg px-3 py-2 text-sm font-medium ${tab === "control_financiero" ? "bg-brand text-white" : "border border-black/[0.08] bg-white text-muted hover:text-ink"}`}>
            Control Financiero
          </button>
          <button type="button" onClick={() => { setError(""); setTab("control_operativo"); }} className={`rounded-lg px-3 py-2 text-sm font-medium ${tab === "control_operativo" ? "bg-brand text-white" : "border border-black/[0.08] bg-white text-muted hover:text-ink"}`}>
            Control Operativo
          </button>
        </div>
      </div>

      {cargando ? (
        <Loading />
      ) : error || !data ? (
        <div className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <strong>No se pudo cargar DashPowerBI.</strong>
            <div>{error}</div>
          </div>
        </div>
      ) : tab === "control_financiero" ? (
        <ControlFinancieroTab data={data as DashboardControlFinanciero} />
      ) : (
        <ControlOperativoTab data={data as DashboardControlOperativo} />
      )}
    </div>
  );
}
