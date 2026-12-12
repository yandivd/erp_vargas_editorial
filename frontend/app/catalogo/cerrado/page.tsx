import { Lock } from "lucide-react";
import { headers } from "next/headers";
import { WHATSAPP_NUMERO } from "@/lib/contacto";

export const dynamic = "force-dynamic";

const MENSAJE_DEFAULT = "Hoy estamos cerrados. Pero pronto volveremos. Gracias.";

async function obtenerMensaje(): Promise<string> {
  try {
    const h = await headers();
    const host = h.get("x-forwarded-host") || h.get("host");
    const proto = h.get("x-forwarded-proto") || "http";
    if (!host) return MENSAJE_DEFAULT;
    const res = await fetch(`${proto}://${host}/api/catalogo/estado`, { cache: "no-store" });
    const data = await res.json().catch(() => null);
    const msg = typeof data?.data?.mensaje === "string" ? data.data.mensaje.trim() : "";
    return msg || MENSAJE_DEFAULT;
  } catch {
    return MENSAJE_DEFAULT;
  }
}

export default async function CatalogoCerradoPage() {
  const mensaje = await obtenerMensaje();
  const wa = `https://wa.me/${WHATSAPP_NUMERO}?text=${encodeURIComponent("Hola, vi que el catálogo está cerrado y quería consultar.")}`;

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-slate-950 px-4 py-16 text-slate-100">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(251,191,36,0.18),transparent_35%),linear-gradient(to_bottom,#020617_0%,#0f172a_55%,#020617_100%)]" />
      <div className="relative z-10 w-full max-w-xl rounded-3xl border border-white/10 bg-white/5 p-8 text-center shadow-2xl backdrop-blur">
        <div className="mx-auto mb-5 flex h-20 w-20 items-center justify-center rounded-full bg-amber-400/15 text-amber-300 ring-1 ring-amber-300/30">
          <Lock className="h-10 w-10" aria-hidden="true" />
        </div>
        <p className="text-xs font-semibold uppercase tracking-[0.25em] text-amber-200/80">Vargas Editorial</p>
        <h1 className="mt-3 text-3xl font-black tracking-tight text-white md:text-4xl">Catálogo cerrado</h1>
        <p className="mx-auto mt-4 max-w-md text-base leading-relaxed text-slate-200">{mensaje}</p>
        <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <a
            href={wa}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center rounded-xl bg-emerald-500 px-5 py-3 text-sm font-bold text-white transition hover:bg-emerald-400"
          >
            Contactar por WhatsApp
          </a>
          <a href="/catalogo" className="inline-flex items-center justify-center rounded-xl border border-white/15 bg-white/5 px-5 py-3 text-sm font-semibold text-slate-100 transition hover:bg-white/10">
            Reintentar
          </a>
        </div>
      </div>
    </main>
  );
}
