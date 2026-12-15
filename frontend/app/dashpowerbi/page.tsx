"use client";

import dynamic from "next/dynamic";
import { AlertTriangle, BarChart3 } from "lucide-react";
import { useEffect, useState } from "react";
import Skeleton from "@/components/ui/Skeleton";
import { apiFetch } from "@/lib/api";
import type { DashboardControlFinanciero } from "@/lib/dashboard";

const ControlFinancieroTab = dynamic(
  () => import("@/components/dashboard/ControlFinancieroTab"),
  { ssr: false, loading: () => <Loading /> },
);

function Loading() {
  return (
    <div role="status" aria-label="Cargando control financiero">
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

export default function DashPowerBIPage() {
  const [data, setData] = useState<DashboardControlFinanciero | null>(null);
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let activo = true;
    apiFetch<DashboardControlFinanciero>("dashboard/control-financiero/?modo=anual")
      .then((valor) => {
        if (activo) setData(valor);
      })
      .catch((e: unknown) => {
        if (activo) setError(e instanceof Error ? e.message : "No se pudo cargar el control financiero.");
      })
      .finally(() => {
        if (activo) setCargando(false);
      });
    return () => {
      activo = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-7xl">
      <div className="mb-6">
        <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-ink">
          <BarChart3 className="h-7 w-7 text-brand" aria-hidden="true" />
          DashPowerBI
        </h1>
        <p className="mt-1 text-sm text-muted">
          Control financiero: liquidez y rentabilidad (devengado).
        </p>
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
      ) : (
        <ControlFinancieroTab data={data} />
      )}
    </div>
  );
}
