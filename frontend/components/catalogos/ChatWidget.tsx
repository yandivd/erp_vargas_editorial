"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Loader2, MessageCircle, Send, Sparkles, X } from "lucide-react";

type RolMensaje = "user" | "assistant";

type Mensaje = {
  id: string;
  role: RolMensaje;
  contenido: string;
};

const MAX_MENSAJES = 20;
const MAX_LARGO_TEXTO = 1000;
const CLAVE_SESION = "vargas_chat_catalogo";

const BIENVENIDA: Mensaje = {
  id: "bienvenida",
  role: "assistant",
  contenido:
    "¡Hola! Soy el asistente de Vargas Editorial. Puedo ayudarte con dudas sobre encargos, envíos, anticipos o mensajería. ¿En qué te ayudo?",
};

const SUGERENCIAS = [
  "¿Cuánto tarda un libro por encargo?",
  "¿Hacen envíos a mi municipio?",
  "¿Cómo se paga el pedido?",
];

function nuevoId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function esMensajeValido(valor: unknown): valor is Mensaje {
  if (!valor || typeof valor !== "object") {
    return false;
  }

  const mensaje = valor as Partial<Mensaje>;

  return (
    typeof mensaje.id === "string" &&
    (mensaje.role === "user" || mensaje.role === "assistant") &&
    typeof mensaje.contenido === "string"
  );
}

