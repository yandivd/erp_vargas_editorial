"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  Check,
  CheckCircle2,
  Copy,
  CreditCard,
  Loader2,
  Lock,
  MapPin,
  MessageCircle,
  Package,
  ShieldCheck,
  ShoppingCart,
  Truck,
  User,
  Users,
  X,
} from "lucide-react";
import CatalogoNavbar from "@/components/catalogos/CatalogoNavbar";
import { fetchCatalogoLibro, crearPedidoPublico, trackCatalogoEvento, type LibroPublico } from "@/lib/catalogos";
import { urlWhatsApp } from "@/lib/contacto";
import { money } from "@/lib/format";
import { PROVINCIAS, municipiosDe } from "@/lib/lugares";
import {
  costoMensajeriaDe,
  fetchTarifasMensajeria,
  setTarifasMensajeria,
} from "@/lib/mensajeria";
import { escribirCarrito, precioItemCup, sanitizarCarritoPorConfig, useCarrito, useFavoritos } from "@/lib/tienda";
import { fetchAcabadosConfigPublic, type AcabadosConfig } from "@/lib/configuracion";

const DIRECCION_LOCAL = "Calle 55 e/ 40 y 42 No 4008 Artemisa, Artemisa";
const DATOS_CLIENTE_KEY = "datos_cliente_vargas_v2";

type DireccionForm = {
  calle: string;
  entreCalle1: string;
  entreCalle2: string;
  esEdificio: boolean;
  edificio: string;
  aptoOCasa: string;
};

type TipoEntrega = "DOMICILIO_PROPIO" | "DOMICILIO_OTRO" | "LOCAL";

type Formulario = DireccionForm & {
  nombre: string;
  telefono: string;
  telefonoAlternativo: string;
  provincia: string;
  municipio: string;
  notas: string;
  tipoEntrega: TipoEntrega;
  nombreReceptor: string;
  telefonoReceptor: string;
  receptorCalle: string;
  receptorEntreCalle1: string;
  receptorEntreCalle2: string;
  receptorEsEdificio: boolean;
  receptorEdificio: string;
  receptorAptoOCasa: string;
};

const FORMULARIO_INICIAL: Formulario = {
  nombre: "",
  telefono: "",
  telefonoAlternativo: "",
  provincia: "",
  municipio: "",
  calle: "",
  entreCalle1: "",
  entreCalle2: "",
  esEdificio: false,
  edificio: "",
  aptoOCasa: "",
  notas: "",
  tipoEntrega: "DOMICILIO_PROPIO",
  nombreReceptor: "",
  telefonoReceptor: "",
  receptorCalle: "",
  receptorEntreCalle1: "",
  receptorEntreCalle2: "",
  receptorEsEdificio: false,
  receptorEdificio: "",
  receptorAptoOCasa: "",
};

function leerDatosCliente(): Partial<Formulario> {
  try {
    const guardados = window.localStorage.getItem(DATOS_CLIENTE_KEY);
    if (!guardados) return {};
    const d = JSON.parse(guardados) as Record<string, unknown>;
    const out: Partial<Formulario> = {};
    const strKeys: (keyof Formulario)[] = ["nombre", "telefono", "telefonoAlternativo", "provincia", "municipio", "calle", "entreCalle1", "entreCalle2", "edificio", "aptoOCasa", "notas", "nombreReceptor", "telefonoReceptor", "receptorCalle", "receptorEntreCalle1", "receptorEntreCalle2", "receptorEdificio", "receptorAptoOCasa"];
    strKeys.forEach((k) => { const v = d[k]; if (typeof v === "string") (out as Record<string, unknown>)[k] = v; });
    (["esEdificio", "receptorEsEdificio"] as const).forEach((k) => { const v = d[k]; if (typeof v === "boolean") (out as Record<string, unknown>)[k] = v; });
    if (d.tipoEntrega === "DOMICILIO_PROPIO" || d.tipoEntrega === "DOMICILIO_OTRO" || d.tipoEntrega === "LOCAL") out.tipoEntrega = d.tipoEntrega;
    if (!out.tipoEntrega) {
      if (d.recogerEnLocal === true) out.tipoEntrega = "LOCAL";
      else if (d.entregaOtraPersona === true) out.tipoEntrega = "DOMICILIO_OTRO";
    }
    return out;
  } catch {
    return {};
  }
}

function guardarDatosCliente(formulario: Formulario) {
  const datos: Formulario = {
    ...formulario,
    nombre: formulario.nombre.trim(),
    telefono: formulario.telefono.trim(),
    telefonoAlternativo: formulario.telefonoAlternativo.trim(),
    calle: formulario.calle.trim(),
    entreCalle1: formulario.entreCalle1.trim(),
    entreCalle2: formulario.entreCalle2.trim(),
    edificio: formulario.edificio.trim(),
    aptoOCasa: formulario.aptoOCasa.trim(),
    notas: formulario.notas.trim(),
    nombreReceptor: formulario.nombreReceptor.trim(),
    telefonoReceptor: formulario.telefonoReceptor.trim(),
    receptorCalle: formulario.receptorCalle.trim(),
    receptorEntreCalle1: formulario.receptorEntreCalle1.trim(),
    receptorEntreCalle2: formulario.receptorEntreCalle2.trim(),
    receptorEdificio: formulario.receptorEdificio.trim(),
    receptorAptoOCasa: formulario.receptorAptoOCasa.trim(),
  };
  try { window.localStorage.setItem(DATOS_CLIENTE_KEY, JSON.stringify(datos)); } catch { return; }
}

type DirInput = { calle: string; entreCalle1: string; entreCalle2: string; esEdificio: boolean; edificio: string; aptoOCasa: string };
function construirDireccion(d: DirInput): string {
  const partes: string[] = [];
  if (d.calle.trim()) partes.push(`Calle ${d.calle.trim()}`);
  const e1 = d.entreCalle1.trim(); const e2 = d.entreCalle2.trim();
  if (e1 && e2) partes.push(`e/ ${e1} y ${e2}`);
  else if (e1 || e2) partes.push(`e/ ${e1 || e2}`);
  if (d.esEdificio && d.edificio.trim()) partes.push(`Edif. ${d.edificio.trim()}`);
  if (d.aptoOCasa.trim()) partes.push(`${d.esEdificio ? "Apto" : "Casa"} ${d.aptoOCasa.trim()}`);
  return partes.join(", ");
}

