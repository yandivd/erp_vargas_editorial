"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  Copy,
  Loader2,
  MapPin,
  MessageCircle,
  ShieldCheck,
  ShoppingCart,
  X,
} from "lucide-react";
import CatalogoNavbar from "@/components/catalogos/CatalogoNavbar";
import { fetchCatalogoLibro, crearPedidoPublico, type LibroPublico } from "@/lib/catalogos";
import { urlWhatsApp } from "@/lib/contacto";
import { money } from "@/lib/format";
import { PROVINCIAS, municipiosDe } from "@/lib/lugares";
import {
  costoMensajeriaDe,
  fetchTarifasMensajeria,
  setTarifasMensajeria,
} from "@/lib/mensajeria";
import { escribirCarrito, precioItemCup, precioItemUsd, sanitizarCarritoPorConfig, sanitizarItemPorConfig, useCarrito, useFavoritos } from "@/lib/tienda";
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

type TipoEntrega = 'DOMICILIO_PROPIO' | 'DOMICILIO_OTRO' | 'LOCAL';

type Formulario = DireccionForm & {
  nombre: string;
  telefono: string;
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
    const strKeys: (keyof Formulario)[] = ["nombre","telefono","provincia","municipio","calle","entreCalle1","entreCalle2","edificio","aptoOCasa","notas","nombreReceptor","telefonoReceptor","receptorCalle","receptorEntreCalle1","receptorEntreCalle2","receptorEdificio","receptorAptoOCasa"];
    strKeys.forEach((k) => { if (typeof d[k as string] === "string") (out as any)[k] = d[k as string]; });
    (["esEdificio","receptorEsEdificio"] as const).forEach((k) => { if (typeof d[k] === "boolean") (out as any)[k] = d[k]; });
    if (d.tipoEntrega === 'DOMICILIO_PROPIO' || d.tipoEntrega === 'DOMICILIO_OTRO' || d.tipoEntrega === 'LOCAL') out.tipoEntrega = d.tipoEntrega;
    // compat legado
    if (!out.tipoEntrega) {
      if (d.recogerEnLocal === true) out.tipoEntrega = 'LOCAL';
      else if (d.entregaOtraPersona === true) out.tipoEntrega = 'DOMICILIO_OTRO';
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
  if (f.tipoEntrega === 'LOCAL') return DIRECCION_LOCAL;
  return construirDireccion(f);
}

function construirDireccionReceptor(f: Formulario): string {
  return construirDireccion({
    calle: f.receptorCalle, entreCalle1: f.receptorEntreCalle1, entreCalle2: f.receptorEntreCalle2,
    esEdificio: f.receptorEsEdificio, edificio: f.receptorEdificio, aptoOCasa: f.receptorAptoOCasa,
  });
}

export default function CheckoutPage() {
  const carritoItems = useCarrito();
  const favoritos = useFavoritos();
  const [acabadosConfig, setAcabadosConfig] = useState<AcabadosConfig>({ esquineros: true, cantos_pintados: true });
  const items = useMemo(() => sanitizarCarritoPorConfig(carritoItems, acabadosConfig), [carritoItems, acabadosConfig]);
  const [libros, setLibros] = useState<Record<number, LibroPublico>>({});
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formulario, setFormulario] =
    useState<Formulario>(FORMULARIO_INICIAL);
  const [formError, setFormError] = useState<string | null>(null);
  const [enviado, setEnviado] = useState(false);
  const [mostrarAclaraciones, setMostrarAclaraciones] = useState(false);
  const [aceptoCondiciones, setAceptoCondiciones] = useState(false);
  const [tarifasVersion, setTarifasVersion] = useState(0);

  useEffect(() => {
    queueMicrotask(() => {
      const datos = leerDatosCliente();
      if (Object.keys(datos).length > 0) {
        setFormulario((actual) => ({ ...actual, ...datos }));
      }
    });
  }, []);

  useEffect(() => {
    if (!mostrarAclaraciones) {
      return;
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMostrarAclaraciones(false);
      }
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
          ids.map((id) =>
            fetchCatalogoLibro(id, controller.signal).catch(() => null),
          ),
        );

        if (cancelado) {
          return;
        }

        const mapa: Record<number, LibroPublico> = {};
        resultados.forEach((libro) => {
          if (libro) {
            mapa[libro.id] = libro;
          }
        });
        setLibros(mapa);
      } catch (requestError: unknown) {
        if (cancelado || controller.signal.aborted) {
          return;
        }

        setError(
          requestError instanceof Error
            ? requestError.message
            : "No se pudieron cargar los libros del carrito.",
        );
      } finally {
        if (!cancelado) {
          setCargando(false);
        }
      }
    }

    cargarLibros();

    return () => {
      cancelado = true;
      controller.abort();
    };
  }, [items]);

  const total = useMemo(
    () =>
      items.reduce((acumulado, item) => {
        const libro = libros[item.libroId];
        return libro
          ? acumulado + precioItemCup(libro, item) * item.cantidad
          : acumulado;
      }, 0),
    [items, libros],
  );

  const costoMensajeria = useMemo(
    () => costoMensajeriaDe(formulario.municipio, formulario.provincia),
    [formulario.municipio, formulario.provincia, tarifasVersion],
  );

  const costoMensajeriaFinal = formulario.tipoEntrega === 'LOCAL' ? 0 : costoMensajeria;
  const totalAPagar = total + costoMensajeriaFinal;

  const faltanLibros = useMemo(
    () => items.some((item) => !libros[item.libroId]),
    [items, libros],
  );

  const hayNoDisponibles = useMemo(
    () =>
      items.some((item) => {
        const libro = libros[item.libroId];
        return Boolean(libro && !libro.disponible);
      }),
    [items, libros],
  );

  const municipios = useMemo(
    () => municipiosDe(formulario.provincia),
    [formulario.provincia],
  );

  function actualizarCampo<K extends keyof Formulario>(
    campo: K,
    valor: Formulario[K],
  ) {
    setFormulario((actual) => ({ ...actual, [campo]: valor }));
  }

  function handleProvinciaChange(valor: string) {
    setFormulario((actual) => ({
      ...actual,
      provincia: valor,
      municipio: "",
    }));
  }

  function construirMensaje(): string {
    const lineas = items.map((item, index) => {
      const libro = libros[item.libroId];
      const acabados = [
        item.esquineros ? "esquineros" : null,
        item.cantosPintados ? "cantos pintados, esquineros" : null,
      ]
        .filter((valor): valor is string => valor !== null)
        .join(", ");
      const subtotal = libro ? precioItemCup(libro, item) * item.cantidad : 0;
      return `${index + 1}. ${libro?.titulo ?? `Libro #${item.libroId}`} x${item.cantidad}${acabados ? ` (${acabados})` : ""} - ${money(subtotal, "CUP")}`;
    });

    const anticipo = Math.round(total / 2);
    const saldoLibros = total - anticipo;
    const dir = construirDireccionEstructurada(formulario);
    const esLocal = formulario.tipoEntrega === 'LOCAL';
    const esOtro = formulario.tipoEntrega === 'DOMICILIO_OTRO';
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
      ...(esLocal
        ? ["Entrega: Recoger en el local", `Dirección del local: ${DIRECCION_LOCAL}`]
        : [`Provincia: ${formulario.provincia}`, `Municipio: ${formulario.municipio}`, `Dirección: ${dir}`]),
      ...(esOtro && !esLocal
        ? ["", "Entregar a:", `Receptor: ${formulario.nombreReceptor.trim()}`, `Teléfono receptor: ${formulario.telefonoReceptor.trim()}`]
        : []),
      formulario.notas.trim() ? `Notas: ${formulario.notas.trim()}` : null,
    ]
      .filter((linea): linea is string => linea !== null)
      .join("\n");
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (items.length === 0) {
      setFormError("Tu carrito está vacío.");
      return;
    }

    if (cargando) {
      setFormError("Espera a que terminemos de cargar los libros.");
      return;
    }

    if (faltanLibros) {
      setFormError(
        "No pudimos cargar todos los libros del carrito. Vuelve a intentarlo.",
      );
      return;
    }

    if (hayNoDisponibles) {
      setFormError(
        "Algunos libros están agotados. Vuelve al carrito y quítalos para continuar.",
      );
      return;
    }

    const esLocal = formulario.tipoEntrega === 'LOCAL';
    const esOtro = formulario.tipoEntrega === 'DOMICILIO_OTRO';
    const faltaDireccionEstructurada =
      !esLocal &&
      (!formulario.provincia ||
        !formulario.municipio ||
        !formulario.calle.trim() ||
        !formulario.entreCalle1.trim() ||
        !formulario.entreCalle2.trim() ||
        !formulario.aptoOCasa.trim() ||
        (formulario.esEdificio && !formulario.edificio.trim()));

    const faltanReceptor =
      esOtro &&
      !esLocal &&
      (!formulario.nombreReceptor.trim() ||
        !formulario.telefonoReceptor.trim());

    if (
      !formulario.nombre.trim() ||
      !formulario.telefono.trim() ||
      faltaDireccionEstructurada ||
      faltanReceptor
    ) {
      setFormError(
        faltanReceptor
          ? "Completa todos los datos del receptor."
          : "Completa todos los campos obligatorios de entrega.",
      );
      return;
    }

    guardarDatosCliente(formulario);
    setFormError(null);
    setAceptoCondiciones(false);
    setMostrarAclaraciones(true);
  }

  const [creandoPedido, setCreandoPedido] = useState(false);
  const [pedidoCreado, setPedidoCreado] = useState<{ids:number[]; total:number; waUrl:string; mensaje:string; waBloqueado:boolean} | null>(null);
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
      try {
        document.execCommand("copy");
        setCopiado(true);
        window.setTimeout(() => setCopiado(false), 2500);
      } finally {
        document.body.removeChild(ta);
      }
    }
  }

  async function handleConfirmarWhatsApp() {
    if (!aceptoCondiciones || creandoPedido) {
      return;
    }
    setCreandoPedido(true);
    setFormError(null);
    const mensaje = construirMensaje();
    const waUrl = urlWhatsApp(mensaje);
    const waWin = window.open("", "_blank");
    try {
      const esLocal = formulario.tipoEntrega === 'LOCAL';
      const esOtro = formulario.tipoEntrega === 'DOMICILIO_OTRO';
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
        notas: formulario.notas.trim(),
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
        try {
          waWin.location.href = waUrl;
        } catch {
          waBloqueado = true;
          try {
            waWin.close();
          } catch {
            // ignorar
          }
        }
      }
      setPedidoCreado({ ids: data.pedido_ids || [], total: Number(data.total_cup || totalAPagar), waUrl, mensaje, waBloqueado });
      setEnviado(true);
      setMostrarAclaraciones(false);
      escribirCarrito([]);
    } catch (e: unknown) {
      if (waWin && !waWin.closed) {
        waWin.close();
      }
      setFormError(e instanceof Error ? e.message : "No se pudo registrar el pedido.");
      setMostrarAclaraciones(false);
    } finally {
      setCreandoPedido(false);
    }
  }

  return (
    <>
      <CatalogoNavbar
        favoritosCount={favoritos.length}
        carritoCount={items.reduce((total, item) => total + item.cantidad, 0)}
      />
      <div className="mx-auto max-w-6xl px-4 py-8 md:px-8">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <Link
          href="/catalogo"
          className="inline-flex items-center gap-2 text-sm font-semibold text-brand transition hover:text-brand/80"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Volver al catálogo
        </Link>
        <span className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          Pedido sin pago en línea
        </span>
      </div>

      <header className="mb-8">
        <h1 className="text-3xl font-extrabold text-ink">
          Confirmar pedido
        </h1>
        <p className="mt-1 text-sm text-muted">
          Revisa tu carrito, completa tus datos y envía el pedido por
          WhatsApp. Te responderemos para coordinar el pago y la entrega.
        </p>
        <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <p className="font-semibold">Condiciones de pago</p>
          <p className="mt-1">Solo la mitad del anticipo puede pagarse por transferencia. La otra parte debe pagarse en efectivo al momento de la entrega.</p>
        </div>
      </header>

      {enviado && pedidoCreado ? (
        <div className="mb-6 space-y-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-4 text-sm text-emerald-800">
          <p className="font-semibold">Pedido registrado como Por Confirmar{pedidoCreado.ids.length ? ` (#${pedidoCreado.ids.join(", #")})` : ""}.</p>
          <p>
            {pedidoCreado.waBloqueado
              ? "Tu navegador bloqueó la apertura automática de WhatsApp. Pulsa el botón para enviar el mensaje."
              : "Se abrió WhatsApp para enviar el mensaje."}{" "}
            Confirmaremos el pedido cuando recibamos el anticipo.
          </p>
          {pedidoCreado.waBloqueado ? (
            <div className="flex flex-col gap-2 sm:flex-row">
              <a
                href={pedidoCreado.waUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-emerald-700"
              >
                <MessageCircle className="h-4 w-4" aria-hidden="true" />
                Enviar mensaje por WhatsApp
              </a>
              <button
                type="button"
                onClick={() => void copiarMensaje(pedidoCreado.mensaje)}
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-emerald-300 bg-white px-4 py-2.5 text-sm font-semibold text-emerald-800 transition hover:bg-emerald-100"
              >
                <Copy className="h-4 w-4" aria-hidden="true" />
                {copiado ? "Mensaje copiado" : "Copiar mensaje"}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {cargando ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-line bg-white py-16 text-sm font-medium text-muted">
          <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          Cargando tu pedido...
        </div>
      ) : error ? (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-8 text-center text-sm text-red-800">
          <p className="font-semibold">No se pudo cargar el pedido.</p>
          <p className="mt-1">{error}</p>
          <Link
            href="/catalogo"
            className="mt-4 inline-flex items-center gap-2 rounded-md border border-red-300 bg-white px-4 py-2 text-xs font-semibold text-red-700 transition hover:bg-red-100"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Volver al catálogo
          </Link>
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-line bg-white px-4 py-16 text-center text-sm text-muted">
          <ShoppingCart
            className="mx-auto mb-3 h-10 w-10 text-slate-300"
            aria-hidden="true"
          />
          <p className="font-semibold text-ink">Tu carrito está vacío.</p>
          <p className="mt-1">
            Agrega libros desde el catálogo para confirmar un pedido.
          </p>
          <Link
            href="/catalogo"
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-brand/90"
          >
            Ir al catálogo
          </Link>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          <section className="rounded-xl border border-line bg-white p-4 shadow-[0_4px_6px_-1px_rgba(0,0,0,0.02)] md:p-6">
            <h2 className="text-xl font-extrabold text-ink">Tu pedido</h2>
            <p className="mt-1 text-sm text-muted">
              {items.length} {items.length === 1 ? "artículo" : "artículos"} en
              el carrito.
            </p>

            <div className="mt-5 space-y-4">
              {items.map((item) => {
                const libro = libros[item.libroId];
                const precioUnitarioCup = libro ? Math.round(precioItemCup(libro, item) / 50) * 50 : 0;
                const precioUnitarioUsd = libro ? precioItemUsd(libro, item) : 0;

                return (
                  <div
                    key={`${item.libroId}-${item.esquineros}-${item.cantosPintados}`}
                    className="rounded-lg border border-line p-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="truncate text-base font-bold text-ink">
                            {libro ? libro.titulo : `Libro #${item.libroId}`}
                          </p>
                          {libro && !libro.disponible ? (
                            <span className="shrink-0 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-700">
                              Agotado
                            </span>
                          ) : null}
                        </div>
                        <p className="truncate text-sm text-muted">
                          {libro
                            ? libro.autor || "Autor desconocido"
                            : "No disponible"}
                        </p>
                      </div>
                      <span className="shrink-0 text-sm font-bold text-brand">
                        {money(precioUnitarioCup * item.cantidad, "CUP")}
                      </span>
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded-full bg-slate-100 px-2 py-1 font-semibold text-slate-700">
                        {item.cantidad} x {money(precioUnitarioCup, "CUP")}
                      </span>
                      {item.esquineros ? (
                        <span className="rounded-full bg-slate-100 px-2 py-1 font-semibold text-slate-700">
                          Esquineros
                        </span>
                      ) : null}
                      {item.cantosPintados ? (
                        <span className="rounded-full bg-slate-100 px-2 py-1 font-semibold text-slate-700">
                          Cantos pintados
                        </span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="mt-5 space-y-2 border-t border-line pt-4">
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted">Subtotal de libros</span>
                <span className="font-semibold text-ink">
                  {money(total, "CUP")}
                </span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted">Costo de mensajería</span>
                <span className="font-semibold text-ink">
                  {formulario.tipoEntrega === 'LOCAL'
                    ? "Recoger en el local"
                    : formulario.municipio
                      ? money(costoMensajeria, "CUP")
                      : "Selecciona un municipio"}
                </span>
              </div>
              <div className="flex items-center justify-between border-t border-line pt-3">
                <span className="text-sm font-semibold text-ink">
                  Total a pagar
                </span>
                <span className="text-2xl font-extrabold text-brand">
                  {money(totalAPagar, "CUP")}
                </span>
              </div>
              <div className="mt-2 space-y-1 rounded-lg bg-slate-50 px-3 py-2 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-muted">Anticipo (50% del pedido, sin mensajería)</span>
                  <span className="font-semibold text-ink">{money(Math.round(total / 2), "CUP")}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted">Saldo en entrega (50% del pedido, sin mensajería)</span>
                  <span className="font-semibold text-ink">{money(total - Math.round(total / 2), "CUP")}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted">Mensajería</span>
                  <span className="font-semibold text-ink">
                    {formulario.tipoEntrega === 'LOCAL'
                      ? "Recoger en el local"
                      : formulario.municipio
                        ? money(costoMensajeria, "CUP")
                        : "Selecciona un municipio"}
                  </span>
                </div>
              </div>
            </div>

            {faltanLibros && !cargando ? (
              <p className="mt-3 text-sm text-red-700">
                Algunos libros del carrito no se pudieron cargar. Vuelve al
                carrito y quita los libros no disponibles.
              </p>
            ) : null}

            {hayNoDisponibles && !cargando ? (
              <p className="mt-3 text-sm text-amber-700">
                Algunos libros están agotados. Vuelve al carrito y quítalos
                para continuar.
              </p>
            ) : null}
          </section>

          <section className="rounded-xl border border-line bg-white p-4 shadow-[0_4px_6px_-1px_rgba(0,0,0,0.02)] md:p-6">
            <h2 className="text-xl font-extrabold text-ink">
              Datos de entrega
            </h2>
            <p className="mt-1 text-sm text-muted">
              Los campos marcados con * son obligatorios.
            </p>

            <form className="mt-5 space-y-4" onSubmit={handleSubmit} noValidate>
              <div>
                <label
                  htmlFor="nombre"
                  className="mb-1 block text-sm font-semibold text-ink"
                >
                  Nombre completo (Incluya los apellidos para poder diferenciarlo de otros clientes con el mismo nombre)*
                </label>
                <input
                  id="nombre"
                  type="text"
                  value={formulario.nombre}
                  onChange={(event) =>
                    actualizarCampo("nombre", event.target.value)
                  }
                  autoComplete="name"
                  className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
                  required
                />
              </div>

              <div>
                <label
                  htmlFor="telefono"
                  className="mb-1 block text-sm font-semibold text-ink"
                >
                  Teléfono *
                </label>
                <input
                  id="telefono"
                  type="tel"
                  value={formulario.telefono}
                  onChange={(event) =>
                    actualizarCampo("telefono", event.target.value)
                  }
                  autoComplete="tel"
                  inputMode="tel"
                  placeholder="Ej: 55512345"
                  className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
                  required
                />
              </div>

              <div className="space-y-3">
                <p className="text-sm font-semibold text-ink">Tipo de entrega *</p>
                {([
                  { value: 'DOMICILIO_PROPIO', title: 'Lo recojo yo mismo', desc: 'Entregamos en la dirección que indiques. Tus datos de contacto se usan para la entrega.' },
                  { value: 'DOMICILIO_OTRO', title: 'Lo recoge otra persona', desc: 'Indica la dirección de entrega y los datos de quien recibe.' },
                  { value: 'LOCAL', title: 'Recoger en el local', desc: 'Solo necesitamos tu nombre y teléfono.' },
                ] as const).map((opt) => {
                  const active = formulario.tipoEntrega === opt.value;
                  return (
                    <label key={opt.value} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition ${active ? 'border-brand bg-brand/5' : 'border-line bg-white hover:bg-slate-50'}`}>
                      <input type="radio" name="tipoEntrega" checked={active} onChange={() => { actualizarCampo('tipoEntrega', opt.value); setFormError(null); }} className="mt-1 h-4 w-4 accent-brand" />
                      <span className="min-w-0">
                        <span className="block text-sm font-semibold text-ink">{opt.title}</span>
                        <span className="mt-0.5 block text-xs leading-relaxed text-muted">{opt.desc}</span>
                      </span>
                    </label>
                  );
                })}
              </div>

              {formulario.tipoEntrega !== 'LOCAL' ? (
                <>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label htmlFor="provincia" className="mb-1 block text-sm font-semibold text-ink">Provincia *</label>
                      <select id="provincia" value={formulario.provincia} onChange={(event) => handleProvinciaChange(event.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required>
                        <option value="">Selecciona una provincia</option>
                        {PROVINCIAS.map((provincia) => (<option key={provincia} value={provincia}>{provincia}</option>))}
                      </select>
                    </div>
                    <div>
                      <label htmlFor="municipio" className="mb-1 block text-sm font-semibold text-ink">Municipio *</label>
                      <select id="municipio" value={formulario.municipio} onChange={(event) => actualizarCampo("municipio", event.target.value)} disabled={municipios.length === 0} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400" required>
                        <option value="">{municipios.length === 0 ? "Selecciona una provincia primero" : "Selecciona un municipio"}</option>
                        {municipios.map((municipio) => (<option key={municipio} value={municipio}>{municipio}</option>))}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label htmlFor="calle" className="mb-1 block text-sm font-semibold text-ink">Calle *</label>
                    <input id="calle" type="text" value={formulario.calle} onChange={(e) => actualizarCampo("calle", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label htmlFor="entreCalle1" className="mb-1 block text-sm font-semibold text-ink">Entre calle 1 *</label>
                      <input id="entreCalle1" type="text" value={formulario.entreCalle1} onChange={(e) => actualizarCampo("entreCalle1", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                    </div>
                    <div>
                      <label htmlFor="entreCalle2" className="mb-1 block text-sm font-semibold text-ink">Entre calle 2 *</label>
                      <input id="entreCalle2" type="text" value={formulario.entreCalle2} onChange={(e) => actualizarCampo("entreCalle2", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                    </div>
                  </div>

                  <label className="flex items-center gap-2 text-sm font-medium text-ink">
                    <input type="checkbox" checked={formulario.esEdificio} onChange={(e) => actualizarCampo("esEdificio", e.target.checked)} className="h-4 w-4 accent-brand" />
                    ¿Es edificio?
                  </label>

                  <div className="grid gap-4 sm:grid-cols-2">
                    {formulario.esEdificio ? (
                      <div>
                        <label htmlFor="edificio" className="mb-1 block text-sm font-semibold text-ink">Edificio *</label>
                        <input id="edificio" type="text" value={formulario.edificio} onChange={(e) => actualizarCampo("edificio", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                      </div>
                    ) : null}
                    <div>
                      <label htmlFor="aptoOCasa" className="mb-1 block text-sm font-semibold text-ink">{formulario.esEdificio ? "Número de apartamento *" : "Número de casa *"}</label>
                      <input id="aptoOCasa" type="text" value={formulario.aptoOCasa} onChange={(e) => actualizarCampo("aptoOCasa", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                    </div>
                  </div>

                  {formulario.tipoEntrega === 'DOMICILIO_OTRO' ? (
                    <div className="space-y-4 rounded-xl border border-brand/20 bg-brand/5 p-4">
                      <p className="text-sm font-semibold text-ink">Datos de quien recibe</p>
                      <div>
                        <label htmlFor="nombreReceptor" className="mb-1 block text-sm font-semibold text-ink">Nombre del receptor *</label>
                        <input id="nombreReceptor" type="text" value={formulario.nombreReceptor} onChange={(e) => actualizarCampo("nombreReceptor", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                      </div>
                      <div>
                        <label htmlFor="telefonoReceptor" className="mb-1 block text-sm font-semibold text-ink">Teléfono del receptor *</label>
                        <input id="telefonoReceptor" type="tel" value={formulario.telefonoReceptor} onChange={(e) => actualizarCampo("telefonoReceptor", e.target.value)} className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20" required />
                      </div>
                    </div>
                  ) : null}
                </>
              ) : (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
                  <p className="font-semibold">Recogida en el local</p>
                  <p className="mt-1">{DIRECCION_LOCAL}</p>
                </div>
              )}


              <div>
                <label
                  htmlFor="notas"
                  className="mb-1 block text-sm font-semibold text-ink"
                >
                  Notas (opcional)
                </label>
                <textarea
                  id="notas"
                  value={formulario.notas}
                  onChange={(event) =>
                    actualizarCampo("notas", event.target.value)
                  }
                  rows={2}
                  placeholder="Referencias de entrega, horario, etc."
                  className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20"
                />
              </div>

              {formError ? (
                <p
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
                >
                  {formError}
                </p>
              ) : null}

              {enviado && pedidoCreado ? (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-3 text-sm text-emerald-800">
                  <p>
                    Pedido registrado como <strong>Por Confirmar</strong>{pedidoCreado.ids.length ? ` (#${pedidoCreado.ids.join(", #")})` : ""}.
                    {pedidoCreado.waBloqueado ? " Usa el botón de arriba para enviar el mensaje por WhatsApp." : " WhatsApp se abrió para enviar el mensaje."}
                  </p>
                </div>
              ) : null}

              <button
                type="submit"
                disabled={cargando || faltanLibros || hayNoDisponibles || creandoPedido}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-5 py-3 text-sm font-bold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
              >
                {creandoPedido ? <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" /> : <MessageCircle className="h-5 w-5" aria-hidden="true" />}
                {creandoPedido ? "Registrando pedido..." : "Confirmar pedido por WhatsApp"}
              </button>

              <p className="text-center text-xs text-muted">
                Solo la mitad del anticipo puede pagarse por transferencia. La
                otra parte debe pagarse en efectivo al momento de la entrega
                {formulario.tipoEntrega === 'LOCAL'
                  ? " en el local."
                  : " a la mensajería."}
              </p>
            </form>
          </section>
        </div>
      )}
      </div>

      {mostrarAclaraciones ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/60 p-4 sm:items-center"
          role="presentation"
          onClick={() => setMostrarAclaraciones(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="aclaraciones-title"
            className="my-auto w-full max-w-lg overflow-hidden rounded-2xl bg-white shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
              <div>
                <h2
                  id="aclaraciones-title"
                  className="text-lg font-extrabold text-ink"
                >
                  Aclaraciones antes de confirmar
                </h2>
                <p className="mt-0.5 text-sm text-muted">
                  Lee y acepta las condiciones de encargo para continuar.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMostrarAclaraciones(false)}
                aria-label="Cerrar aclaraciones"
                className="rounded-full p-1.5 text-muted transition hover:bg-slate-100 hover:text-ink"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            <div className="space-y-3 px-5 py-4">
              <div className="rounded-lg border border-line bg-slate-50 p-4">
                <p className="text-base font-bold text-ink">
                  Tiempo de confección
                </p>
                <p className="mt-1 text-base leading-relaxed text-ink">
                  El pedido tarda 4 semanas en ser confeccionado.
                </p>
              </div>
              <div className="rounded-lg border border-line bg-slate-50 p-4">
                <p className="text-base font-bold text-ink">Comunicación</p>
                <p className="mt-1 text-base leading-relaxed text-ink">
                  Una vez listo, nos comunicaremos contigo para coordinar la
                  entrega.
                </p>
              </div>
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                <p className="text-base font-bold text-ink">
                  Política de pago
                </p>
                <p className="mt-1 text-base leading-relaxed text-ink">
                  Solo el anticipo (50% del pedido) puede ser por transferencia. La
                  otra parte debe pagarse en efectivo junto con la mensajería en caso
                  de requerirla al momento de la entrega.
                </p>
              </div>
            </div>

            <div className="border-t border-line px-5 py-4">
              <label
                htmlFor="acepto-condiciones"
                className="flex cursor-pointer items-start gap-3 rounded-lg border border-line p-3 transition hover:bg-slate-50"
              >
                <input
                  id="acepto-condiciones"
                  type="checkbox"
                  checked={aceptoCondiciones}
                  onChange={(event) =>
                    setAceptoCondiciones(event.target.checked)
                  }
                  className="mt-0.5 h-4 w-4 shrink-0 accent-brand"
                />
                <span className="text-sm font-semibold text-ink">
                  He leído y acepto las condiciones de encargo
                </span>
              </label>

              <div className="mt-4 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  onClick={() => setMostrarAclaraciones(false)}
                  className="inline-flex items-center justify-center rounded-lg border border-line bg-white px-4 py-2.5 text-sm font-semibold text-ink transition hover:bg-slate-50"
                >
                  Volver
                </button>
                <button
                  type="button"
                  onClick={handleConfirmarWhatsApp}
                  disabled={!aceptoCondiciones}
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                >
                  <MessageCircle className="h-5 w-5" aria-hidden="true" />
                  Aceptar y continuar por WhatsApp
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
