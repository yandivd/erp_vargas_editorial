import { BarChart3, MapPin } from "lucide-react";
import type { DashboardResumen } from "@/lib/dashboard";
import GastoCajaVsGastoLibrosCard from "./GastoCajaVsGastoLibrosCard";
import { VentasMensualesChart } from "./charts";
import MapaClientesDynamic from "./MapaClientesDynamic";
import { ProjectedMoneyCard, SectionCard } from "./ui";

export default function ResumenTab({ data }: { data: DashboardResumen }) {
  return (
    <>
      <ProjectedMoneyCard valor={data.kpis.dinero_proyectado} />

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

      <GastoCajaVsGastoLibrosCard data={data.gasto_caja_vs_gasto_libros} />
    </>
  );
}
