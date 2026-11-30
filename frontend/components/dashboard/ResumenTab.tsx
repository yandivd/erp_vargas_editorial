"use client";

import { useState } from "react";
import { BarChart3, MapPin } from "lucide-react";
import type { DashboardResumen } from "@/lib/dashboard";
import GastoCajaVsGastoLibrosCard from "./GastoCajaVsGastoLibrosCard";
import RecomendacionesFinancierasCard from "./RecomendacionesFinancierasCard";
import { PedidosCreadosPorMesChart, VentasMensualesChart } from "./charts";
import MapaClientesDynamic from "./MapaClientesDynamic";
import { ProjectedMoneyCard, SectionCard } from "./ui";

export default function ResumenTab({ data }: { data: DashboardResumen }) {
  const [compararAnios, setCompararAnios] = useState(false);

  return (
    <>
      <ProjectedMoneyCard valor={data.kpis.dinero_proyectado} />

      <RecomendacionesFinancierasCard data={data.recomendaciones} />

      <SectionCard
        title="Ventas y clientes por ubicación"
        icon={<BarChart3 className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-line bg-app p-3">
            <h5 className="mb-3 text-sm font-bold text-ink">Ingresos reconocidos por mes</h5>
            <div className="h-[320px]">
              <VentasMensualesChart data={data.ventas_mensuales} />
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
        title="Pedidos creados por mes"
        icon={<BarChart3 className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="mb-2 flex justify-end">
          <button
            type="button"
            onClick={() => setCompararAnios((actual) => !actual)}
            aria-pressed={compararAnios}
            className="cursor-pointer rounded-full border border-line bg-app px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-brand hover:text-brand"
          >
            {compararAnios
              ? "Ocultar años anteriores"
              : "Comparar años anteriores"}
          </button>
        </div>
        <div className="h-[320px]">
          <PedidosCreadosPorMesChart
            data={data.pedidos_creados_por_mes}
            anios={data.pedidos_creados_anios}
            compararAnteriores={compararAnios}
          />
        </div>
      </SectionCard>

      <GastoCajaVsGastoLibrosCard data={data.gasto_caja_vs_gasto_libros} />
    </>
  );
}
