import { NextResponse, type NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions";
const MODELO = "google/gemini-2.5-flash-lite";
const MAX_TOKENS = 150;
const MAX_MENSAJES = 20;
const MAX_LARGO_MENSAJE = 4000;
const TARIFAS_TTL_MS = 10 * 60 * 1000;

type Rol = "user" | "assistant";

type MensajeEntrada = {
  role: Rol;
  content: string;
};

type Tarifa = {
  provincia: string;
  municipio: string;
  costo: number;
};

type MensajeriaRespuesta = {
  ok?: boolean;
  data?: { tarifas?: Tarifa[] };
  tarifas?: Tarifa[];
};

let tarifasCache: { actualizadoEn: number; tarifas: Tarifa[] } | null = null;

async function cargarTarifas(): Promise<Tarifa[]> {
  const ahora = Date.now();

  if (tarifasCache && ahora - tarifasCache.actualizadoEn < TARIFAS_TTL_MS) {
    return tarifasCache.tarifas;
  }

  const djangoApiUrl = process.env.DJANGO_API_URL;

  if (!djangoApiUrl) {
    return [];
  }

  try {
    const headers = new Headers({ Accept: "application/json" });

    if (process.env.VERCEL_BYPASS_SECRET) {
      headers.set(
        "x-vercel-protection-bypass",
        process.env.VERCEL_BYPASS_SECRET,
      );
    }

    const respuesta = await fetch(
      `${djangoApiUrl.replace(/\/+$/, "")}/configuracion/mensajeria/`,
      { headers, cache: "no-store" },
    );

    if (!respuesta.ok) {
      return [];
    }

    const payload = (await respuesta.json()) as MensajeriaRespuesta | null;
    const tarifas = payload?.data?.tarifas ?? payload?.tarifas ?? [];

    if (!Array.isArray(tarifas)) {
      return [];
    }

    const normalizadas = tarifas
      .filter(
        (tarifa): tarifa is Tarifa =>
          Boolean(tarifa) &&
          typeof tarifa.provincia === "string" &&
          typeof tarifa.municipio === "string" &&
          Number.isFinite(Number(tarifa.costo)),
      )
      .map((tarifa) => ({
        provincia: tarifa.provincia,
        municipio: tarifa.municipio,
        costo: Number(tarifa.costo),
      }))
      .filter(
        (tarifa) =>
          tarifa.provincia === "La Habana" || tarifa.provincia === "Artemisa",
      );

    tarifasCache = { actualizadoEn: ahora, tarifas: normalizadas };

    return normalizadas;
  } catch {
    return [];
  }
}

function formatearTarifas(tarifas: Tarifa[]): string {
  if (tarifas.length === 0) {
    return "No tengo la tabla de tarifas disponible en este momento. Indica al cliente que el costo de mensajería se confirma al coordinar la entrega según su municipio.";
  }

  const porProvincia = new Map<string, Tarifa[]>();

  for (const tarifa of tarifas) {
    const lista = porProvincia.get(tarifa.provincia) ?? [];
    lista.push(tarifa);
    porProvincia.set(tarifa.provincia, lista);
  }

  const lineas: string[] = [];

  for (const provincia of ["Artemisa", "La Habana"]) {
    const lista = porProvincia.get(provincia);

    if (!lista || lista.length === 0) {
      continue;
    }

    lineas.push(`${provincia}:`);

    for (const tarifa of lista.sort((a, b) =>
      a.municipio.localeCompare(b.municipio, "es"),
    )) {
      lineas.push(`- ${tarifa.municipio}: ${tarifa.costo} CUP`);
    }
  }

  return lineas.join("\n");
}

function construirPromptSistema(tarifas: Tarifa[], formUrl: string): string {
  return `Eres el asistente virtual de Vargas Editorial. Tus reglas son:

1. Los libros son confeccionados por encargo y el proceso tarda aproximadamente 4 semanas.
2. Solo hacemos envíos a Artemisa y La Habana. Los precios de mensajería varían según el municipio (ver tabla más abajo).
3. Para confirmar el pedido, se cobra la mitad como anticipo (en efectivo o transferencia). La segunda mitad se paga en efectivo al momento de la entrega (junto con el costo de mensajería si aplica).
4. Si el cliente pregunta por un libro que no está en el catálogo, dile que lo buscaremos y envíale el enlace al formulario de "Solicitud de Libro No Disponible": ${formUrl}
5. Si el cliente pregunta por el precio de un libro, no inventes cifras: invítalo a revisar la ficha del libro en el catálogo.
6. Sé amable, conciso y no inventes información. Si no sabes algo, dilo y ofrece el formulario de solicitud.
7. Responde siempre en español, con un máximo de 3 oraciones cortas (límite duro de 150 tokens).

TARIFAS DE MENSAJERÍA (CUP):
${formatearTarifas(tarifas)}

Si el municipio del cliente no aparece en la tabla, no inventes el costo: indícale que se confirma al coordinar la entrega.`;
}

function normalizarMensajes(valor: unknown): MensajeEntrada[] | null {
  if (!Array.isArray(valor)) {
    return null;
  }

  const mensajes: MensajeEntrada[] = [];

  for (const item of valor) {
    if (!item || typeof item !== "object") {
      return null;
    }

    const mensaje = item as { role?: unknown; content?: unknown };

    if (mensaje.role !== "user" && mensaje.role !== "assistant") {
      return null;
    }

    if (typeof mensaje.content !== "string") {
      return null;
    }

    const contenido = mensaje.content.trim();

    if (!contenido) {
      continue;
    }

    mensajes.push({
      role: mensaje.role,
      content: contenido.slice(0, MAX_LARGO_MENSAJE),
    });
  }

  return mensajes;
}

function errorJson(mensaje: string, status: number): NextResponse {
  return NextResponse.json({ ok: false, error: mensaje }, { status });
}

export async function POST(request: NextRequest): Promise<Response> {
  const apiKey = process.env.OPENROUTER_API_KEY;

  if (!apiKey) {
    return errorJson(
      "Falta OPENROUTER_API_KEY en el servidor. Configúrala para activar el asistente.",
      500,
    );
  }

  let payload: unknown;

  try {
    payload = await request.json();
  } catch {
    return errorJson("El cuerpo de la solicitud debe ser JSON.", 400);
  }

  const mensajes = normalizarMensajes(
    (payload as { messages?: unknown } | null)?.messages,
  );

  if (!mensajes || mensajes.length === 0) {
    return errorJson("No hay mensajes válidos para procesar.", 400);
  }

  if (!mensajes.some((mensaje) => mensaje.role === "user")) {
    return errorJson("Falta el mensaje del usuario.", 400);
  }

  if (mensajes.length > MAX_MENSAJES) {
    return errorJson(
      `Esta sesión alcanzó el límite de ${MAX_MENSAJES} mensajes.`,
      429,
    );
  }

  const origin = request.nextUrl.origin;
  const formUrl = `${origin}/catalogo/solicitud`;
  const tarifas = await cargarTarifas();

  let upstream: Response;

  try {
    upstream = await fetch(OPENROUTER_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
        "HTTP-Referer": origin,
        "X-Title": "Vargas Editorial - Catálogo",
      },
      cache: "no-store",
      signal: request.signal,
      body: JSON.stringify({
        model: MODELO,
        stream: true,
        max_tokens: MAX_TOKENS,
        temperature: 0.4,
        messages: [
          {
            role: "system",
            content: construirPromptSistema(tarifas, formUrl),
          },
          ...mensajes,
        ],
      }),
    });
  } catch {
    return errorJson("No se pudo conectar con el asistente.", 502);
  }

  if (!upstream.ok || !upstream.body) {
    const detalle = await upstream.text().catch(() => "");

    if (upstream.status === 429) {
      return errorJson(
        "El asistente está recibiendo muchas consultas. Inténtalo de nuevo en un momento.",
        429,
      );
    }

    return errorJson(
      detalle
        ? "El asistente no pudo responder. Inténtalo de nuevo."
        : `El asistente no pudo responder (HTTP ${upstream.status}).`,
      502,
    );
  }

  const decoder = new TextDecoder();
  const encoder = new TextEncoder();
  const reader = upstream.body.getReader();

  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      let buffer = "";

      try {
        while (true) {
          const { done, value } = await reader.read();

          if (done) {
            break;
          }

          buffer += decoder.decode(value, { stream: true });

          let salto = buffer.indexOf("\n");

          while (salto !== -1) {
            const linea = buffer.slice(0, salto).trim();
            buffer = buffer.slice(salto + 1);
            salto = buffer.indexOf("\n");

            if (!linea.startsWith("data:")) {
              continue;
            }

            const dato = linea.slice(5).trim();

            if (!dato) {
              continue;
            }

            if (dato === "[DONE]") {
              controller.close();
              return;
            }

            try {
              const evento = JSON.parse(dato) as {
                choices?: { delta?: { content?: unknown } }[];
                error?: { message?: unknown };
              };

              if (evento.error) {
                controller.enqueue(
                  encoder.encode(
                    "\n\nNo pude completar la respuesta. Inténtalo de nuevo.",
                  ),
                );
                controller.close();
                return;
              }

              const delta = evento.choices?.[0]?.delta?.content;

              if (typeof delta === "string" && delta) {
                controller.enqueue(encoder.encode(delta));
              }
            } catch {
              continue;
            }
          }
        }

        controller.close();
      } catch {
        controller.error(new Error("La conexión con el asistente se interrumpió."));
      } finally {
        reader.releaseLock();
      }
    },
    cancel() {
      void reader.cancel();
    },
  });

  return new Response(stream, {
    status: 200,
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "no-store, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
