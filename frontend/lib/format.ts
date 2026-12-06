import type { DashboardMeta } from "./dashboard";

const numberFormat = new Intl.NumberFormat("es-CU", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const integerFormat = new Intl.NumberFormat("es-CU", {
  maximumFractionDigits: 0,
});

const usdFormat = new Intl.NumberFormat("es-CU", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 1,
});

export function money(value: number | string | null | undefined, currency?: string): string {
  const number = Number(value ?? 0);
  if (currency === "USD") {
    return `${usdFormat.format(number)} USD`;
  }
  return `$${numberFormat.format(number)}`;
}

export function number(value: number | string | null | undefined): string {
  return numberFormat.format(Number(value ?? 0));
}

export function integer(value: number | string | null | undefined): string {
  return integerFormat.format(Number(value ?? 0));
}

export function formatDate(value: string | null | undefined): string {
  if (!value) {
    return "";
  }

  const parts = String(value).slice(0, 10).split("-");
  return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : value;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return "";
  }

  const text = String(value);
  const date = formatDate(text);
  const time = text.split("T")[1]?.slice(0, 5);

  return time ? `${date} ${time}` : date;
}

export function periodLabel(meta?: DashboardMeta): string {
  const desde = formatDate(meta?.desde);
  const hasta = formatDate(meta?.hasta);

  if (meta?.modo === "global") {
    return "Todo el historial";
  }

  if (meta?.modo === "anual" && meta.desde && hasta) {
    return `Año ${meta.desde.slice(0, 4)} hasta ${hasta}`;
  }

  if (meta?.modo === "mensual" && desde && hasta) {
    return `Mes actual: ${desde} al ${hasta}`;
  }

  if (meta?.modo === "semanal" && desde && hasta) {
    return `Semana actual: ${desde} al ${hasta}`;
  }

  if (desde && hasta) {
    return `Del ${desde} al ${hasta}`;
  }

  if (desde) {
    return `Desde ${desde}`;
  }

  if (hasta) {
    return `Hasta ${hasta}`;
  }

  return "Todo el historial";
}
