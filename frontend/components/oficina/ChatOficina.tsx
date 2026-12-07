"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { AlertTriangle, RefreshCw, Send, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type {
  OficinaHistorialItem,
  OficinaRespuestaChat,
  OficinaRol,
} from "@/lib/oficina";
import { AGENTES } from "./agentes";

type MensajeChat = {
  id: string;
  autor: "usuario" | "agente";
  rol?: OficinaRol;
  texto: string;
};

const SUGERENCIAS = [
  "¿Cuánto puedo retirar sin afectar la operación?",
  "¿Qué pedidos están estancados?",
  "¿A qué clientes debo contactar?",
  "Dame la visión general del negocio.",
];

const BIENVENIDA: MensajeChat = {
  id: "bienvenida",
  autor: "agente",
  rol: "CEO",
  texto:
    "Hola, soy tu equipo directivo. Pregúntame lo que necesites y te responderá el director correspondiente: finanzas, operaciones, marketing o una visión general.",
};

function nuevoId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function AvatarAgente({ rol }: { rol: OficinaRol }) {
  const config = AGENTES[rol] ?? AGENTES.CEO;
  const Icono = config.icon;

  return (
    <span
      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${config.accent} text-white shadow-sm`}
    >
      <Icono className="h-[1.125rem] w-[1.125rem]" aria-hidden="true" />
    </span>
  );
}

function PuntosEscribiendo() {
  return (
    <span className="flex items-center gap-1" aria-label="El agente está escribiendo">
      {[0, 1, 2].map((punto) => (
        <span
          key={punto}
          className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400"
          style={{ animationDelay: `${punto * 150}ms` }}
        />
      ))}
    </span>
  );
}

export default function ChatOficina() {
  const [mensajes, setMensajes] = useState<MensajeChat[]>([BIENVENIDA]);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [avisoIA, setAvisoIA] = useState<{
    mensaje: string;
    detalle: string | null;
  } | null>(null);
  const [ultimaPregunta, setUltimaPregunta] = useState<string | null>(null);
  const finRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    finRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [mensajes, enviando]);

  function construirHistorial(base: MensajeChat[]): OficinaHistorialItem[] {
    return base
      .filter((mensaje) => mensaje.id !== BIENVENIDA.id)
      .map((mensaje) => ({
        role: mensaje.autor === "usuario" ? "user" : "assistant",
        content: mensaje.texto,
        rol: mensaje.rol,
      }));
  }

  async function enviar(pregunta: string, reintentar = false) {
    const contenido = (reintentar ? ultimaPregunta ?? "" : pregunta).trim();
    if (!contenido || enviando) {
      return;
    }

    let baseHistorial = mensajes;
    if (reintentar) {
      const sinUltimaRespuesta = [...mensajes];
      if (
        sinUltimaRespuesta.length &&
        sinUltimaRespuesta[sinUltimaRespuesta.length - 1].autor === "agente"
      ) {
        sinUltimaRespuesta.pop();
      }
      baseHistorial = [...sinUltimaRespuesta];
      if (
        baseHistorial.length &&
        baseHistorial[baseHistorial.length - 1].autor === "usuario"
      ) {
        baseHistorial.pop();
      }
      setMensajes(sinUltimaRespuesta);
    } else {
      setMensajes((actuales) => [
        ...actuales,
        { id: nuevoId(), autor: "usuario", texto: contenido },
      ]);
    }

    const historial = construirHistorial(baseHistorial);
    setUltimaPregunta(contenido);
    setTexto("");
    setError(null);
    setAvisoIA(null);
    setEnviando(true);

    try {
      const respuesta = await apiFetch<OficinaRespuestaChat>("oficina/chat/", {
        method: "POST",
        body: JSON.stringify({ mensaje: contenido, historial }),
      });

      if (respuesta.modo === "fallback") {
        setAvisoIA({
          mensaje:
            respuesta.error_ia ??
            "La IA no está disponible en este momento.",
          detalle: respuesta.error_detalle ?? null,
        });
      }

      setMensajes((actuales) => [
        ...actuales,
        {
          id: nuevoId(),
          autor: "agente",
          rol: respuesta.rol,
          texto: respuesta.mensaje,
        },
      ]);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "No se pudo obtener la respuesta del agente.",
      );
    } finally {
      setEnviando(false);
    }
  }

  function manejarEnter(evento: KeyboardEvent<HTMLTextAreaElement>) {
    if (evento.key === "Enter" && !evento.shiftKey) {
      evento.preventDefault();
      void enviar(texto);
    }
  }

  return (
    <section className="mt-10 overflow-hidden rounded-2xl border border-line bg-white shadow-[0_18px_45px_-30px_rgba(15,23,42,0.55)]">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-gradient-to-r from-slate-50 to-white px-5 py-4">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand to-brand-dark text-white shadow">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-lg font-bold text-ink">Habla con tu equipo</h2>
            <p className="text-xs text-muted">
              Un solo chat: responde el director que corresponda según tu pregunta.
            </p>
          </div>
        </div>
      </div>

      <div className="max-h-[30rem] space-y-4 overflow-y-auto bg-slate-50/60 px-4 py-5 md:px-6">
        {mensajes.map((mensaje) => {
          if (mensaje.autor === "usuario") {
            return (
              <div key={mensaje.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-brand px-4 py-2.5 text-sm text-white shadow-sm">
                  {mensaje.texto}
                </div>
              </div>
            );
          }

          const rol = mensaje.rol ?? "CEO";
          const config = AGENTES[rol] ?? AGENTES.CEO;

          return (
            <div key={mensaje.id} className="flex items-start gap-3">
              <AvatarAgente rol={rol} />
              <div className="max-w-[85%]">
                <div className="mb-1 flex items-center gap-2">
                  <span className="text-sm font-semibold text-ink">
                    {rol}
                  </span>
                  <span className="text-[0.7rem] text-muted">
                    {config.area}
                  </span>
                </div>
                <div className="whitespace-pre-line rounded-2xl rounded-tl-sm border border-line bg-white px-4 py-2.5 text-sm leading-relaxed text-slate-700 shadow-sm">
                  {mensaje.texto}
                </div>
              </div>
            </div>
          );
        })}

        {enviando ? (
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-200 text-slate-500">
              <Sparkles className="h-[1.125rem] w-[1.125rem]" aria-hidden="true" />
            </span>
            <div className="rounded-2xl rounded-tl-sm border border-line bg-white px-4 py-3 shadow-sm">
              <PuntosEscribiendo />
            </div>
          </div>
        ) : null}

        <div ref={finRef} />
      </div>

      {error ? (
        <div className="flex items-start gap-2 border-t border-red-200 bg-red-50 px-5 py-3 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {avisoIA ? (
        <div className="flex flex-wrap items-start gap-2 border-t border-amber-200 bg-amber-50 px-5 py-3 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div className="min-w-[12rem] flex-1">
            <p className="font-medium">{avisoIA.mensaje}</p>
            {avisoIA.detalle ? (
              <p className="mt-1 text-xs text-amber-700">{avisoIA.detalle}</p>
            ) : null}
          </div>
          {ultimaPregunta ? (
            <button
              type="button"
              onClick={() => void enviar(ultimaPregunta, true)}
              disabled={enviando}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 transition hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Reintentar
            </button>
          ) : null}
        </div>
      ) : null}

      <div className="border-t border-line bg-white px-4 py-4 md:px-6">
        <div className="mb-3 flex flex-wrap gap-2">
          {SUGERENCIAS.map((sugerencia) => (
            <button
              key={sugerencia}
              type="button"
              onClick={() => void enviar(sugerencia)}
              disabled={enviando}
              className="rounded-full border border-line bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-600 transition hover:border-brand hover:bg-blue-50 hover:text-brand disabled:cursor-not-allowed disabled:opacity-60"
            >
              {sugerencia}
            </button>
          ))}
        </div>

        <form
          onSubmit={(evento) => {
            evento.preventDefault();
            void enviar(texto);
          }}
          className="flex items-end gap-2"
        >
          <textarea
            value={texto}
            onChange={(evento) => setTexto(evento.target.value)}
            onKeyDown={manejarEnter}
            rows={1}
            placeholder="Escribe tu pregunta para el equipo..."
            className="max-h-32 min-h-[2.75rem] flex-1 resize-none rounded-xl border border-line bg-white px-4 py-3 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
          />
          <button
            type="submit"
            disabled={enviando || !texto.trim()}
            className="inline-flex h-11 items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-brand-dark px-4 text-sm font-semibold text-white shadow-md transition hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Send className="h-4 w-4" aria-hidden="true" />
            <span className="hidden sm:inline">Enviar</span>
          </button>
        </form>
        <p className="mt-2 text-[0.7rem] text-muted">
          Enter envía · Shift + Enter agrega una línea.
        </p>
      </div>
    </section>
  );
}
