import DashboardTabsClient from "@/components/dashboard/DashboardTabsClient";
import { isDashboardTab, type DashboardPeriodMode } from "@/lib/dashboard";
import { rangoPeriodoActual } from "@/lib/periodo";

export const dynamic = "force-dynamic";

type PageProps = {
  searchParams: Promise<{
    tab?: string;
    desde?: string;
    hasta?: string;
    modo?: string;
  }>;
};

function resolverPeriodo(params: {
  desde?: string;
  hasta?: string;
  modo?: string;
}): { desde: string; hasta: string; modo: DashboardPeriodMode } {
  if (params.modo === "global") {
    return { desde: "", hasta: "", modo: "global" };
  }

  if (
    params.modo === "anual" ||
    params.modo === "mensual" ||
    params.modo === "semanal"
  ) {
    return {
      ...rangoPeriodoActual(params.modo),
      modo: params.modo,
    };
  }

  if (params.modo === "personalizado" || params.desde || params.hasta) {
    let desde = params.desde ?? "";
    let hasta = params.hasta ?? "";
    if (desde && !hasta) {
      hasta = desde;
    } else if (hasta && !desde) {
      desde = hasta;
    }
    return { desde, hasta, modo: "personalizado" };
  }

  return { ...rangoPeriodoActual("anual"), modo: "anual" };
}

export default async function DashboardPage({ searchParams }: PageProps) {
  const params = await searchParams;
  const tab = isDashboardTab(params.tab) ? params.tab : "resumen";
  const { desde, hasta, modo } = resolverPeriodo(params);

  return (
    <DashboardTabsClient
      tab={tab}
      desde={desde}
      hasta={hasta}
      modo={modo}
      meta={{
        desde,
        hasta,
        modo,
        corte_financiero: "2026-08-02",
        referencia_corte: 487,
      }}
    />
  );
}
