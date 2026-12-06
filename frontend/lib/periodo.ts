export type PeriodoRapido = "anual" | "mensual" | "semanal";

export function fechaHoyHavana(): string {
  const partes = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Havana",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const valor = (tipo: string) =>
    partes.find((parte) => parte.type === tipo)?.value ?? "";
  return `${valor("year")}-${valor("month")}-${valor("day")}`;
}

function lunesDeLaSemana(fecha: string): string {
  const base = new Date(`${fecha}T00:00:00Z`);
  const desplazamiento = (base.getUTCDay() + 6) % 7;
  base.setUTCDate(base.getUTCDate() - desplazamiento);
  return base.toISOString().slice(0, 10);
}

export function rangoPeriodoActual(modo: PeriodoRapido): {
  desde: string;
  hasta: string;
} {
  const hoy = fechaHoyHavana();
  if (modo === "anual") {
    return { desde: `${hoy.slice(0, 4)}-01-01`, hasta: hoy };
  }
  if (modo === "mensual") {
    return { desde: `${hoy.slice(0, 7)}-01`, hasta: hoy };
  }
  return { desde: lunesDeLaSemana(hoy), hasta: hoy };
}