function PuntosEscribiendo() {
  return (
    <span className="flex items-center gap-1" aria-label="El asistente está escribiendo">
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

export default function ChatWidget() {
  const [abierto, setAbierto] = useState(false);
  const [mensajes, setMensajes] = useState<Mensaje[]>([BIENVENIDA]);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const finRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const hidratado = useRef(false);

  useEffect(() => {
    try {
      const guardado = window.sessionStorage.getItem(CLAVE_SESION);

      if (guardado) {
        const parseado = JSON.parse(guardado) as unknown;

        if (Array.isArray(parseado)) {
          const limpios = parseado.filter(esMensajeValido);

          if (limpios.length > 0) {
            queueMicrotask(() => setMensajes(limpios));
          }
        }
      }
    } catch {
      // Sin sesión previa: se mantiene el saludo inicial.
    } finally {
      hidratado.current = true;
    }
  }, []);

  useEffect(() => {
    if (!hidratado.current) {
      return;
    }

    try {
      window.sessionStorage.setItem(CLAVE_SESION, JSON.stringify(mensajes));
    } catch {
      // sessionStorage puede estar deshabilitado; la conversación sigue en memoria.
    }
  }, [mensajes]);

  useEffect(() => {
    if (!abierto) {
      return;
    }

    finRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [mensajes, enviando, abierto]);

  useEffect(() => {
    if (abierto) {
      inputRef.current?.focus();
    }
  }, [abierto]);

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  const activos = mensajes.filter((mensaje) => mensaje.id !== BIENVENIDA.id);
  const alcanzoLimite = activos.length >= MAX_MENSAJES;

  async function enviar(contenidoForzado?: string) {
    const contenido = (contenidoForzado ?? texto).trim();

    if (!contenido || enviando || alcanzoLimite) {
      return;
    }

    const historial = [
      ...activos,
      { id: nuevoId(), role: "user" as const, contenido },
    ];
    const idAsistente = nuevoId();

    setMensajes((actuales) => [
      ...actuales,
      historial[historial.length - 1],
      { id: idAsistente, role: "assistant", contenido: "" },
    ]);
    setTexto("");
    setError(null);
    setEnviando(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const respuesta = await fetch("/api/chat-catalogo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: historial.map(({ role, contenido: cuerpo }) => ({
            role,
            content: cuerpo,
          })),
        }),
        signal: controller.signal,
      });

      if (!respuesta.ok) {
        const datos = (await respuesta.json().catch(() => null)) as
          | { error?: string }
          | null;

        throw new Error(
          datos?.error ??
            `No se pudo contactar al asistente (HTTP ${respuesta.status}).`,
        );
      }

      if (!respuesta.body) {
        throw new Error("El asistente no devolvió una respuesta.");
      }

      const reader = respuesta.body.getReader();
      const decoder = new TextDecoder();
      let acumulado = "";

      while (true) {
        const { done, value } = await reader.read();

        if (done) {
          break;
        }

        acumulado += decoder.decode(value, { stream: true });
        const actual = acumulado;

        setMensajes((actuales) =>
          actuales.map((mensaje) =>
            mensaje.id === idAsistente
              ? { ...mensaje, contenido: actual }
              : mensaje,
          ),
        );
      }

      acumulado += decoder.decode();

      if (!acumulado.trim()) {
        throw new Error("El asistente no devolvió una respuesta.");
      }
    } catch (fallo) {
      setMensajes((actuales) =>
        actuales.filter(
          (mensaje) => !(mensaje.id === idAsistente && !mensaje.contenido.trim()),
        ),
      );

      if (fallo instanceof DOMException && fallo.name === "AbortError") {
        return;
      }

      const detalle =
        fallo instanceof Error
          ? fallo.message
          : "No se pudo conectar con el asistente.";

      setError(detalle);
    } finally {
      setEnviando(false);
      abortRef.current = null;
    }
  }

  function manejarTecla(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void enviar();
    }
  }

  function reiniciar() {
    abortRef.current?.abort();
    setMensajes([BIENVENIDA]);
    setTexto("");
    setError(null);
    setEnviando(false);

    try {
      window.sessionStorage.removeItem(CLAVE_SESION);
    } catch {
      // Sin sessionStorage: se limpia solo en memoria.
    }
  }

  return (
    <>
      {!abierto ? (
        <button
          type="button"
          onClick={() => setAbierto(true)}
          title="Consúltanos si tienes dudas"
          aria-label="Abrir el chat de atención: Consúltanos si tienes dudas"
          className="fixed bottom-4 right-4 z-[60] inline-flex items-center gap-2 rounded-full border border-amber-300/50 bg-gradient-to-r from-red-600 to-red-700 px-4 py-3 text-sm font-bold text-amber-50 shadow-xl shadow-red-950/40 transition hover:from-red-500 hover:to-red-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300/70 sm:px-5"
        >
          <MessageCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
          <span className="sm:hidden">Consúltanos</span>
          <span className="hidden sm:inline">Consúltanos si tienes dudas</span>
        </button>
      ) : (
        <section
          role="dialog"
          aria-modal="false"
          aria-label="Chat de atención de Vargas Editorial"
          className="fixed bottom-4 right-4 z-[60] flex max-h-[min(72vh,34rem)] w-[calc(100vw-2rem)] max-w-sm flex-col overflow-hidden rounded-2xl border border-amber-300/30 bg-slate-950/95 shadow-2xl shadow-black/60 backdrop-blur"
        >
          <header className="flex items-start justify-between gap-3 border-b border-white/10 bg-slate-900/80 px-4 py-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-extrabold text-amber-100">
                <Sparkles className="h-4 w-4" aria-hidden="true" />
                Asistente Vargas Editorial
              </h2>
              <p className="mt-0.5 text-[11px] text-slate-400">
                {activos.length}/{MAX_MENSAJES} mensajes en esta sesión
              </p>
            </div>
            <div className="flex items-center gap-1">
              {activos.length > 0 ? (
                <button
                  type="button"
                  onClick={reiniciar}
                  className="rounded-lg px-2 py-1 text-[11px] font-semibold text-slate-300 transition hover:bg-white/10 hover:text-white"
                >
                  Reiniciar
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => setAbierto(false)}
                aria-label="Cerrar el chat"
                className="rounded-lg p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </header>

          <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
            {mensajes.map((mensaje) => {
              const esUsuario = mensaje.role === "user";
              const vacio = !mensaje.contenido.trim();

              return (
                <div
                  key={mensaje.id}
                  className={`flex ${esUsuario ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm leading-relaxed ${
                      esUsuario
                        ? "rounded-br-sm bg-gradient-to-br from-amber-300 to-amber-400 text-red-950"
                        : "rounded-bl-sm border border-white/10 bg-slate-800/90 text-slate-100"
                    }`}
                  >
                    {vacio ? (
                      <PuntosEscribiendo />
                    ) : (
                      <p className="whitespace-pre-wrap break-words">{mensaje.contenido}</p>
                    )}
                  </div>
                </div>
              );
            })}

            {activos.length === 0 ? (
              <div className="flex flex-wrap gap-2 pt-1">
                {SUGERENCIAS.map((sugerencia) => (
                  <button
                    key={sugerencia}
                    type="button"
                    onClick={() => void enviar(sugerencia)}
                    className="rounded-full border border-amber-300/30 bg-amber-300/10 px-3 py-1.5 text-[11px] font-semibold text-amber-200 transition hover:bg-amber-300/20 hover:text-amber-100"
                  >
                    {sugerencia}
                  </button>
                ))}
              </div>
            ) : null}

            {error ? (
              <p
                role="alert"
                className="rounded-lg border border-red-400/30 bg-red-950/40 px-3 py-2 text-xs text-red-200"
              >
                {error}
              </p>
            ) : null}

            <div ref={finRef} />
          </div>

          <form
            onSubmit={(event) => {
              event.preventDefault();
              void enviar();
            }}
            className="border-t border-white/10 bg-slate-900/80 p-3"
          >
            {alcanzoLimite ? (
              <p className="mb-2 rounded-lg border border-amber-300/20 bg-amber-300/10 px-3 py-2 text-center text-[11px] text-amber-200">
                Alcanzaste el límite de {MAX_MENSAJES} mensajes en esta sesión. Reinicia el chat para continuar.
              </p>
            ) : null}
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                value={texto}
                onChange={(event) => setTexto(event.target.value)}
                onKeyDown={manejarTecla}
                rows={1}
                maxLength={MAX_LARGO_TEXTO}
                disabled={enviando || alcanzoLimite}
                placeholder="Escribe tu duda..."
                aria-label="Escribe tu mensaje para el asistente"
                className="max-h-24 min-h-[2.5rem] flex-1 resize-none rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2 text-sm text-slate-100 outline-none transition placeholder:text-slate-500 focus:border-amber-300/70 focus:ring-2 focus:ring-amber-300/20 disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={enviando || alcanzoLimite || !texto.trim()}
                aria-label="Enviar mensaje"
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-amber-300/40 bg-red-600 text-white transition hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {enviando ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Send className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="mt-1.5 text-center text-[10px] text-slate-500">
              Respuestas generadas por IA. Confirma los detalles con un asesor.
            </p>
          </form>
        </section>
      )}
    </>
  );
}
