export type OficinaRol = "CEO" | "CFO" | "COO" | "CMO";

export type OficinaPrioridad = "alta" | "media" | "baja";

export type OficinaAgente = {
  rol: OficinaRol;
  mensaje: string;
  prioridad: OficinaPrioridad;
};

export type OficinaModo = "ia" | "fallback";

export type OficinaRespuestaChat = {
  rol: OficinaRol;
  mensaje: string;
  modo?: OficinaModo;
  error_ia?: string | null;
  error_detalle?: string | null;
};

export type OficinaHistorialItem = {
  role: "user" | "assistant";
  content: string;
  rol?: OficinaRol;
};
