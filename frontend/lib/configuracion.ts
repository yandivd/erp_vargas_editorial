import { apiFetch } from "@/lib/api";

export type ParametroAdmin = {
  clave: string;
  valor: number;
  descripcion: string;
  fecha_actualizacion: string;
};

export type ParametroEditable = {
  clave: string;
  valor: string;
  descripcion: string;
};

export type BannerAdmin = {
  id: number;
  titulo: string;
  imagen: string;
  imagen_url: string;
  activo: boolean;
  orden: number;
};

export type BannerInput = {
  titulo: string;
  imagen_url: string;
  activo: boolean;
  orden: string;
};

export type TemaCatalogo = "navidad" | "halloween" | "ninguno";

export type AcabadosConfig = {
  esquineros: boolean;
  cantos_pintados: boolean;
  esquineros_configurado?: boolean;
  cantos_pintados_configurado?: boolean;
  esquineros_stock_bajo?: boolean;
};

export type CatalogoConfig = {
  habilitado: boolean;
  mensaje: string;
};

export type ConsejoAdmin = {
  id: number;
  texto: string;
  activo: boolean;
  orden: number;
};

export type ConsejoInput = {
  texto: string;
  activo: boolean;
  orden: string;
};

export async function fetchParametros(): Promise<ParametroAdmin[]> {
  const data = await apiFetch<{ parametros: ParametroAdmin[] }>("configuracion/parametros/");
  return data.parametros ?? [];
}

export async function guardarParametros(
  parametros: ParametroEditable[],
): Promise<string[]> {
  const data = await apiFetch<{ guardados: string[] }>("configuracion/parametros/", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ parametros }),
  });
  return data.guardados ?? [];
}

export async function fetchBannersAdmin(): Promise<BannerAdmin[]> {
  const data = await apiFetch<{ banners: BannerAdmin[] }>("configuracion/banners/?todos=1");
  return data.banners ?? [];
}

export async function crearBanner(banner: BannerInput): Promise<BannerAdmin> {
  const data = await apiFetch<{ banner: BannerAdmin }>("configuracion/banners/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(banner),
  });
  return data.banner;
}

export async function guardarBanner(id: number, banner: BannerInput): Promise<BannerAdmin> {
  const data = await apiFetch<{ banner: BannerAdmin }>(`configuracion/banners/${id}/`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(banner),
  });
  return data.banner;
}

export async function eliminarBanner(id: number): Promise<void> {
  await apiFetch(`configuracion/banners/${id}/`, { method: "DELETE" });
}

export async function fetchTemaCatalogo(): Promise<TemaCatalogo> {
  const data = await apiFetch<{ tema: TemaCatalogo }>("configuracion/decoracion/");
  return ["navidad", "halloween", "ninguno"].includes(data.tema) ? data.tema : "navidad";
}

export async function guardarTemaCatalogo(tema: TemaCatalogo): Promise<void> {
  await apiFetch("configuracion/decoracion/", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tema }),
  });
}

export async function fetchAcabadosConfig(): Promise<AcabadosConfig> {
  const data = await apiFetch<AcabadosConfig>("configuracion/acabados/");
  return {
    esquineros: data?.esquineros !== false,
    cantos_pintados: data?.cantos_pintados !== false,
    esquineros_configurado: data?.esquineros_configurado !== false,
    cantos_pintados_configurado: data?.cantos_pintados_configurado !== false,
    esquineros_stock_bajo: Boolean(data?.esquineros_stock_bajo),
  };
}

export async function guardarAcabadosConfig(config: AcabadosConfig): Promise<AcabadosConfig> {
  await apiFetch("configuracion/acabados/", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      esquineros: config.esquineros,
      cantos_pintados: config.cantos_pintados,
    }),
  });
  return fetchAcabadosConfig();
}

export async function fetchAcabadosConfigPublic(signal?: AbortSignal): Promise<AcabadosConfig> {
  try {
    const res = await fetch("/api/catalogo/acabados", { signal, cache: "no-store", headers: { Accept: "application/json" } });
    const payload = await res.json().catch(() => null);
    if (!res.ok || !payload?.ok) return { esquineros: true, cantos_pintados: false, esquineros_stock_bajo: false };
    const d = payload.data || {};
    return {
      esquineros: d.esquineros !== false,
      cantos_pintados: d.cantos_pintados !== false,
      esquineros_stock_bajo: Boolean(d.esquineros_stock_bajo),
    };
  } catch {
    return { esquineros: true, cantos_pintados: false, esquineros_stock_bajo: false };
  }
}

export async function fetchCatalogoConfig(): Promise<CatalogoConfig> {
  const data = await apiFetch<CatalogoConfig>("configuracion/catalogo/");
  return {
    habilitado: data?.habilitado !== false,
    mensaje: typeof data?.mensaje === "string" && data.mensaje.trim() ? data.mensaje : "Hoy estamos cerrados. Pero pronto volveremos. Gracias.",
  };
}

export async function guardarCatalogoConfig(config: CatalogoConfig): Promise<void> {
  await apiFetch("configuracion/catalogo/", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(config),
  });
}

export async function fetchConsejosAdmin(): Promise<ConsejoAdmin[]> {
  const data = await apiFetch<{ consejos: ConsejoAdmin[] }>("configuracion/consejos/?todos=1");
  return data.consejos ?? [];
}

export async function crearConsejo(consejo: ConsejoInput): Promise<ConsejoAdmin> {
  const data = await apiFetch<{ consejo: ConsejoAdmin }>("configuracion/consejos/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(consejo),
  });
  return data.consejo;
}

export async function guardarConsejo(id: number, consejo: ConsejoInput): Promise<ConsejoAdmin> {
  const data = await apiFetch<{ consejo: ConsejoAdmin }>(`configuracion/consejos/${id}/`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(consejo),
  });
  return data.consejo;
}

export async function eliminarConsejo(id: number): Promise<void> {
  await apiFetch(`configuracion/consejos/${id}/`, { method: "DELETE" });
}

export type DbEditorModelo =
  | "pedido"
  | "movimiento_caja"
  | "movimiento_inventario"
  | "servicio_externo";

export type DbEditorRegistro = Record<string, string | number | boolean | null>;

export async function fetchDbEditor(
  modelo: DbEditorModelo,
  q: string,
): Promise<DbEditorRegistro[]> {
  const params = new URLSearchParams({ modelo });
  if (q.trim()) {
    params.set("q", q.trim());
  }
  const data = await apiFetch<{ registros: DbEditorRegistro[] }>(
    `configuracion/db-editor/?${params.toString()}`,
  );
  return data.registros ?? [];
}

export async function anularRegistro(
  modelo: DbEditorModelo,
  id: number,
): Promise<void> {
  await apiFetch("configuracion/db-editor/anular/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ modelo, id }),
  });
}
