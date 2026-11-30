import { AlertTriangle, CalendarClock, CheckCircle2, Info, TrendingDown, Wallet } from "lucide-react";
import { KpiCard, SectionCard, tableClass, tableRowClass, tableWrapClass, tdClass, thClass } from "./ui";
import type { DashboardFlujoCajaProyectado, SemanaFlujoCaja } from "@/lib/dashboard";
import { formatDate, money } from "@/lib/format";

type ClaveMonto =
  | "anticipos_cup"
  | "liquidaciones_cup"
  | "materiales_cup"
  | "proveedores_cup"
  | "gastos_fijos_cup"
  | "sueldo_dueno_cup"
  | "entradas_cup"
  | "salidas_cup"
  | "flujo_neto_cup"
  | "saldo_acumulado_cup";

function valor(semana: SemanaFlujoCaja, clave: ClaveMonto): number {
  return Number(semana[clave] ?? 0);
}

function Celda({
  semana,
  clave,
  resaltarNegativo = false,
  negrita = false,
}: {
  semana: SemanaFlujoCaja;
  clave: ClaveMonto;
  resaltarNegativo?: boolean;
  negrita?: boolean;
}) {
  const monto = valor(semana, clave);
  const negativo = resaltarNegativo && monto < 0;

  return (
    <td
      className={`${tdClass} text-right ${
        negativo
          ? "bg-red-50 font-bold text-red-600"
          : negrita
            ? "font-bold text-ink"
            : ""
      }`}
    >
      {money(monto)}
    </td>
  );
}

