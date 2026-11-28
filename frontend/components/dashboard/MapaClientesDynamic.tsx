"use client";

import dynamic from "next/dynamic";

const MapaClientes = dynamic(() => import("./MapaClientes"), {
  ssr: false,
  loading: () => (
    <div className="flex h-[320px] items-center justify-center rounded-lg border border-line bg-app text-sm text-muted">
      Cargando mapa…
    </div>
  ),
});

export default function MapaClientesDynamic({
  compact = false,
}: {
  compact?: boolean;
}) {
  return <MapaClientes compact={compact} />;
}
