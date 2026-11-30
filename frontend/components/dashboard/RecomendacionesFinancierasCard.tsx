"use client";

import { Lightbulb, TrendingUp, Users, Wallet, type LucideIcon } from "lucide-react";
import type {
  NivelConfianza,
  RecomendacionesFinancieras,
} from "@/lib/dashboard";
import { money } from "@/lib/format";
import { SectionCard } from "./ui";

const BLOQUES: Array<{
  clave: keyof RecomendacionesFinancieras;
  titulo: string;
  Icon: LucideIcon;
}> = [
  { clave: "sueldos", titulo: "Sueldos", Icon: Users },
  { clave: "marketing", titulo: "Marketing", Icon: TrendingUp },
  { clave: "utilidades", titulo: "Utilidades", Icon: Wallet },
];

const CONFIANZA: Record<NivelConfianza, string> = {
  alta: "Alta",
  media: "Media",
  baja: "Baja",
};

export default function RecomendacionesFinancierasCard({
  data,
}: {
  data?: RecomendacionesFinancieras;
}) {
  if (!data) {
    return null;
  }

  return (
    <SectionCard
      title="Recomendaciones financieras"
      icon={<Lightbulb className="h-5 w-5 text-brand" aria-hidden="true" />}
    >
      <p className="mb-4 text-sm text-muted">
        Asesoría automática basada en liquidez real, deudas y flujo de caja
        proyectado a 4 semanas.
      </p>
      <div className="grid gap-3 md:grid-cols-3">
        {BLOQUES.map(({ clave, titulo, Icon }) => {
          const recomendacion = data[clave];
          const positiva = recomendacion.monto_sugerido > 0;

          return (
            <article
              key={clave}
              role={positiva ? undefined : "alert"}
              className={`flex h-full flex-col rounded-lg border p-4 ${
                positiva
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-red-200 bg-red-50 text-red-900"
              }`}
            >
              <div className="flex items-center gap-2 text-[0.72rem] font-bold uppercase tracking-wide">
                <Icon className="h-4 w-4" aria-hidden="true" />
                {titulo}
              </div>
              <div className="mt-3 text-sm font-bold">
                {recomendacion.recomendacion}
              </div>
              <div className="mt-2 text-2xl font-black">
                {money(recomendacion.monto_sugerido)}
              </div>
              <p className="mt-2 flex-1 text-xs leading-relaxed opacity-80">
                {recomendacion.justificacion}
              </p>
              <div className="mt-3 border-t border-current pt-2 text-[0.7rem] font-semibold">
                Confianza: {CONFIANZA[recomendacion.nivel_confianza]}
              </div>
            </article>
          );
        })}
      </div>
    </SectionCard>
  );
}
