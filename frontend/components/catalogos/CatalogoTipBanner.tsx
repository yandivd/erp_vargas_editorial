"use client";

import { Heart, X } from "lucide-react";
import { useEffect, useState } from "react";

type Consejo = {
  id: number;
  texto: string;
};

const STORAGE_KEY = "vargas_catalogo_consejos_vistos_v1";

function huellaConsejo(consejo: Consejo): string {
  const texto = consejo.texto.trim();
  let hash = 2166136261;
  for (let i = 0; i < texto.length; i += 1) {
    hash ^= texto.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `${consejo.id}:${(hash >>> 0).toString(36)}`;
}

function leerVistos(): string[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((v): v is string => typeof v === "string");
  } catch {
    return [];
  }
}

function guardarVistos(claves: string[]) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(claves));
  } catch {
    // Ignorar errores de almacenamiento.
  }
}

export default function CatalogoTipBanner() {
  const [cola, setCola] = useState<Consejo[]>([]);

  useEffect(() => {
    const controller = new AbortController();

    async function cargar() {
      try {
        const res = await fetch("/api/catalogo/consejos/", {
          signal: controller.signal,
          cache: "no-store",
          headers: { Accept: "application/json" },
        });
        const payload = await res.json().catch(() => null);
        if (!res.ok || !payload?.ok || !Array.isArray(payload.data)) return;

        const vistos = new Set(leerVistos());
        const pendientes = (payload.data as Consejo[]).filter(
          (c) => c && Number.isInteger(c.id) && typeof c.texto === "string" && c.texto.trim() && !vistos.has(huellaConsejo(c)),
        );
        if (pendientes.length > 0) {
          window.setTimeout(() => setCola(pendientes), 0);
        }
      } catch {
        // Sin consejos si falla la carga.
      }
    }

    cargar();
    return () => controller.abort();
  }, []);

  function close() {
    const actual = cola[0];
    if (!actual) return;
    const vistos = new Set(leerVistos());
    vistos.add(huellaConsejo(actual));
    guardarVistos([...vistos]);
    setCola((prev) => prev.slice(1));
  }

  const actual = cola[0];
  if (!actual) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/45 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Consejo"
    >
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-rose-50 text-rose-600">
            <Heart className="h-5 w-5" aria-hidden="true" />
          </div>
          <button
            type="button"
            onClick={close}
            className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
            aria-label="Cerrar consejo"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <p className="mt-4 text-base font-medium leading-relaxed text-slate-800">
          {actual.texto}
        </p>

        <div className="mt-6 flex justify-end">
          <button
            type="button"
            onClick={close}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-slate-700"
          >
            Entendido
          </button>
        </div>
      </div>
    </div>
  );
}
