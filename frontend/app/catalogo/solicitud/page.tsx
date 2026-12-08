"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ArrowLeft, CheckCircle2, MessageCircle, Search } from "lucide-react";
import { urlWhatsApp } from "@/lib/contacto";

export default function SolicitudLibroPage() {
  const [titulo, setTitulo] = useState("");
  const [autor, setAutor] = useState("");
  const [detalles, setDetalles] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviada, setEnviada] = useState(false);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const tituloLimpio = titulo.trim();

    if (!tituloLimpio) {
      setError("Escribe el título del libro que buscas.");
      return;
    }

    setError(null);

    const mensaje = [
      "Hola Vargas Editorial, quisiera solicitar un libro que no está en el catálogo:",
      "",
      `Título: ${tituloLimpio}`,
      autor.trim() ? `Autor: ${autor.trim()}` : null,
      detalles.trim() ? `Detalles: ${detalles.trim()}` : null,
      "",
      "¿Me pueden informar el precio y la disponibilidad?",
    ]
      .filter((linea): linea is string => linea !== null)
      .join("\n");

    window.open(urlWhatsApp(mensaje), "_blank", "noopener,noreferrer");
    setEnviada(true);
  }

  return (
    <div
      className="relative min-h-screen overflow-x-clip bg-slate-950 px-4 py-10 md:px-8"
      style={{
        backgroundImage:
          "url('/img/navidad/stars.svg'), linear-gradient(to bottom, #020617 0%, #0f172a 55%, #020617 100%)",
        backgroundRepeat: "repeat, no-repeat",
        backgroundSize: "cover",
      }}
    >
      <div className="relative z-10 mx-auto w-full max-w-xl">
        <Link
          href="/catalogo"
          className="mb-6 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-4 py-2 text-sm font-semibold text-slate-100 backdrop-blur transition hover:bg-white/20"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Volver al catálogo
        </Link>

        <div className="rounded-2xl border border-amber-300/20 bg-slate-900/80 p-5 shadow-2xl shadow-black/40 backdrop-blur md:p-7">
          <header className="mb-6">
            <span className="inline-flex items-center gap-2 rounded-full border border-amber-300/30 bg-amber-300/10 px-3 py-1 text-[11px] font-semibold text-amber-200">
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              Búsqueda especial
            </span>
            <h1 className="mt-3 text-2xl font-extrabold text-amber-100 md:text-3xl">
              Solicitud de Libro No Disponible
            </h1>
            <p className="mt-2 text-sm text-slate-300">
              Cuéntanos qué libro buscas y lo localizamos para ti. Te responderemos
              por WhatsApp con el precio y la disponibilidad.
            </p>
          </header>

          {enviada ? (
            <div className="rounded-xl border border-emerald-400/30 bg-emerald-950/40 px-4 py-6 text-center">
              <CheckCircle2
                className="mx-auto mb-3 h-10 w-10 text-emerald-300"
                aria-hidden="true"
              />
              <p className="text-base font-bold text-emerald-100">
                ¡Solicitud lista!
              </p>
              <p className="mt-1 text-sm text-emerald-200/90">
                Abrimos WhatsApp con tu solicitud. Envíala para que podamos
                buscarla y responderte.
              </p>
              <button
                type="button"
                onClick={() => setEnviada(false)}
                className="mt-4 rounded-lg border border-emerald-300/30 bg-emerald-900/40 px-4 py-2 text-sm font-semibold text-emerald-100 transition hover:bg-emerald-900/60"
              >
                Hacer otra solicitud
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label
                  htmlFor="solicitud-titulo"
                  className="mb-1.5 block text-sm font-semibold text-slate-100"
                >
                  Título del libro *
                </label>
                <input
                  id="solicitud-titulo"
                  type="text"
                  value={titulo}
                  onChange={(event) => setTitulo(event.target.value)}
                  placeholder="Ej. Cien años de soledad"
                  autoFocus
                  className="w-full rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2.5 text-sm text-slate-100 outline-none transition placeholder:text-slate-500 focus:border-amber-300/70 focus:ring-2 focus:ring-amber-300/20"
                />
              </div>

              <div>
                <label
                  htmlFor="solicitud-autor"
                  className="mb-1.5 block text-sm font-semibold text-slate-100"
                >
                  Autor
                </label>
                <input
                  id="solicitud-autor"
                  type="text"
                  value={autor}
                  onChange={(event) => setAutor(event.target.value)}
                  placeholder="Ej. Gabriel García Márquez"
                  className="w-full rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2.5 text-sm text-slate-100 outline-none transition placeholder:text-slate-500 focus:border-amber-300/70 focus:ring-2 focus:ring-amber-300/20"
                />
              </div>

              <div>
                <label
                  htmlFor="solicitud-detalles"
                  className="mb-1.5 block text-sm font-semibold text-slate-100"
                >
                  Detalles adicionales
                </label>
                <textarea
                  id="solicitud-detalles"
                  value={detalles}
                  onChange={(event) => setDetalles(event.target.value)}
                  rows={3}
                  placeholder="Edición, editorial, idioma, cantidad o cualquier dato que ayude a encontrarlo."
                  className="w-full resize-none rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2.5 text-sm text-slate-100 outline-none transition placeholder:text-slate-500 focus:border-amber-300/70 focus:ring-2 focus:ring-amber-300/20"
                />
              </div>

              {error ? (
                <p
                  role="alert"
                  className="rounded-lg border border-red-400/30 bg-red-950/40 px-3 py-2 text-sm text-red-200"
                >
                  {error}
                </p>
              ) : null}

              <button
                type="submit"
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-amber-300/40 bg-red-600 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-red-500"
              >
                <MessageCircle className="h-4 w-4" aria-hidden="true" />
                Enviar solicitud
              </button>
              <p className="text-center text-xs text-slate-500">
                Se abrirá WhatsApp con tu solicitud lista para enviar.
              </p>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
