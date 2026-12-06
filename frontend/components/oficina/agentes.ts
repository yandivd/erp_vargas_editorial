import {
  AlertTriangle,
  Crown,
  Factory,
  Megaphone,
  TrendingUp,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import type { OficinaPrioridad, OficinaRol } from "@/lib/oficina";

export type ConfigAgente = {
  area: string;
  descripcion: string;
  icon: LucideIcon;
  accent: string;
};

export const AGENTES: Record<OficinaRol, ConfigAgente> = {
  CEO: {
    area: "Dirección General",
    descripcion: "Sintetiza la visión del negocio y la acción de la semana.",
    icon: Crown,
    accent: "from-indigo-500 to-violet-600",
  },
  CFO: {
    area: "Dirección Financiera",
    descripcion: "Vigila liquidez, gastos, cobros y retiros seguros.",
    icon: Wallet,
    accent: "from-emerald-500 to-teal-600",
  },
  COO: {
    area: "Dirección de Operaciones",
    descripcion: "Detecta cuellos de botella y faltantes de materiales.",
    icon: Factory,
    accent: "from-sky-500 to-blue-600",
  },
  CMO: {
    area: "Dirección de Marketing",
    descripcion: "Sugiere campañas de fidelización y recuperación.",
    icon: Megaphone,
    accent: "from-fuchsia-500 to-pink-600",
  },
};

export const ORDEN: OficinaRol[] = ["CEO", "CFO", "COO", "CMO"];

export type ConfigPrioridad = {
  etiqueta: string;
  badge: string;
  card: string;
  bar: string;
  icon: LucideIcon;
};

export const PRIORIDADES: Record<OficinaPrioridad, ConfigPrioridad> = {
  alta: {
    etiqueta: "Alerta",
    badge: "bg-red-100 text-red-700 ring-red-200",
    card: "border-red-200 bg-gradient-to-br from-red-50/90 via-white to-white",
    bar: "bg-gradient-to-r from-red-500 to-rose-500",
    icon: AlertTriangle,
  },
  media: {
    etiqueta: "Advertencia",
    badge: "bg-amber-100 text-amber-700 ring-amber-200",
    card: "border-amber-200 bg-gradient-to-br from-amber-50/90 via-white to-white",
    bar: "bg-gradient-to-r from-amber-400 to-orange-500",
    icon: AlertTriangle,
  },
  baja: {
    etiqueta: "Oportunidad",
    badge: "bg-emerald-100 text-emerald-700 ring-emerald-200",
    card: "border-emerald-200 bg-gradient-to-br from-emerald-50/90 via-white to-white",
    bar: "bg-gradient-to-r from-emerald-400 to-teal-500",
    icon: TrendingUp,
  },
};
