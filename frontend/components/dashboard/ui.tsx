import Link from "next/link";
import { Sparkles, Target } from "lucide-react";
import type { ReactNode } from "react";
import { money } from "@/lib/format";

const kpiTones = {
  emerald: "#10b981",
  red: "#ef4444",
  blue: "#3b82f6",
  amber: "#f59e0b",
  violet: "#8b5cf6",
  cyan: "#06b6d4",
  pink: "#ec4899",
  orange: "#f97316",
  neutral: "#cbd5e1",
} as const;

export type KpiTone = keyof typeof kpiTones;

export function KpiCard({
  label,
  value,
  sub,
  tone = "neutral",
  valueClassName = "",
  href,
  onClick,
  footer,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: KpiTone;
  valueClassName?: string;
  href?: string;
  onClick?: () => void;
  footer?: ReactNode;
}) {
  const className =
    "relative block h-full overflow-hidden rounded-xl border border-line border-t-4 bg-white p-5 transition-all duration-300 hover:-translate-y-[3px] hover:shadow-[0_10px_15px_-3px_rgba(0,0,0,0.05)]";
  const style = { borderTopColor: kpiTones[tone] };
  const content = (
    <>
      <div className="mb-2 text-[0.7rem] font-bold uppercase tracking-[1px] text-muted">
        {label}
      </div>
      <div
        className={`text-[1.3rem] font-extrabold leading-none text-ink md:text-[1.6rem] ${valueClassName}`}
      >
        {value}
      </div>
      {sub ? <div className="mt-2 text-[0.72rem] text-muted">{sub}</div> : null}
      {footer ? <div className="mt-3">{footer}</div> : null}
    </>
  );

  if (href) {
    return (
      <Link href={href} className={className} style={style}>
        {content}
      </Link>
    );
  }

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        className={`${className} cursor-pointer text-left`}
        style={style}
      >
        {content}
      </button>
    );
  }

  return (
    <div className={className} style={style}>
      {content}
    </div>
  );
}

const META_DINERO_PROYECTADO = 1_000_000;

export function ProjectedMoneyCard({
  valor,
}: {
  valor: number;
}) {
  const positivo = (valor ?? 0) >= 0;
  const progreso = Math.min(100, Math.max(0, ((valor ?? 0) / META_DINERO_PROYECTADO) * 100));
  const restante = Math.max(0, META_DINERO_PROYECTADO - (valor ?? 0));

  return (
    <section className="relative mb-4 overflow-hidden rounded-2xl border border-brand-dark/30 bg-gradient-to-br from-brand-dark via-[#16357a] to-brand p-5 text-white shadow-[0_16px_30px_-12px_rgba(30,58,138,0.55)] md:p-6">
      <div className="pointer-events-none absolute -right-20 -top-24 h-56 w-56 rounded-full bg-white/10 blur-2xl" />
      <div className="pointer-events-none absolute -bottom-24 left-1/3 h-48 w-48 rounded-full bg-cyan-300/10 blur-3xl" />
      <div className="relative grid gap-5 md:grid-cols-[1.2fr_1fr] md:items-center">
        <div>
          <div className="flex items-center gap-2 text-[0.7rem] font-bold uppercase tracking-[1.6px] text-blue-100">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            Escenario sin nuevos pedidos
          </div>
          <div className="mt-1 text-[1rem] font-bold text-white/90">Dinero proyectado</div>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <div
              className={`text-[2.2rem] font-black leading-none tracking-tight md:text-[3rem] ${
                positivo ? "text-white" : "text-red-100"
              }`}
            >
              {money(valor)}
            </div>
            <span className="mb-1 rounded-full border border-white/25 bg-white/10 px-2.5 py-1 text-[0.62rem] font-bold uppercase tracking-wide">
              {positivo ? "Favorable" : "En déficit"}
            </span>
          </div>
          <p className="mt-3 max-w-xl text-[0.78rem] leading-relaxed text-blue-100/80">
            Efectivo que quedaría si no tomaras más pedidos: cobras lo pendiente y pagas los
            servicios ya debidos y los que vendrán.
          </p>
        </div>
        <div className="rounded-xl border border-white/20 bg-white/10 p-4 backdrop-blur-sm">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-[0.68rem] font-bold uppercase tracking-wide text-blue-100">
              <Target className="h-4 w-4" aria-hidden="true" />
              Meta
            </div>
            <div className="text-[0.85rem] font-extrabold text-white">
              {money(META_DINERO_PROYECTADO)}
            </div>
          </div>
          <div className="mt-4 flex h-3.5 overflow-hidden rounded-full bg-white/15">
            <div
              className="bg-gradient-to-r from-sky-300 via-cyan-200 to-emerald-300 transition-[width] duration-700"
              style={{ width: `${progreso}%` }}
            />
          </div>
          <div className="mt-2 flex items-center justify-between text-[0.68rem] text-blue-100/80">
            <span>{progreso.toFixed(1)}% completado</span>
            <span>{restante > 0 ? `Faltan ${money(restante)}` : "Meta alcanzada"}</span>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/15 pt-3">
            <span className="text-[0.68rem] font-bold uppercase tracking-wide text-blue-100">
              Progreso de tu dinero proyectado
            </span>
            <span className="text-[1.05rem] font-black text-white">
              {progreso.toFixed(1)}%
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}

export function SectionCard({
  title,
  icon,
  children,
  className = "",
}: {
  title: string;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`mb-4 rounded-xl border border-line bg-white p-4 shadow-[0_4px_6px_-1px_rgba(0,0,0,0.02)] md:p-6 ${className}`}
    >
      <h4 className="mb-5 flex items-center gap-2.5 text-[1.1rem] font-bold text-ink">
        {icon}
        {title}
      </h4>
      {children}
    </section>
  );
}

export function EmptyTableRow({
  colSpan,
  children = "Sin datos",
}: {
  colSpan: number;
  children?: ReactNode;
}) {
  return (
    <tr>
      <td colSpan={colSpan} className="py-3 text-center text-muted">
        {children}
      </td>
    </tr>
  );
}

export const tableClass = "w-full border-collapse";
export const thClass =
  "whitespace-nowrap border-b-2 border-line px-2 py-2.5 text-left text-[0.7rem] font-bold uppercase tracking-wide text-muted";
export const tdClass = "border-b border-line px-2 py-2.5 text-[0.85rem]";
export const tableRowClass = "transition-colors hover:bg-slate-50";
export const tableWrapClass = "overflow-x-auto overscroll-x-contain";

export function TypeBadge({ type }: { type: string }) {
  const isIncome = type === "INGRESO";
  return (
    <span
      className={`inline-block rounded-full px-2.5 py-1 text-xs font-semibold ${
        isIncome
          ? "bg-emerald-100 text-emerald-700"
          : "bg-red-100 text-red-700"
      }`}
    >
      {type}
    </span>
  );
}

export const adviceTones: Record<string, string> = {
  danger: "border-red-200 bg-red-50 text-red-800",
  warning: "border-amber-200 bg-amber-50 text-amber-800",
  success: "border-emerald-200 bg-emerald-50 text-emerald-800",
  info: "border-sky-200 bg-sky-50 text-sky-800",
};
