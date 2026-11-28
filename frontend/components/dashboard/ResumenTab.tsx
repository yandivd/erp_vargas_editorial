import type { DashboardResumen } from "@/lib/dashboard";
import { ProjectedMoneyCard } from "./ui";

export default function ResumenTab({ data }: { data: DashboardResumen }) {
  return <ProjectedMoneyCard valor={data.kpis.dinero_proyectado} />;
}
