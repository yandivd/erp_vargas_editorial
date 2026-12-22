import type { ApiPagination } from "@/lib/api";

export type LibroPublico = {
  id: number;
  titulo: string;
  autor: string;
  descripcion?: string;
  paginas?: number;
  precio: string;
  precio_usd?: number | string;
  precio_cup_referencia?: number | string;
  precio_cup?: number | string;
  imagen?: string | null;
  imagen_base?: string | null;
  imagen_con_esquineros?: string | null;
  imagen_con_cantos?: string | null;
  disponible: boolean;
  descuento?: boolean | number | null;
  edicion_especial?: boolean;
};

export type CatalogoPage = {
  books: LibroPublico[];
  pagination: ApiPagination | null;
};

type FetchCatalogoPageOptions = {
  page: number;
  perPage: number;
  query?: string;
  ordering?: "random" | "-ventas";
  seed?: string;
  edicionEspecial?: boolean;
  signal?: AbortSignal;
};

type CatalogoEnvelope = {
  ok: boolean;
  data?: LibroPublico[];
  pagination?: ApiPagination | null;
  error?: string;
};

type LibroEnvelope = {
  ok: boolean;
  data?: LibroPublico;
  error?: string;
};

export async function fetchCatalogoPage({
  page,
  perPage,
  query,
  ordering,
  seed,
  edicionEspecial,
  signal,
}: FetchCatalogoPageOptions): Promise<CatalogoPage> {
  const params = new URLSearchParams({
    page: String(page),
    per_page: String(perPage),
  });
  const normalizedQuery = query?.trim();

  if (normalizedQuery) {
    params.set("q", normalizedQuery);
  }
  if (ordering) {
    params.set("ordering", ordering);
  }
  if (seed) {
    params.set("seed", seed);
  }
  if (edicionEspecial) {
    params.set("edicion_especial", "1");
  }

  const response = await fetch(`/api/catalogo?${params.toString()}`, {
    signal,
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  const payload = (await response.json().catch(() => null)) as
    | CatalogoEnvelope
    | null;

  if (!response.ok || !payload?.ok) {
    throw new Error(
      payload?.error ?? `No se pudo cargar el catálogo (HTTP ${response.status}).`,
    );
  }

  return {
    books: payload.data ?? [],
    pagination: payload.pagination ?? null,
  };
}

export async function fetchCatalogoLibro(
  id: number,
  signal?: AbortSignal,
): Promise<LibroPublico> {
  const response = await fetch(`/api/catalogo/libros/${id}`, {
    signal,
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  const payload = (await response.json().catch(() => null)) as
    | LibroEnvelope
    | null;

  if (!response.ok || !payload?.ok || !payload.data) {
    throw new Error(
      payload?.error ?? `No se pudo cargar el libro (HTTP ${response.status}).`,
    );
  }

  return payload.data;
}

export type CatalogoEventoTipo = "view_libro" | "add_to_cart" | "add_favorito" | "checkout";

function getCatalogoSessionId(): string {
  if (typeof window === "undefined") return "";
  const key = "vargas_catalogo_sid";
  let sid = window.localStorage.getItem(key);
  if (!sid) {
    sid = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    window.localStorage.setItem(key, sid);
  }
  return sid;
}

export function trackCatalogoEvento(
  tipo: CatalogoEventoTipo,
  libroId?: number,
  meta?: Record<string, string | number | boolean>,
): void {
  if (typeof window === "undefined") return;
  const session = getCatalogoSessionId();
  const payload = JSON.stringify({ tipo, libro_id: libroId ?? null, meta: meta ?? {}, sesion: session });
  const headers = { "Content-Type": "application/json", "X-Catalog-Session": session };
  try {
    if (typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function") {
      const blob = new Blob([payload], { type: "application/json" });
      const ok = navigator.sendBeacon("/api/catalogo/eventos", blob);
      if (ok) return;
    }
  } catch {
    // fallback a fetch
  }
  void fetch("/api/catalogo/eventos", {
    method: "POST",
    headers,
    body: payload,
    keepalive: true,
  }).catch(() => {});
}


export async function fetchRecomendaciones(
  id: number,
  favoritos: number[],
  signal?: AbortSignal,
): Promise<LibroPublico[]> {
  const params = new URLSearchParams();

  if (favoritos.length > 0) {
    params.set("favoritos", favoritos.join(","));
  }

  const query = params.toString();
  const response = await fetch(
    `/api/catalogo/libros/${id}/recomendaciones${query ? `?${query}` : ""}`,
    {
      signal,
      headers: { Accept: "application/json" },
      cache: "no-store",
    },
  );
  const payload = (await response.json().catch(() => null)) as
    | CatalogoEnvelope
    | null;

  if (!response.ok || !payload?.ok) {
    throw new Error(
      payload?.error ??
        `No se pudieron cargar las recomendaciones (HTTP ${response.status}).`,
    );
  }

  return payload.data ?? [];
}

export type CheckoutPublicoItem = {
  libro_id: number;
  cantidad: number;
  esquineros: boolean;
  cantos_pintados: boolean;
};

export type CheckoutPublicoPayload = {
  nombre: string;
  telefono: string;
  provincia: string;
  municipio: string;
  direccion: string;
  calle: string;
  entre_calles: string;
  edificio: string;
  apto_o_casa: string;
  es_edificio: boolean;
  tipo_entrega: 'DOMICILIO_PROPIO' | 'DOMICILIO_OTRO' | 'LOCAL';
  entrega_otra_persona: boolean;
  nombre_receptor: string;
  telefono_receptor: string;
  direccion_receptor: string;
  notas: string;
  mensaje_cliente: string;
  items: CheckoutPublicoItem[];
};

export type CheckoutPublicoResultado = {
  pedido_ids: number[];
  total_cup: number;
  estado?: string;
};

type CheckoutEnvelope = {
  ok?: boolean;
  data?: CheckoutPublicoResultado;
  error?: string;
};

export async function crearPedidoPublico(
  payload: CheckoutPublicoPayload,
  signal?: AbortSignal,
): Promise<CheckoutPublicoResultado> {
  const response = await fetch("/api/catalogo/checkout", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
    signal,
    cache: "no-store",
  });
  const data = (await response.json().catch(() => null)) as
    | CheckoutEnvelope
    | null;

  if (!response.ok || !data?.ok || !data.data) {
    throw new Error(
      data?.error ??
        `No se pudo registrar el pedido (HTTP ${response.status}).`,
    );
  }

  return data.data;
}