export default function FlujoCajaProyectadoTab({
  data,
}: {
  data: DashboardFlujoCajaProyectado;
}) {
  const { kpis, semanas, meta } = data;
  const riesgo = Boolean(kpis?.riesgo_liquidez);

  return (
    <>
      <div
        className={`mb-4 flex items-start gap-3 rounded-lg border px-4 py-3 text-sm ${
          riesgo
            ? "border-red-200 bg-red-50 text-red-800"
            : "border-emerald-200 bg-emerald-50 text-emerald-800"
        }`}
        role={riesgo ? "alert" : undefined}
      >
        {riesgo ? (
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        ) : (
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        )}
        <div>
          <strong>{riesgo ? "Riesgo de liquidez" : "Sin riesgo de liquidez"}</strong>
          <div className="mt-1">
            {riesgo
              ? `El saldo acumulado cae por debajo de 0 en ${kpis.semana_riesgo ?? "alguna semana"}. Saldo mínimo proyectado: ${money(kpis.saldo_minimo_cup)}.`
              : `El saldo acumulado se mantiene por encima de 0 durante las próximas 4 semanas. Saldo mínimo proyectado: ${money(kpis.saldo_minimo_cup)}.`}
          </div>
        </div>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-3 md:gap-3">
        <KpiCard
          label="Saldo inicial"
          value={money(kpis?.saldo_inicial_cup ?? 0)}
          sub={meta?.origen_saldo_inicial === "arqueo" ? "Último arqueo de caja" : "Saldo del sistema"}
          tone="violet"
          valueClassName="text-violet-600"
        />
        <KpiCard
          label="Entradas en 4 semanas"
          value={money(kpis?.entradas_4_semanas_cup ?? 0)}
          sub="Anticipos + liquidaciones"
          tone="emerald"
          valueClassName="text-emerald-600"
        />
        <KpiCard
          label="Salidas en 4 semanas"
          value={money(kpis?.salidas_4_semanas_cup ?? 0)}
          sub="Materiales, proveedores, gastos y sueldo"
          tone="red"
          valueClassName="text-red-500"
        />
        <KpiCard
          label="Flujo neto"
          value={money(kpis?.flujo_neto_4_semanas_cup ?? 0)}
          sub="Entradas - salidas"
          tone={(kpis?.flujo_neto_4_semanas_cup ?? 0) >= 0 ? "blue" : "red"}
          valueClassName={(kpis?.flujo_neto_4_semanas_cup ?? 0) >= 0 ? "text-brand" : "text-red-500"}
        />
        <KpiCard
          label="Saldo final"
          value={money(kpis?.saldo_final_cup ?? 0)}
          sub="Saldo inicial + flujo neto"
          tone={(kpis?.saldo_final_cup ?? 0) >= 0 ? "emerald" : "red"}
          valueClassName={(kpis?.saldo_final_cup ?? 0) >= 0 ? "text-emerald-600" : "text-red-500"}
        />
        <KpiCard
          label="Saldo mínimo"
          value={money(kpis?.saldo_minimo_cup ?? 0)}
          sub="Peor saldo acumulado del periodo"
          tone={(kpis?.saldo_minimo_cup ?? 0) >= 0 ? "cyan" : "red"}
          valueClassName={(kpis?.saldo_minimo_cup ?? 0) >= 0 ? "text-cyan-600" : "text-red-500"}
        />
      </div>

      <SectionCard
        title="Flujo de caja proyectado a 4 semanas"
        icon={<CalendarClock className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead>
              <tr>
                <th className={`${thClass} min-w-[190px]`}>Concepto</th>
                {semanas.map((semana) => (
                  <th key={semana.numero} className={`${thClass} text-right`}>
                    <div>{semana.semana}</div>
                    <div className="mt-0.5 text-[0.62rem] font-normal normal-case tracking-normal">
                      {formatDate(semana.desde)} – {formatDate(semana.hasta)}
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr className="bg-emerald-50">
                <td colSpan={5} className={`${tdClass} font-bold uppercase tracking-wide text-emerald-800`}>
                  Entradas
                </td>
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Anticipos de pedidos nuevos</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="anticipos_cup" />
                ))}
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Liquidaciones de pedidos en taller</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="liquidaciones_cup" />
                ))}
              </tr>
              <tr className="bg-emerald-50/70">
                <td className={`${tdClass} font-bold text-emerald-800`}>Total entradas</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="entradas_cup" negrita />
                ))}
              </tr>
              <tr className="bg-red-50">
                <td colSpan={5} className={`${tdClass} font-bold uppercase tracking-wide text-red-800`}>
                  Salidas
                </td>
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Compras de materiales</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="materiales_cup" />
                ))}
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Pagos a proveedores</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="proveedores_cup" />
                ))}
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Gastos operativos fijos</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="gastos_fijos_cup" />
                ))}
              </tr>
              <tr className={tableRowClass}>
                <td className={tdClass}>Sueldo del dueño</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="sueldo_dueno_cup" />
                ))}
              </tr>
              <tr className="bg-red-50/70">
                <td className={`${tdClass} font-bold text-red-800`}>Total salidas</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="salidas_cup" negrita />
                ))}
              </tr>
              <tr className="border-t-2 border-line bg-app">
                <td className={`${tdClass} font-bold text-ink`}>Flujo neto</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="flujo_neto_cup" resaltarNegativo negrita />
                ))}
              </tr>
              <tr className="border-t-2 border-line bg-app">
                <td className={`${tdClass} font-bold text-ink`}>Saldo acumulado</td>
                {semanas.map((semana) => (
                  <Celda key={semana.numero} semana={semana} clave="saldo_acumulado_cup" resaltarNegativo negrita />
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </SectionCard>

      <div className="mb-4 grid gap-2 md:grid-cols-4 md:gap-3">
        <KpiCard
          label="Materiales"
          value={money(kpis?.materiales_4_semanas_cup ?? 0)}
          sub="Costo de producción pagado en Semana 1"
          tone="amber"
          valueClassName="text-amber-600"
        />
        <KpiCard
          label="Proveedores"
          value={money(kpis?.proveedores_4_semanas_cup ?? 0)}
          sub="Portada, encuadernado y cantos"
          tone="blue"
          valueClassName="text-brand"
        />
        <KpiCard
          label="Gastos fijos"
          value={money(kpis?.gastos_fijos_4_semanas_cup ?? 0)}
          sub="Gasto mensual dividido entre 4"
          tone="orange"
          valueClassName="text-orange-600"
        />
        <KpiCard
          label="Sueldo del dueño"
          value={money(kpis?.sueldo_dueno_4_semanas_cup ?? 0)}
          sub="Monto semanal proyectado"
          tone="pink"
          valueClassName="text-pink-600"
        />
      </div>

      <SectionCard
        title="Supuestos de la proyección"
        icon={<Info className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <ul className="grid gap-2 text-[0.82rem] leading-relaxed text-slate-700 md:grid-cols-2">
          <li className="rounded-lg border border-line bg-app px-3 py-2">{meta?.metodo_anticipos}</li>
          <li className="rounded-lg border border-line bg-app px-3 py-2">{meta?.metodo_liquidaciones}</li>
          <li className="rounded-lg border border-line bg-app px-3 py-2">{meta?.metodo_materiales}</li>
          <li className="rounded-lg border border-line bg-app px-3 py-2">{meta?.metodo_proveedores}</li>
          <li className="rounded-lg border border-line bg-app px-3 py-2">
            Gastos fijos: {money(meta?.gasto_fijo_semanal_cup ?? 0)} semanales · origen: {meta?.origen_gastos_fijos ?? "—"}
          </li>
          <li className="rounded-lg border border-line bg-app px-3 py-2">
            Sueldo del dueño: {money(meta?.sueldo_dueno_semanal_cup ?? 0)} semanales · origen: {meta?.origen_sueldo_dueno ?? "—"}
          </li>
        </ul>
      </SectionCard>

      <div className="flex items-center gap-2 text-[0.75rem] text-muted">
        <Wallet className="h-4 w-4" aria-hidden="true" />
        Las semanas se cuentan desde hoy; el saldo inicial sale de la liquidez real disponible.
      </div>
      <div className="mt-1 flex items-center gap-2 text-[0.75rem] text-muted">
        <TrendingDown className="h-4 w-4" aria-hidden="true" />
        Un saldo acumulado negativo se marca en rojo y activa el aviso de riesgo de liquidez.
      </div>
    </>
  );
}
