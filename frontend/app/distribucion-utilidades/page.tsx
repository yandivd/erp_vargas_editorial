"use client";

import dynamic from "next/dynamic";
import { AlertTriangle, HandCoins } from "lucide-react";
import { useEffect, useState } from "react";
import Skeleton from "@/components/ui/Skeleton";
import { apiFetch } from "@/lib/api";
import type { DashboardDistribucionUtilidades } from "@/lib/dashboard";

const DistribucionUtilidadesTab = dynamic(
  () => import("@/components/dashboard/DistribucionUtilidadesTab"),
  {
    ssr: false,
    loading: () => <DistribucionUtilidadesSkeleton />,
  },
);

function DistribucionUtilidadesSkeleton() {
  return (
    <div role="status" aria-label="Cargando distribución de utilidades">
      <div className="mb-4 grid gap-3 md:grid-cols-3">
        {Array.from({ length: 3 }, (_, index) => (
          <div key={index} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-28" />
            <Skeleton className="mb-3 h-7 w-32" />
            <Skeleton className="h-3 w-40" />
          </div>
        ))}
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-36" />
            <Skeleton className="h-6 w-28" />
          </div>
        ))}
      </div>
    </div>
  );
}

export default function DistribucionUtilidadesPage() {
  const [data, setData] = useState<DashboardDistribucionUtilidades | null>(null);
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let activo = true;

    apiFetch<DashboardDistribucionUtilidades>(
      "dashboard/distribucion-utilidades/?modo=global",
    )
      .then((valor) => {
        if (activo) setData(valor);
      })
      .catch((e: unknown) => {
        if (activo) {
          setError(
            e instanceof Error
              ? e.message
              : "No se pudieron cargar las utilidades.",
          );
        }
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
          <HandCoins className="h-7 w-7 text-brand" aria-hidden="true" />
          Distribución de Utilidades
        </h1>
        <p className="mt-1 text-sm text-muted">
          Utilidad retirable, participación de dueños e historial de retiros.
        </p>
      </div>
      {cargando ? (
        <DistribucionUtilidadesSkeleton />
      ) : error || !data ? (
        <div className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <strong>No se pudo cargar la distribución de utilidades.</strong>
            <div>{error}</div>
          </div>
        </div>
      ) : (
        <DistribucionUtilidadesTab data={data} />
      )}
    </div>
  );
}