function construirDireccionEstructurada(f: Formulario): string {
  if (f.tipoEntrega === "LOCAL") return DIRECCION_LOCAL;
  return construirDireccion(f);
}


const PASOS = [
  { id: 1, label: "Cliente", icon: User },
  { id: 2, label: "Entrega", icon: Truck },
  { id: 3, label: "Pago", icon: CreditCard },
  { id: 4, label: "Confirmar", icon: CheckCircle2 },
] as const;

type StepperProps = { pasoActual: number; maxPaso: number; irAPaso: (n: number) => void };

function Stepper({ pasoActual, maxPaso, irAPaso }: StepperProps) {
  return (
    <div className="mx-auto mb-8 max-w-3xl">
      <div className="flex items-center">
        {PASOS.map((paso, idx) => {
          const Icon = paso.icon;
          const completado = pasoActual > paso.id;
          const activo = pasoActual === paso.id;
          const disponible = paso.id <= maxPaso;
          return (
            <div key={paso.id} className="flex flex-1 items-center">
              <button
                type="button"
                onClick={() => disponible && irAPaso(paso.id)}
                className={`group flex flex-col items-center gap-2 ${disponible ? "cursor-pointer" : "cursor-default"}`}
              >
                <span
                  className={`flex h-10 w-10 items-center justify-center rounded-full border-2 text-sm font-bold transition ${
                    completado
                      ? "border-violet-600 bg-violet-600 text-white"
                      : activo
                        ? "border-violet-600 bg-violet-600 text-white shadow-[0_0_0_4px_rgba(124,58,237,0.15)]"
                        : "border-slate-300 bg-white text-slate-400"
                  }`}
                >
                  {completado ? <Check className="h-5 w-5" /> : <Icon className="h-5 w-5" />}
                </span>
                <span className={`text-xs font-semibold ${activo || completado ? "text-violet-700" : "text-slate-400"}`}>
                  {paso.label}
                </span>
              </button>
              {idx < PASOS.length - 1 ? (
                <div className={`mx-2 mb-6 h-0.5 flex-1 rounded ${pasoActual > paso.id ? "bg-violet-500" : "bg-slate-200"}`} />
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function CheckoutPage() {
  const carritoItems = useCarrito();
  const favoritos = useFavoritos();
  const [acabadosConfig, setAcabadosConfig] = useState<AcabadosConfig>({ esquineros: true, cantos_pintados: true });
  const items = useMemo(() => sanitizarCarritoPorConfig(carritoItems, acabadosConfig), [carritoItems, acabadosConfig]);
  const [libros, setLibros] = useState<Record<number, LibroPublico>>({});
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formulario, setFormulario] = useState<Formulario>(FORMULARIO_INICIAL);
  const [formError, setFormError] = useState<string | null>(null);
  const [enviado, setEnviado] = useState(false);
  const [mostrarAclaraciones, setMostrarAclaraciones] = useState(false);
  const [aceptoCondiciones, setAceptoCondiciones] = useState(false);
  const [tarifasVersion, setTarifasVersion] = useState(0);
  const [pasoActual, setPasoActual] = useState(1);
  const [maxPaso, setMaxPaso] = useState(1);
  const [moneda, setMoneda] = useState<"CUP" | "USD">("CUP");
  const [cupon, setCupon] = useState("");
  const [cuponAplicado, setCuponAplicado] = useState<string | null>(null);

  useEffect(() => {
    queueMicrotask(() => {
      const datos = leerDatosCliente();
      if (Object.keys(datos).length > 0) {
        setFormulario((actual) => ({ ...actual, ...datos }));
      }
    });
  }, []);

  useEffect(() => {
    if (!mostrarAclaraciones) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setMostrarAclaraciones(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mostrarAclaraciones]);

  useEffect(() => {
    const c = new AbortController();
    fetchTarifasMensajeria(c.signal)
      .then((tarifas) => {
        setTarifasMensajeria(tarifas);
        setTarifasVersion((v) => v + 1);
      })
      .catch(() => undefined);
    fetchAcabadosConfigPublic(c.signal).then(setAcabadosConfig);
    return () => c.abort();
  }, []);

  useEffect(() => {
    if (carritoItems.length === 0) return;
    const saneado = sanitizarCarritoPorConfig(carritoItems, acabadosConfig);
    if (JSON.stringify(saneado) !== JSON.stringify(carritoItems)) escribirCarrito(saneado);
  }, [acabadosConfig, carritoItems]);

  useEffect(() => {
    const ids = Array.from(new Set(items.map((item) => item.libroId)));
    const controller = new AbortController();
    let cancelado = false;
    async function cargarLibros() {
      if (ids.length === 0) {
        setLibros({});
        setCargando(false);
        return;
      }
      setCargando(true);
      setError(null);
      try {
        const resultados = await Promise.all(
          ids.map((id) => fetchCatalogoLibro(id, controller.signal).catch(() => null)),
        );
        if (cancelado) return;
        const mapa: Record<number, LibroPublico> = {};
        resultados.forEach((libro) => { if (libro) mapa[libro.id] = libro; });
        setLibros(mapa);
      } catch (requestError: unknown) {
        if (cancelado || controller.signal.aborted) return;
        setError(requestError instanceof Error ? requestError.message : "No se pudieron cargar los libros de la cesta.");
      } finally {
        if (!cancelado) setCargando(false);
      }
    }
    cargarLibros();
    return () => { cancelado = true; controller.abort(); };
  }, [items]);

  const total = useMemo(
    () =>
      items.reduce((acumulado, item) => {
        const libro = libros[item.libroId];
        return libro ? acumulado + precioItemCup(libro, item) * item.cantidad : acumulado;
      }, 0),
    [items, libros],
  );

  const costoMensajeria = useMemo(
    () => (tarifasVersion >= 0 ? costoMensajeriaDe(formulario.municipio, formulario.provincia) : 0),
    [formulario.municipio, formulario.provincia, tarifasVersion],
  );

  const costoMensajeriaFinal = formulario.tipoEntrega === "LOCAL" ? 0 : costoMensajeria;
  const totalAPagar = total + costoMensajeriaFinal;

  const faltanLibros = useMemo(() => items.some((item) => !libros[item.libroId]), [items, libros]);
  const hayNoDisponibles = useMemo(() => items.some((item) => { const libro = libros[item.libroId]; return Boolean(libro && !libro.disponible); }), [items, libros]);
  const municipios = useMemo(() => municipiosDe(formulario.provincia), [formulario.provincia]);

  function actualizarCampo<K extends keyof Formulario>(campo: K, valor: Formulario[K]) {
    setFormulario((actual) => ({ ...actual, [campo]: valor }));
  }

  function handleProvinciaChange(valor: string) {
    setFormulario((actual) => ({ ...actual, provincia: valor, municipio: "" }));
  }

  function validarPaso1(): string | null {
    if (!formulario.nombre.trim()) return "El nombre completo es obligatorio.";
    if (!formulario.telefono.trim()) return "El teléfono/WhatsApp es obligatorio.";
    return null;
  }

  function validarPaso2(): string | null {
    const esLocal = formulario.tipoEntrega === "LOCAL";
    const esOtro = formulario.tipoEntrega === "DOMICILIO_OTRO";
    if (esLocal) return null;
    if (!formulario.provincia || !formulario.municipio) return "Selecciona provincia y municipio.";
    if (!formulario.calle.trim() || !formulario.entreCalle1.trim() || !formulario.entreCalle2.trim() || !formulario.aptoOCasa.trim()) {
      return "Completa la dirección de entrega (calle, entre calles y número).";
    }
    if (formulario.esEdificio && !formulario.edificio.trim()) return "Indica el nombre/número del edificio.";
    if (esOtro && (!formulario.nombreReceptor.trim() || !formulario.telefonoReceptor.trim())) {
      return "Completa los datos de quien recibe.";
    }
    return null;
  }

  function irSiguiente() {
    setFormError(null);
    if (pasoActual === 1) {
      const err = validarPaso1();
      if (err) { setFormError(err); return; }
      guardarDatosCliente(formulario);
    }
    if (pasoActual === 2) {
      const err = validarPaso2();
      if (err) { setFormError(err); return; }
      guardarDatosCliente(formulario);
    }
    const siguiente = Math.min(4, pasoActual + 1);
    setPasoActual(siguiente);
    setMaxPaso((m) => Math.max(m, siguiente));
  }

  function irAtras() {
    setFormError(null);
    setPasoActual((p) => Math.max(1, p - 1));
  }

  function irAPaso(n: number) {
    if (n <= maxPaso) { setFormError(null); setPasoActual(n); }
  }

  function construirMensaje(): string {
    const lineas = items.map((item, index) => {
      const libro = libros[item.libroId];
      const acabados = [item.esquineros ? "esquineros" : null, item.cantosPintados ? "cantos pintados, esquineros" : null]
        .filter((valor): valor is string => valor !== null)
        .join(", ");
      const subtotal = libro ? precioItemCup(libro, item) * item.cantidad : 0;
      return `${index + 1}. ${libro?.titulo ?? `Libro #${item.libroId}`} x${item.cantidad}${acabados ? ` (${acabados})` : ""} - ${money(subtotal, "CUP")}`;
    });
    const anticipo = Math.round(total / 2);
    const saldoLibros = total - anticipo;
    const dir = construirDireccionEstructurada(formulario);
    const esLocal = formulario.tipoEntrega === "LOCAL";
    const esOtro = formulario.tipoEntrega === "DOMICILIO_OTRO";
    return [
      "Hola Vargas Editorial, quiero confirmar este pedido:",
      "",
      ...lineas,
      "",
      `Subtotal de libros: ${money(total, "CUP")}`,
      `Anticipo (50% libros): ${money(anticipo, "CUP")}`,
      `Saldo en entrega (50% libros): ${money(saldoLibros, "CUP")}`,
      esLocal ? "Mensajería: No aplica (recoge en el local)" : `Mensajería: ${money(costoMensajeria, "CUP")}`,
      `Total a pagar: ${money(totalAPagar, "CUP")}`,
      "",
      `Nombre: ${formulario.nombre.trim()}`,
      `Teléfono: ${formulario.telefono.trim()}`,
      ...(formulario.telefonoAlternativo.trim() ? [`Teléfono alternativo: ${formulario.telefonoAlternativo.trim()}`] : []),
      ...(esLocal
        ? ["Entrega: Recoger en el local", `Dirección del local: ${DIRECCION_LOCAL}`]
        : [`Provincia: ${formulario.provincia}`, `Municipio: ${formulario.municipio}`, `Dirección: ${dir}`]),
      ...(esOtro && !esLocal
        ? ["", "Entregar a:", `Receptor: ${formulario.nombreReceptor.trim()}`, `Teléfono receptor: ${formulario.telefonoReceptor.trim()}`]
        : []),
      formulario.notas.trim() ? `Notas: ${formulario.notas.trim()}` : null,
    ].filter((linea): linea is string => linea !== null).join("\n");
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pasoActual < 4) { irSiguiente(); return; }
    if (items.length === 0) { setFormError("Tu cesta está vacía."); return; }
    if (cargando) { setFormError("Espera a que terminemos de cargar los libros."); return; }
    if (faltanLibros) { setFormError("No pudimos cargar todos los libros de la cesta. Vuelve a intentarlo."); return; }
    if (hayNoDisponibles) { setFormError("Algunos libros están agotados. Vuelve a la cesta y quítalos para continuar."); return; }
    const err1 = validarPaso1();
    const err2 = validarPaso2();
    if (err1) { setPasoActual(1); setFormError(err1); return; }
    if (err2) { setPasoActual(2); setFormError(err2); return; }
    if (!aceptoCondiciones) { setFormError("Debes aceptar las condiciones de encargo para continuar."); return; }
    guardarDatosCliente(formulario);
    setFormError(null);
    void handleConfirmarWhatsApp();
  }

  const [creandoPedido, setCreandoPedido] = useState(false);
  const [pedidoCreado, setPedidoCreado] = useState<{ ids: number[]; total: number; waUrl: string; mensaje: string; waBloqueado: boolean } | null>(null);
  const [copiado, setCopiado] = useState(false);

  async function copiarMensaje(texto: string) {
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 2500);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = texto;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      try { document.execCommand("copy"); setCopiado(true); window.setTimeout(() => setCopiado(false), 2500); }
      finally { document.body.removeChild(ta); }
    }
  }

  async function handleConfirmarWhatsApp() {
    if (creandoPedido) return;
    setCreandoPedido(true);
    setFormError(null);
    const mensaje = construirMensaje();
    const waUrl = urlWhatsApp(mensaje);
    const waWin = window.open("", "_blank");
    try {
      const esLocal = formulario.tipoEntrega === "LOCAL";
      const esOtro = formulario.tipoEntrega === "DOMICILIO_OTRO";
      const dir = esLocal ? DIRECCION_LOCAL : construirDireccionEstructurada(formulario);
      const entreCalles = [formulario.entreCalle1.trim(), formulario.entreCalle2.trim()].filter(Boolean).join(" y ");
      const payload = {
        nombre: formulario.nombre.trim(),
        telefono: formulario.telefono.trim(),
        provincia: esLocal ? "" : formulario.provincia,
        municipio: esLocal ? "" : formulario.municipio,
        direccion: dir,
        calle: esLocal ? "" : formulario.calle.trim(),
        entre_calles: esLocal ? "" : entreCalles,
        edificio: esLocal || !formulario.esEdificio ? "" : formulario.edificio.trim(),
        apto_o_casa: esLocal ? "" : formulario.aptoOCasa.trim(),
        es_edificio: !esLocal && formulario.esEdificio,
        tipo_entrega: formulario.tipoEntrega,
        entrega_otra_persona: esOtro,
        nombre_receptor: esOtro ? formulario.nombreReceptor.trim() : "",
        telefono_receptor: esOtro ? formulario.telefonoReceptor.trim() : "",
        direccion_receptor: esOtro ? dir : "",
        notas: [formulario.notas.trim(), formulario.telefonoAlternativo.trim() ? `Tel. alternativo: ${formulario.telefonoAlternativo.trim()}` : ""].filter(Boolean).join(" | "),
        mensaje_cliente: mensaje,
        items: items.map((item) => ({
          libro_id: item.libroId,
          cantidad: item.cantidad,
          esquineros: item.esquineros,
          cantos_pintados: item.cantosPintados,
        })),
      };
      const data = await crearPedidoPublico(payload);
      let waBloqueado = !waWin || waWin.closed;
      if (waWin && !waWin.closed) {
        try { waWin.location.href = waUrl; } catch { waBloqueado = true; try { waWin.close(); } catch { /* ignore */ } }
      }
      trackCatalogoEvento("checkout", undefined, { pedido_ids: (data.pedido_ids || []).join(","), total: Number(data.total_cup || totalAPagar), items: items.length });
      setPedidoCreado({ ids: data.pedido_ids || [], total: Number(data.total_cup || totalAPagar), waUrl, mensaje, waBloqueado });
      setEnviado(true);
      setMostrarAclaraciones(false);
      escribirCarrito([]);
    } catch (e: unknown) {
      if (waWin && !waWin.closed) waWin.close();
      setFormError(e instanceof Error ? e.message : "No se pudo registrar el pedido.");
      setMostrarAclaraciones(false);
    } finally {
      setCreandoPedido(false);
    }
  }

  const inputClass = "w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-ink outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-100";
  const labelClass = "mb-1 block text-sm font-semibold text-ink";

  return (
    <>
      <CatalogoNavbar
        query=""
        onQueryChange={() => undefined}
        seccion="catalogo"
        onSeccionChange={() => undefined}
        onCarritoClick={() => undefined}
        favoritosCount={favoritos.length}
        carritoCount={items.reduce((sum, item) => sum + item.cantidad, 0)}
      />
      <div className="min-h-screen bg-[#f7f7fb]">
        <div className="mx-auto max-w-7xl px-4 py-6 md:px-8 md:py-8">
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <Link href="/catalogo" className="inline-flex items-center gap-2 text-sm font-semibold text-slate-600 transition hover:text-violet-700">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Volver a la tienda
            </Link>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
                <BadgeCheck className="h-3.5 w-3.5" /> Satisfacción garantizada
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-200 bg-violet-50 px-3 py-1 text-xs font-semibold text-violet-700">
                <Users className="h-3.5 w-3.5" /> 395+ clientes satisfechos
              </span>
            </div>
          </div>

          <div className="mb-6 overflow-hidden rounded-2xl border border-violet-200 bg-gradient-to-r from-violet-600 to-fuchsia-600 px-5 py-4 text-white shadow-sm">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white/20">
                  <ShieldCheck className="h-5 w-5" />
                </span>
                <div>
                  <p className="text-sm font-extrabold sm:text-base">Atención: este pedido es por encargo</p>
                  <p className="mt-0.5 text-xs text-violet-100 sm:text-sm">Se confecciona bajo pedido. El pago se coordina por WhatsApp.</p>
                </div>
              </div>
              <button type="button" onClick={() => setMostrarAclaraciones(true)} className="inline-flex items-center justify-center rounded-xl bg-white px-4 py-2 text-sm font-bold text-violet-700 transition hover:bg-violet-50">
                Leer cómo funciona
              </button>
            </div>
          </div>

          <Stepper pasoActual={pasoActual} maxPaso={maxPaso} irAPaso={irAPaso} />

          {error ? <div className="mb-6 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</div> : null}

          {items.length === 0 && !enviado ? (
            <div className="rounded-2xl border border-slate-200 bg-white px-6 py-16 text-center shadow-sm">
              <ShoppingCart className="mx-auto mb-3 h-10 w-10 text-slate-300" />
              <p className="font-semibold text-ink">Tu cesta está vacía.</p>
              <p className="mt-1 text-sm text-muted">Agrega libros antes de confirmar el pedido.</p>
              <Link href="/catalogo" className="mt-5 inline-flex items-center gap-2 rounded-xl bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-violet-700">
                <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Ir al catálogo
              </Link>
            </div>
          ) : (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px] lg:items-start">
              <form className="space-y-5" onSubmit={handleSubmit} noValidate>
                {pasoActual === 1 ? (
                  <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:p-7">
                    <div className="mb-5">
                      <p className="text-xs font-bold uppercase tracking-[0.18em] text-violet-600">Paso 1 de 4</p>
                      <h2 className="mt-1 text-2xl font-extrabold text-ink">Datos del cliente</h2>
                      <p className="mt-1 text-sm text-muted">Usaremos esta información para contactarte y confirmar tu pedido.</p>
                    </div>
                    <div className="space-y-4">
                      <div>
                        <label htmlFor="nombre" className={labelClass}>Nombre completo *</label>
                        <input id="nombre" type="text" value={formulario.nombre} onChange={(e) => actualizarCampo("nombre", e.target.value)} autoComplete="name" className={inputClass} placeholder="Nombre y apellidos" required />
                        <p className="mt-1 text-xs text-muted">Incluye apellidos para diferenciarte de otros clientes.</p>
                      </div>
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div>
                          <label htmlFor="telefono" className={labelClass}>Teléfono / WhatsApp *</label>
                          <input id="telefono" type="tel" value={formulario.telefono} onChange={(e) => actualizarCampo("telefono", e.target.value)} autoComplete="tel" inputMode="tel" placeholder="Ej: 55512345" className={inputClass} required />
                        </div>
                        <div>
                          <label htmlFor="telefonoAlternativo" className={labelClass}>Teléfono alternativo <span className="font-normal text-muted">(opcional)</span></label>
                          <input id="telefonoAlternativo" type="tel" value={formulario.telefonoAlternativo} onChange={(e) => actualizarCampo("telefonoAlternativo", e.target.value)} inputMode="tel" placeholder="Otro número de contacto" className={inputClass} />
                        </div>
                      </div>
                    </div>
                  </section>
                ) : null}

                {pasoActual === 2 ? (
                  <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:p-7">
                    <div className="mb-5">
                      <p className="text-xs font-bold uppercase tracking-[0.18em] text-violet-600">Paso 2 de 4</p>
                      <h2 className="mt-1 text-2xl font-extrabold text-ink">Datos de entrega</h2>
                      <p className="mt-1 text-sm text-muted">Elige cómo recibirás tu pedido e indica la dirección.</p>
                    </div>
                    <div className="space-y-4">
                      <div className="space-y-3">
                        <p className="text-sm font-semibold text-ink">Tipo de entrega *</p>
                        {([
                          { value: "DOMICILIO_PROPIO", title: "Lo recojo yo mismo", desc: "Entregamos en la dirección que indiques.", icon: MapPin },
                          { value: "DOMICILIO_OTRO", title: "Lo recoge otra persona", desc: "Indica la dirección y los datos de quien recibe.", icon: User },
                          { value: "LOCAL", title: "Recoger en el local", desc: "Solo necesitamos tu nombre y teléfono.", icon: Package },
                        ] as const).map((opt) => {
                          const active = formulario.tipoEntrega === opt.value;
                          const Icon = opt.icon;
                          return (
                            <label key={opt.value} className={`flex cursor-pointer items-start gap-3 rounded-2xl border p-4 transition ${active ? "border-violet-400 bg-violet-50/60 ring-1 ring-violet-200" : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"}`}>
                              <input type="radio" name="tipoEntrega" checked={active} onChange={() => { actualizarCampo("tipoEntrega", opt.value); setFormError(null); }} className="mt-1 h-4 w-4 accent-violet-600" />
                              <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${active ? "bg-violet-100 text-violet-700" : "bg-slate-100 text-slate-500"}`}>
                                <Icon className="h-4 w-4" />
                              </span>
                              <span className="min-w-0">
                                <span className="block text-sm font-semibold text-ink">{opt.title}</span>
                                <span className="mt-0.5 block text-xs leading-relaxed text-muted">{opt.desc}</span>
                              </span>
                            </label>
                          );
                        })}
                      </div>

                      {formulario.tipoEntrega !== "LOCAL" ? (
                        <>
                          <div className="grid gap-4 sm:grid-cols-2">
                            <div>
                              <label htmlFor="provincia" className={labelClass}>Provincia *</label>
                              <select id="provincia" value={formulario.provincia} onChange={(e) => handleProvinciaChange(e.target.value)} className={inputClass} required>
                                <option value="">Selecciona una provincia</option>
                                {PROVINCIAS.map((provincia) => (<option key={provincia} value={provincia}>{provincia}</option>))}
                              </select>
                            </div>
                            <div>
                              <label htmlFor="municipio" className={labelClass}>Municipio *</label>
                              <select id="municipio" value={formulario.municipio} onChange={(e) => actualizarCampo("municipio", e.target.value)} disabled={municipios.length === 0} className={`${inputClass} disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400`} required>
                                <option value="">{municipios.length === 0 ? "Selecciona una provincia primero" : "Selecciona un municipio"}</option>
                                {municipios.map((municipio) => (<option key={municipio} value={municipio}>{municipio}</option>))}
                              </select>
                            </div>
                          </div>
                          <div>
                            <label htmlFor="calle" className={labelClass}>Calle *</label>
                            <input id="calle" type="text" value={formulario.calle} onChange={(e) => actualizarCampo("calle", e.target.value)} className={inputClass} required />
                          </div>
                          <div className="grid gap-4 sm:grid-cols-2">
                            <div>
                              <label htmlFor="entreCalle1" className={labelClass}>Entre calle 1 *</label>
                              <input id="entreCalle1" type="text" value={formulario.entreCalle1} onChange={(e) => actualizarCampo("entreCalle1", e.target.value)} className={inputClass} required />
                            </div>
                            <div>
                              <label htmlFor="entreCalle2" className={labelClass}>Entre calle 2 *</label>
                              <input id="entreCalle2" type="text" value={formulario.entreCalle2} onChange={(e) => actualizarCampo("entreCalle2", e.target.value)} className={inputClass} required />
                            </div>
                          </div>
                          <label className="flex items-center gap-2 text-sm font-medium text-ink">
                            <input type="checkbox" checked={formulario.esEdificio} onChange={(e) => actualizarCampo("esEdificio", e.target.checked)} className="h-4 w-4 accent-violet-600" />
                            ¿Es edificio?
                          </label>
                          <div className="grid gap-4 sm:grid-cols-2">
                            {formulario.esEdificio ? (
                              <div>
                                <label htmlFor="edificio" className={labelClass}>Edificio *</label>
                                <input id="edificio" type="text" value={formulario.edificio} onChange={(e) => actualizarCampo("edificio", e.target.value)} className={inputClass} required />
                              </div>
                            ) : null}
                            <div>
                              <label htmlFor="aptoOCasa" className={labelClass}>{formulario.esEdificio ? "Número de apartamento *" : "Número de casa *"}</label>
                              <input id="aptoOCasa" type="text" value={formulario.aptoOCasa} onChange={(e) => actualizarCampo("aptoOCasa", e.target.value)} className={inputClass} required />
                            </div>
                          </div>

                          {formulario.tipoEntrega === "DOMICILIO_OTRO" ? (
                            <div className="space-y-4 rounded-2xl border border-violet-200 bg-violet-50/50 p-4">
                              <p className="text-sm font-semibold text-ink">Datos de quien recibe</p>
                              <div className="grid gap-4 sm:grid-cols-2">
                                <div>
                                  <label htmlFor="nombreReceptor" className={labelClass}>Nombre del receptor *</label>
                                  <input id="nombreReceptor" type="text" value={formulario.nombreReceptor} onChange={(e) => actualizarCampo("nombreReceptor", e.target.value)} className={inputClass} required />
                                </div>
                                <div>
                                  <label htmlFor="telefonoReceptor" className={labelClass}>Teléfono del receptor *</label>
                                  <input id="telefonoReceptor" type="tel" value={formulario.telefonoReceptor} onChange={(e) => actualizarCampo("telefonoReceptor", e.target.value)} className={inputClass} required />
                                </div>
                              </div>
                              <p className="text-xs text-muted">La dirección de entrega indicada arriba es donde recibirá esta persona.</p>
                            </div>
                          ) : null}
                        </>
                      ) : (
                        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-4 text-sm text-emerald-800">
                          <p className="font-semibold">Recogida en el local</p>
                          <p className="mt-1">{DIRECCION_LOCAL}</p>
                        </div>
                      )}

                      <div>
                        <label htmlFor="notas" className={labelClass}>Notas <span className="font-normal text-muted">(opcional)</span></label>
                        <textarea id="notas" value={formulario.notas} onChange={(e) => actualizarCampo("notas", e.target.value)} rows={2} placeholder="Referencias de entrega, horario, etc." className={inputClass} />
                      </div>
                    </div>
                  </section>
                ) : null}

                {pasoActual === 3 ? (
                  <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:p-7">
                    <div className="mb-5">
                      <p className="text-xs font-bold uppercase tracking-[0.18em] text-violet-600">Paso 3 de 4</p>
                      <h2 className="mt-1 text-2xl font-extrabold text-ink">Pago y resumen</h2>
                      <p className="mt-1 text-sm text-muted">Revisa los totales. El pago se coordina por WhatsApp al confirmar.</p>
                    </div>

                    <div className="space-y-5">
                      <div>
                        <p className={labelClass}>Moneda de referencia</p>
                        <div className="grid grid-cols-2 gap-3">
                          {(["CUP", "USD"] as const).map((m) => {
                            const active = moneda === m;
                            return (
                              <button key={m} type="button" onClick={() => setMoneda(m)} className={`rounded-xl border px-4 py-3 text-sm font-semibold transition ${active ? "border-violet-400 bg-violet-50 text-violet-700 ring-1 ring-violet-200" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}>
                                {m === "CUP" ? "CUP (peso cubano)" : "USD (dólar)"}
                              </button>
                            );
                          })}
                        </div>
                        <p className="mt-2 text-xs text-muted">El cobro se realiza en CUP. La referencia en USD es orientativa.</p>
                      </div>

                      <div>
                        <label htmlFor="cupon" className={labelClass}>Cupón de descuento <span className="font-normal text-muted">(opcional)</span></label>
                        <div className="flex gap-2">
                          <input id="cupon" type="text" value={cupon} onChange={(e) => { setCupon(e.target.value); setCuponAplicado(null); }} placeholder="Código de cupón" className={`${inputClass} uppercase`} />
                          <button type="button" onClick={() => { if (cupon.trim()) setCuponAplicado(cupon.trim().toUpperCase()); }} className="shrink-0 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-ink transition hover:bg-slate-50">
                            Aplicar
                          </button>
                        </div>
                        {cuponAplicado ? (
                          <p className="mt-2 text-xs text-amber-700">Cupón &quot;{cuponAplicado}&quot; anotado. Se validará al confirmar el pedido.</p>
                        ) : null}
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                        <p className="text-sm font-bold text-ink">Resumen de totales</p>
                        <div className="mt-3 space-y-2 text-sm">
                          <div className="flex items-center justify-between"><span className="text-muted">Subtotal ({items.reduce((a, i) => a + i.cantidad, 0)} libro{items.reduce((a, i) => a + i.cantidad, 0) === 1 ? "" : "s"})</span><span className="font-medium text-ink">{money(total, "CUP")}</span></div>
                          <div className="flex items-center justify-between"><span className="text-muted">Mensajería</span><span className="font-medium text-ink">{formulario.tipoEntrega === "LOCAL" ? "Recoger en el local" : formulario.municipio ? money(costoMensajeria, "CUP") : "Selecciona un municipio"}</span></div>
                          <div className="flex items-center justify-between border-t border-slate-200 pt-2"><span className="font-semibold text-ink">Total</span><span className="text-lg font-extrabold text-violet-700">{money(totalAPagar, "CUP")}</span></div>
                        </div>
                        <div className="mt-3 grid gap-2 sm:grid-cols-2">
                          <div className="rounded-xl bg-white px-3 py-2">
                            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">A pagar ahora (anticipo 50%)</p>
                            <p className="text-base font-extrabold text-ink">{money(Math.round(total / 2), "CUP")}</p>
                          </div>
                          <div className="rounded-xl bg-white px-3 py-2">
                            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Saldo en entrega</p>
                            <p className="text-base font-extrabold text-ink">{money(total - Math.round(total / 2), "CUP")}</p>
                          </div>
                        </div>
                        <p className="mt-2 text-xs text-muted">El anticipo es el 50% del precio de los libros (no incluye mensajería).</p>
                      </div>

                      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
                        <p className="font-semibold">Política de pago</p>
                        <p className="mt-1 leading-relaxed">Solo la mitad del anticipo puede pagarse por transferencia. La otra parte debe pagarse en efectivo al momento de la entrega{formulario.tipoEntrega === "LOCAL" ? " en el local." : " a la mensajería."}</p>
                      </div>

                      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4">
                        <p className="text-sm font-bold text-ink">Condiciones de encargo</p>
                        <ul className="space-y-2 text-sm leading-relaxed text-muted">
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-500" />El pedido tarda 4 semanas en ser confeccionado.</li>
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-500" />Una vez listo, nos comunicaremos contigo para coordinar la entrega.</li>
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-500" />Solo la mitad del anticipo puede ser por transferencia. La otra parte se paga en efectivo al momento de la entrega.</li>
                        </ul>
                        <label htmlFor="acepto-condiciones-p3" className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                          <input id="acepto-condiciones-p3" type="checkbox" checked={aceptoCondiciones} onChange={(e) => setAceptoCondiciones(e.target.checked)} className="mt-0.5 h-4 w-4 shrink-0 accent-violet-600" />
                          <span className="text-sm font-semibold text-ink">He leído y acepto las condiciones de encargo *</span>
                        </label>
                      </div>
                    </div>
                  </section>
                ) : null}

                {pasoActual === 4 ? (
                  <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:p-7">
                    <div className="mb-5">
                      <p className="text-xs font-bold uppercase tracking-[0.18em] text-violet-600">Paso 4 de 4</p>
                      <h2 className="mt-1 text-2xl font-extrabold text-ink">Confirmar pedido</h2>
                      <p className="mt-1 text-sm text-muted">Revisa tus datos y confirma para enviar el pedido por WhatsApp.</p>
                    </div>

                    <div className="space-y-4">
                      <div className="rounded-2xl border border-slate-200 p-4">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-bold text-ink">Cliente</p>
                          <button type="button" onClick={() => irAPaso(1)} className="text-xs font-semibold text-violet-700 hover:underline">Editar</button>
                        </div>
                        <dl className="mt-2 space-y-1 text-sm">
                          <div className="flex gap-2"><dt className="text-muted">Nombre:</dt><dd className="font-medium text-ink">{formulario.nombre || "—"}</dd></div>
                          <div className="flex gap-2"><dt className="text-muted">Teléfono:</dt><dd className="font-medium text-ink">{formulario.telefono || "—"}</dd></div>
                          {formulario.telefonoAlternativo.trim() ? <div className="flex gap-2"><dt className="text-muted">Tel. alternativo:</dt><dd className="font-medium text-ink">{formulario.telefonoAlternativo}</dd></div> : null}
                        </dl>
                      </div>

                      <div className="rounded-2xl border border-slate-200 p-4">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-bold text-ink">Entrega</p>
                          <button type="button" onClick={() => irAPaso(2)} className="text-xs font-semibold text-violet-700 hover:underline">Editar</button>
                        </div>
                        <dl className="mt-2 space-y-1 text-sm">
                          <div className="flex gap-2"><dt className="text-muted">Modalidad:</dt><dd className="font-medium text-ink">{formulario.tipoEntrega === "LOCAL" ? "Recoger en el local" : formulario.tipoEntrega === "DOMICILIO_OTRO" ? "Lo recoge otra persona" : "Lo recojo yo mismo"}</dd></div>
                          {formulario.tipoEntrega === "LOCAL" ? (
                            <div className="flex gap-2"><dt className="text-muted">Dirección:</dt><dd className="font-medium text-ink">{DIRECCION_LOCAL}</dd></div>
                          ) : (
                            <>
                              <div className="flex gap-2"><dt className="text-muted">Ubicación:</dt><dd className="font-medium text-ink">{[formulario.municipio, formulario.provincia].filter(Boolean).join(", ") || "—"}</dd></div>
                              <div className="flex gap-2"><dt className="text-muted">Dirección:</dt><dd className="font-medium text-ink">{construirDireccionEstructurada(formulario) || "—"}</dd></div>
                              {formulario.tipoEntrega === "DOMICILIO_OTRO" ? (
                                <>
                                  <div className="flex gap-2"><dt className="text-muted">Receptor:</dt><dd className="font-medium text-ink">{formulario.nombreReceptor || "—"}</dd></div>
                                  <div className="flex gap-2"><dt className="text-muted">Tel. receptor:</dt><dd className="font-medium text-ink">{formulario.telefonoReceptor || "—"}</dd></div>
                                </>
                              ) : null}
                            </>
                          )}
                          {formulario.notas.trim() ? <div className="flex gap-2"><dt className="text-muted">Notas:</dt><dd className="font-medium text-ink">{formulario.notas}</dd></div> : null}
                        </dl>
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-bold text-ink">Pago</p>
                          <button type="button" onClick={() => irAPaso(3)} className="text-xs font-semibold text-violet-700 hover:underline">Editar</button>
                        </div>
                        <p className="mt-2 text-sm text-muted">Anticipo a coordinar: <span className="font-bold text-ink">{money(Math.round(total / 2), "CUP")}</span> · Moneda: <span className="font-medium text-ink">{moneda}</span>{cuponAplicado ? <> · Cupón: <span className="font-medium text-ink">{cuponAplicado}</span></> : null}</p>
                      </div>

                      <div className="space-y-3 rounded-2xl border border-amber-200 bg-amber-50 p-4">
                        <p className="text-sm font-bold text-ink">Condiciones de encargo</p>
                        <ul className="space-y-2 text-sm leading-relaxed text-amber-950">
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />El pedido tarda 4 semanas en ser confeccionado.</li>
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />Una vez listo, nos comunicaremos contigo para coordinar la entrega.</li>
                          <li className="flex gap-2"><span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />Solo la mitad del anticipo puede ser por transferencia. La otra parte debe pagarse en efectivo junto con la mensajería (si aplica) al momento de la entrega.</li>
                        </ul>
                        <label htmlFor="acepto-condiciones" className="flex cursor-pointer items-start gap-3 rounded-xl border border-amber-300 bg-white p-3">
                          <input id="acepto-condiciones" type="checkbox" checked={aceptoCondiciones} onChange={(e) => setAceptoCondiciones(e.target.checked)} className="mt-0.5 h-4 w-4 shrink-0 accent-violet-600" />
                          <span className="text-sm font-semibold text-ink">He leído y acepto las condiciones de encargo *</span>
                        </label>
                      </div>
                    </div>
                  </section>
                ) : null}

                {formError ? (
                  <p role="alert" className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{formError}</p>
                ) : null}

                {enviado && pedidoCreado ? (
                  <div className="space-y-3 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-4 text-sm text-emerald-800">
                    <p className="font-semibold">Pedido registrado como <strong>Por Confirmar</strong>{pedidoCreado.ids.length ? ` (#${pedidoCreado.ids.join(", #")})` : ""}.</p>
                    <p>{pedidoCreado.waBloqueado ? "Tu navegador bloqueó la apertura automática. Usa el botón para enviar el mensaje por WhatsApp." : "WhatsApp se abrió para enviar el mensaje."}</p>
                    <div className="flex flex-wrap gap-2">
                      <a href={pedidoCreado.waUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700"><MessageCircle className="h-4 w-4" />Enviar por WhatsApp</a>
                      <button type="button" onClick={() => void copiarMensaje(pedidoCreado.mensaje)} className="inline-flex items-center gap-2 rounded-xl border border-emerald-300 bg-white px-4 py-2 text-sm font-semibold text-emerald-800 transition hover:bg-emerald-100"><Copy className="h-4 w-4" />{copiado ? "Copiado" : "Copiar mensaje"}</button>
                    </div>
                  </div>
                ) : null}

                <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
                  {pasoActual > 1 ? (
                    <button type="button" onClick={irAtras} className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-5 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50">
                      <ArrowLeft className="h-4 w-4" /> Atrás
                    </button>
                  ) : <span />}

                  {pasoActual < 4 ? (
                    <button type="submit" className="inline-flex items-center justify-center gap-2 rounded-xl bg-violet-600 px-6 py-3 text-sm font-bold text-white transition hover:bg-violet-700">
                      Siguiente <ArrowRight className="h-4 w-4" />
                    </button>
                  ) : (
                    <button type="submit" disabled={cargando || faltanLibros || hayNoDisponibles || creandoPedido || !aceptoCondiciones || enviado} className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-6 py-3 text-sm font-bold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300">
                      {creandoPedido ? <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" /> : <MessageCircle className="h-5 w-5" aria-hidden="true" />}
                      {creandoPedido ? "Registrando pedido..." : enviado ? "Pedido enviado" : "Confirmar pedido por WhatsApp"}
                    </button>
                  )}
                </div>
              </form>

              <aside className="space-y-4 lg:sticky lg:top-6">
                <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <h2 className="text-lg font-extrabold text-ink">Resumen del pedido</h2>
                  <div className="mt-4 space-y-3">
                    {cargando ? (
                      <div className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" />Cargando cesta...</div>
                    ) : items.length === 0 ? (
                      <p className="text-sm text-muted">No hay libros en la cesta.</p>
                    ) : (
                      items.map((item) => {
                        const libro = libros[item.libroId];
                        const acabados = [item.esquineros ? "Esquineros" : null, item.cantosPintados ? "Cantos pintados" : null].filter((v): v is string => v !== null);
                        return (
                          <div key={`${item.libroId}-${item.esquineros}-${item.cantosPintados}`} className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3 last:border-0 last:pb-0">
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-ink">{libro?.titulo ?? `Libro #${item.libroId}`}</p>
                              <p className="text-xs text-muted">x{item.cantidad}{acabados.length ? ` · ${acabados.join(", ")}` : ""}</p>
                            </div>
                            <p className="shrink-0 text-sm font-semibold text-ink">{libro ? money(precioItemCup(libro, item) * item.cantidad, "CUP") : "—"}</p>
                          </div>
                        );
                      })
                    )}
                  </div>

                  <div className="mt-4 space-y-2 border-t border-slate-200 pt-4 text-sm">
                    <div className="flex items-center justify-between"><span className="text-muted">Subtotal</span><span className="font-medium text-ink">{money(total, "CUP")}</span></div>
                    <div className="flex items-center justify-between">
                      <span className="text-muted">Mensajería</span>
                      <span className="font-medium text-ink">
                        {formulario.tipoEntrega === "LOCAL" ? "Gratis (recogida)" : formulario.municipio ? money(costoMensajeria, "CUP") : "Según municipio"}
                      </span>
                    </div>
                    <div className="flex items-center justify-between border-t border-slate-200 pt-2">
                      <span className="font-semibold text-ink">Total</span>
                      <span className="text-xl font-extrabold text-violet-700">{money(totalAPagar, "CUP")}</span>
                    </div>
                  </div>

                  <div className="mt-4 rounded-xl bg-violet-50 px-4 py-3">
                    <div className="flex items-center justify-between text-sm">
                      <span className="font-semibold text-violet-900">A pagar ahora (anticipo)</span>
                      <span className="font-extrabold text-violet-700">{money(Math.round(total / 2), "CUP")}</span>
                    </div>
                    <p className="mt-1 text-xs text-violet-700/80">50% de los libros. La mensajería se paga en la entrega.</p>
                  </div>

                  {faltanLibros && !cargando ? <p className="mt-3 text-sm text-red-700">Algunos libros no se pudieron cargar. Vuelve a la cesta.</p> : null}
                  {hayNoDisponibles && !cargando ? <p className="mt-3 text-sm text-amber-700">Hay libros agotados. Vuelve a la cesta y quítalos.</p> : null}
                </section>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex items-start gap-3">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-emerald-600"><Lock className="h-4 w-4" /></span>
                    <div>
                      <p className="text-sm font-semibold text-ink">Compra segura</p>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted">Tu pedido se confirma por WhatsApp directamente con Vargas Editorial. Sin pagos en línea.</p>
                    </div>
                  </div>
                  <Link href="/catalogo" className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50">
                    <ArrowLeft className="h-4 w-4" /> Volver a la tienda
                  </Link>
                </div>
              </aside>
            </div>
          )}
        </div>
      </div>

      {mostrarAclaraciones ? (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/60 p-4 sm:items-center" role="presentation" onClick={() => setMostrarAclaraciones(false)}>
          <div role="dialog" aria-modal="true" aria-labelledby="aclaraciones-title" className="my-auto w-full max-w-lg overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-4">
              <div>
                <h2 id="aclaraciones-title" className="text-lg font-extrabold text-ink">Cómo funciona el pedido por encargo</h2>
                <p className="mt-0.5 text-sm text-muted">Lee las condiciones antes de confirmar.</p>
              </div>
              <button type="button" onClick={() => setMostrarAclaraciones(false)} aria-label="Cerrar" className="rounded-full p-1.5 text-muted transition hover:bg-slate-100 hover:text-ink"><X className="h-5 w-5" aria-hidden="true" /></button>
            </div>
            <div className="space-y-3 px-5 py-4">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <p className="text-base font-bold text-ink">Tiempo de confección</p>
                <p className="mt-1 text-sm leading-relaxed text-muted">El pedido tarda 4 semanas en ser confeccionado.</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <p className="text-base font-bold text-ink">Comunicación</p>
                <p className="mt-1 text-sm leading-relaxed text-muted">Una vez listo, nos comunicaremos contigo para coordinar la entrega.</p>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                <p className="text-base font-bold text-ink">Política de pago</p>
                <p className="mt-1 text-sm leading-relaxed text-amber-900">Solo la mitad del anticipo (50% del pedido) puede ser por transferencia. La otra parte debe pagarse en efectivo junto con la mensajería en caso de requerirla al momento de la entrega.</p>
              </div>
            </div>
            <div className="border-t border-slate-200 px-5 py-4">
              <button type="button" onClick={() => { setMostrarAclaraciones(false); if (pasoActual < 4) { setPasoActual(4); setMaxPaso((m) => Math.max(m, 4)); } }} className="inline-flex w-full items-center justify-center rounded-xl bg-violet-600 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-violet-700">
                Entendido
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
