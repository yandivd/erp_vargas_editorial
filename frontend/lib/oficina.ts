export type OficinaRol = "CEO" | "CFO" | "COO" | "CMO";

export type OficinaPrioridad = "alta" | "media" | "baja";

export type OficinaAgente = {
  rol: OficinaRol;
  mensaje: string;
  prioridad: OficinaPrioridad;
};

export type OficinaRespuestaChat = {
  rol: OficinaRol;
  mensaje: string;
};

export type OficinaHistorialItem = {
  role: "user" | "assistant";
  content: string;
  rol?: OficinaRol;
};
