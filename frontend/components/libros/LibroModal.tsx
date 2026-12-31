"use client";

import {
  AlertCircle,
  CheckCircle2,
  ImagePlus,
  Loader2,
  Pencil,
  Plus,
  Sparkles,
  X,
} from "lucide-react";
import { useRouter } from "next/navigation";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import BookImage from "@/components/libros/BookImage";
import DesgloseCostos from "@/components/ui/DesgloseCostos";
import { apiFetch } from "@/lib/api";
import {
  calcularCostoPorUnidad,
  redondear2,
  type CostosEdicionEspecial,
  type ParametrosCosto,
} from "@/lib/costos";
import { money } from "@/lib/format";
import type { Libro } from "@/lib/libros";

type LibroModalProps = {
  libro?: Libro;
};

const inputClass =
  "w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50";
const labelClass = "mb-1.5 block text-sm font-semibold text-ink";

export default function LibroModal({ libro }: LibroModalProps) {
  const router = useRouter();
  const esEdicion = Boolean(libro);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const previewUrlRef = useRef<string | null>(null);

  const [abierto, setAbierto] = useState(false);
  const [titulo, setTitulo] = useState("");
  const [autor, setAutor] = useState("");
  const [paginas, setPaginas] = useState("");
  const [precioUsd, setPrecioUsd] = useState("");
  const [imagenFile, setImagenFile] = useState<File | null>(null);
  const [imagenPreviewUrl, setImagenPreviewUrl] = useState<string | null>(null);
  const [imagenBase, setImagenBase] = useState("");
  const [imagenEsquineros, setImagenEsquineros] = useState("");
  const [imagenCantos, setImagenCantos] = useState("");
  const [parametros, setParametros] = useState<ParametrosCosto | null>(null);
  const [parametrosError, setParametrosError] = useState<string | null>(null);
  const [precioManual, setPrecioManual] = useState(false);
  const [ocultoCatalogo, setOcultoCatalogo] = useState(false);
  const [edicionEspecial, setEdicionEspecial] = useState(false);
  const [costoEsquinerosEdicion, setCostoEsquinerosEdicion] = useState("");
  const [costoCantosEdicion, setCostoCantosEdicion] = useState("");
  const costosEdicionInicializadosRef = useRef(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exito, setExito] = useState<string | null>(null);

  const paginasNumero = Number(paginas);
  const costosEdicionEspecial = useMemo<CostosEdicionEspecial | undefined>(() => {
    if (!edicionEspecial) {
      return undefined;
    }
    const esquineros = Number(costoEsquinerosEdicion);
    const cantosPintados = Number(costoCantosEdicion);
    return {
      esquineros: Number.isFinite(esquineros) ? esquineros : 0,
      cantosPintados: Number.isFinite(cantosPintados) ? cantosPintados : 0,
    };
  }, [edicionEspecial, costoEsquinerosEdicion, costoCantosEdicion]);
  const costoEdicionEspecialTotal =
    (costosEdicionEspecial?.esquineros ?? 0) +
    (costosEdicionEspecial?.cantosPintados ?? 0);

  const calculo = useMemo(() => {
    if (
      !parametros ||
      !Number.isFinite(paginasNumero) ||
      paginasNumero <= 0
    ) {
      return null;
    }

    return calcularCostoPorUnidad(
      Math.trunc(paginasNumero),
      Boolean(costosEdicionEspecial),
      Boolean(costosEdicionEspecial),
      parametros,
      costosEdicionEspecial,
    );
  }, [parametros, paginasNumero, costosEdicionEspecial]);
  const precioSugeridoCup = calculo?.precio_sugerido ?? 0;
  const precioSugeridoUsd =
    calculo?.precio_sugerido_usd ??
    Math.round((precioSugeridoCup / 930) * 10) / 10;
  const precioEfectivoUsd = !precioManual && calculo
    ? String(precioSugeridoUsd)
    : precioUsd;

  function aplicarCostosPorDefecto(params: ParametrosCosto) {
    const esquinerosUsd = params.esquineros_por_paquete
      ? (params.precio_esquineros_paquete_usd / params.esquineros_por_paquete) *
        params.esquineros_por_libro
      : 0;
    setCostoEsquinerosEdicion(
      String(redondear2(esquinerosUsd * (params.tasa_cambio || 1))),
    );
    setCostoCantosEdicion(String(redondear2(params.precio_cantos_pintados)));
    costosEdicionInicializadosRef.current = true;
  }

  useEffect(() => {
    if (!abierto || parametros) {
      return;
    }

    let cancelado = false;

    apiFetch<{ parametros: ParametrosCosto }>("libros/parametros-costo")
      .then((data) => {
        if (!cancelado) {
          setParametros(data.parametros);
          if (!costosEdicionInicializadosRef.current) {
            aplicarCostosPorDefecto(data.parametros);
          }
          setParametrosError(null);
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelado) {
          setParametrosError(
            requestError instanceof Error
              ? requestError.message
              : "No se pudieron cargar los parámetros de costo.",
          );
        }
      });

    return () => {
      cancelado = true;
    };
  }, [abierto, parametros]);

  useEffect(() => {
    return () => {
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!abierto) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setAbierto(false);
        setError(null);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [abierto, guardando]);

  function abrir() {
    setTitulo(libro?.titulo ?? "");
    setAutor(libro?.autor ?? "");
    setPaginas(libro ? String(libro.paginas) : "");
    setPrecioUsd(
      libro?.precio_usd !== undefined && libro?.precio_usd !== null
        ? String(libro.precio_usd)
        : "",
    );
    setPrecioManual(esEdicion);
    setOcultoCatalogo(Boolean(libro?.oculto_catalogo));
    setEdicionEspecial(Boolean(libro?.edicion_especial));
    if (
      libro?.edicion_especial &&
      (libro.costo_esquineros_edicion != null ||
        libro.costo_cantos_pintados_edicion != null)
    ) {
      setCostoEsquinerosEdicion(
        libro.costo_esquineros_edicion != null
          ? String(libro.costo_esquineros_edicion)
          : "",
      );
      setCostoCantosEdicion(
        libro.costo_cantos_pintados_edicion != null
          ? String(libro.costo_cantos_pintados_edicion)
          : "",
      );
      costosEdicionInicializadosRef.current = true;
    } else {
      costosEdicionInicializadosRef.current = false;
      if (parametros) {
        aplicarCostosPorDefecto(parametros);
      }
    }
    setImagenFile(null);
    setImagenPreviewUrl(null);
    setImagenBase(libro?.imagen_base || libro?.imagen || "");
    setImagenEsquineros(libro?.imagen_con_esquineros ?? "");
    setImagenCantos(libro?.imagen_con_cantos ?? "");
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setError(null);
    setExito(null);
    setAbierto(true);

    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  function cerrar() {
    if (guardando) {
      return;
    }
    setAbierto(false);
    setError(null);
  }

  function handlePaginasChange(event: ChangeEvent<HTMLInputElement>) {
    const value = event.target.value;
    setPaginas(value);

    if (!precioManual && !value.trim()) {
      setPrecioUsd("");
    }
  }

  function handleImagenChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setImagenFile(file);

    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }

    if (file) {
      const url = URL.createObjectURL(file);
      previewUrlRef.current = url;
      setImagenPreviewUrl(url);
    } else {
      setImagenPreviewUrl(null);
    }
  }

  function usarPrecioSugerido() {
    if (!calculo) {
      return;
    }
    setPrecioUsd(String(precioSugeridoUsd));
    setPrecioManual(false);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (guardando) {
      return;
    }

    if (!titulo.trim()) {
      setError("El título es obligatorio.");
      return;
    }

    const paginasValor = Number(paginas);
    if (
      !Number.isInteger(paginasValor) ||
      paginasValor <= 0
    ) {
      setError("Las páginas deben ser un número entero mayor que cero.");
      return;
    }

    const precioValorUsd = Number(precioEfectivoUsd);
    if (!Number.isFinite(precioValorUsd) || precioValorUsd < 0) {
      setError("El precio USD debe ser mayor o igual que cero.");
      return;
    }


    setGuardando(true);
    setError(null);

    const formData = new FormData();
    formData.set("titulo", titulo.trim());
    formData.set("autor", autor.trim());
    formData.set("paginas", String(paginasValor));
    formData.set("precio_usd", String(precioValorUsd));
    formData.set("oculto_catalogo", String(ocultoCatalogo));
    formData.set("edicion_especial", String(edicionEspecial));
    formData.set(
      "costo_esquineros_edicion",
      String(edicionEspecial ? (costosEdicionEspecial?.esquineros ?? 0) : 0),
    );
    formData.set(
      "costo_cantos_pintados_edicion",
      String(edicionEspecial ? (costosEdicionEspecial?.cantosPintados ?? 0) : 0),
    );
    formData.set("imagen_base", imagenBase.trim());
    formData.set("imagen_con_esquineros", imagenEsquineros.trim());
    formData.set("imagen_con_cantos", imagenCantos.trim());
    if (imagenFile) {
      formData.set("imagen", imagenFile);
    }

    try {
      const endpoint = esEdicion ? `libros/${libro?.id}` : "libros";
      const method = esEdicion ? "PATCH" : "POST";
      const guardado = await apiFetch<Libro>(endpoint, {
        method,
        body: formData,
      });

      setAbierto(false);
      if (!esEdicion) {
        setExito(`Libro "${guardado.titulo}" registrado.`);
      }
      router.refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "No se pudo guardar el libro.",
      );
    } finally {
      setGuardando(false);
    }
  }

  const previewLibro = {
    titulo: titulo.trim() || libro?.titulo || "Libro",
    imagen: imagenPreviewUrl ?? libro?.imagen ?? null,
    imagen_base: imagenBase,
    imagen_con_esquineros: imagenEsquineros,
    imagen_con_cantos: imagenCantos,
  };

  return (
    <>
      <button
        type="button"
        onClick={abrir}
        className={
          esEdicion
            ? "inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs font-semibold text-muted transition hover:border-brand hover:bg-blue-50 hover:text-brand"
            : "inline-flex items-center justify-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark"
        }
      >
        {esEdicion ? (
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <Plus className="h-4 w-4" aria-hidden="true" />
        )}
        {esEdicion ? "Editar" : "Nuevo Libro"}
      </button>

      {exito ? (
        <div
          role="status"
          className="mt-3 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <span>{exito}</span>
        </div>
      ) : null}

      {abierto ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4 sm:items-center"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              cerrar();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="libro-modal-title"
            className="my-auto max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-line bg-white p-5 shadow-2xl"
          >
            <div className="mb-5 flex items-start justify-between gap-3">
              <div>
                <h2
                  id="libro-modal-title"
                  className="text-lg font-extrabold text-ink"
                >
                  {esEdicion ? "Editar Libro" : "Nuevo Libro"}
                </h2>
                <p className="mt-1 text-sm text-muted">
                  {esEdicion
                    ? "Actualiza los datos y la portada del libro."
                    : "Registra el libro y calcula su precio sugerido."}
                </p>
              </div>
              <button
                type="button"
                onClick={cerrar}
                disabled={guardando}
                className="rounded-lg p-1.5 text-muted transition hover:bg-slate-100 hover:text-ink disabled:cursor-not-allowed"
                aria-label="Cerrar"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            {error ? (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
              >
                <AlertCircle
                  className="mt-0.5 h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                <span>{error}</span>
              </div>
            ) : null}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="libro-titulo" className={labelClass}>
                    Título *
                  </label>
                  <input
                    id="libro-titulo"
                    type="text"
                    value={titulo}
                    onChange={(event) => setTitulo(event.target.value)}
                    disabled={guardando}
                    required
                    autoFocus
                    className={inputClass}
                    placeholder="Título del libro"
                  />
                </div>

                <div>
                  <label htmlFor="libro-autor" className={labelClass}>
                    Autor
                  </label>
                  <input
                    id="libro-autor"
                    type="text"
                    value={autor}
                    onChange={(event) => setAutor(event.target.value)}
                    disabled={guardando}
                    className={inputClass}
                    placeholder="Autor del libro"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="libro-paginas" className={labelClass}>
                    Páginas *
                  </label>
                  <input
                    id="libro-paginas"
                    type="number"
                    min={1}
                    step={1}
                    value={paginas}
                    onChange={handlePaginasChange}
                    disabled={guardando}
                    required
                    className={inputClass}
                    placeholder="Ej. 320"
                  />
                </div>

                <div>
                  <label htmlFor="libro-precio" className={labelClass}>
                    Precio USD *
                  </label>
                  <input
                    id="libro-precio"
                    type="number"
                    min={0}
                    step="0.01"
                    value={precioEfectivoUsd}
                    onChange={(event) => {
                      setPrecioUsd(event.target.value);
                      setPrecioManual(true);
                    }}
                    disabled={guardando}
                    required
                    className={inputClass}
                    placeholder="0.00"
                  />
                  <p className="mt-1 text-xs text-muted">
                    {precioManual
                      ? "Precio guardado. Usa el recomendado para reemplazarlo."
                      : "Se completa con el precio recomendado al escribir las páginas."}
                    {" "}Usa 0 si el libro es gratuito o de cortesía.
                  </p>
                </div>
              </div>

              <div className="rounded-lg border border-line bg-slate-50 px-3 py-2.5">
                <label className="flex items-start gap-2.5 text-sm font-semibold text-ink">
                  <input
                    id="libro-oculto-catalogo"
                    type="checkbox"
                    checked={ocultoCatalogo}
                    onChange={(event) => setOcultoCatalogo(event.target.checked)}
                    disabled={guardando}
                    className="mt-0.5 h-4 w-4 accent-brand"
                  />
                  <span>
                    Ocultar del catálogo público
                    <span className="mt-0.5 block text-xs font-normal text-muted">
                      El libro seguirá disponible para pedidos internos, pero no
                      aparecerá en la tienda ni en recomendaciones.
                    </span>
                  </span>
                </label>
              </div>

              <div className="rounded-lg border border-line bg-slate-50 px-3 py-2.5">
                <label className="flex items-start gap-2.5 text-sm font-semibold text-ink">
                  <input
                    id="libro-edicion-especial"
                    type="checkbox"
                    checked={edicionEspecial}
                    onChange={(event) => setEdicionEspecial(event.target.checked)}
                    disabled={guardando}
                    className="mt-0.5 h-4 w-4 accent-brand"
                  />
                  <span>
                    Edición especial
                    <span className="mt-0.5 block text-xs font-normal text-muted">
                      Se mostrará en la sección &quot;Ediciones especiales&quot; del catálogo público e incluye costos adicionales de acabados.
                    </span>
                  </span>
                </label>
              </div>

              {edicionEspecial ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-3">
                  <p className="text-sm font-semibold text-amber-900">
                    Costo de la edición especial (CUP por libro)
                  </p>
                  <p className="mt-0.5 text-xs text-amber-800">
                    Indica el costo de lo que incluye esta edición. El precio recomendado aplica el margen sobre el costo total.
                  </p>
                  <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor="libro-costo-esquineros" className={labelClass}>
                        Esquineros (CUP)
                      </label>
                      <input
                        id="libro-costo-esquineros"
                        type="number"
                        min={0}
                        step="0.01"
                        value={costoEsquinerosEdicion}
                        onChange={(event) => setCostoEsquinerosEdicion(event.target.value)}
                        disabled={guardando}
                        className={inputClass}
                        placeholder="250"
                      />
                    </div>
                    <div>
                      <label htmlFor="libro-costo-cantos" className={labelClass}>
                        Cantos pintados (CUP)
                      </label>
                      <input
                        id="libro-costo-cantos"
                        type="number"
                        min={0}
                        step="0.01"
                        value={costoCantosEdicion}
                        onChange={(event) => setCostoCantosEdicion(event.target.value)}
                        disabled={guardando}
                        className={inputClass}
                        placeholder="3000"
                      />
                    </div>
                  </div>
                  <p className="mt-2 text-xs font-semibold text-amber-900">
                    Total edición especial: {money(costoEdicionEspecialTotal, "CUP")}
                  </p>
                </div>
              ) : null}

                <div>
                  <label className={labelClass}>Imágenes por capas (URL)</label>
                  <div className="flex items-start gap-3">
                    <div className="h-24 w-16 shrink-0 overflow-hidden rounded-lg border border-line bg-slate-50">
                      <BookImage libro={previewLibro} className="h-full w-full" />
                    </div>
                    <p className="text-xs text-muted">
                      Pega enlaces externos (Google Drive o Dropbox). La base es
                      obligatoria; las capas de esquineros y cantos tintados se
                      superponen si existen.
                    </p>
                  </div>
                </div>

                <div>
                  <label htmlFor="libro-imagen-base" className={labelClass}>
                    Imagen base (URL){esEdicion ? "" : " *"}
                  </label>
                  <input
                    id="libro-imagen-base"
                    type="url"
                    value={imagenBase}
                    onChange={(event) => setImagenBase(event.target.value)}
                    disabled={guardando}
                    required={!esEdicion}
                    className={inputClass}
                    placeholder="https://drive.google.com/file/d/.../view"
                  />
                </div>

                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label htmlFor="libro-imagen-esquineros" className={labelClass}>
                      Imagen con esquineros (URL)
                    </label>
                    <input
                      id="libro-imagen-esquineros"
                      type="url"
                      value={imagenEsquineros}
                      onChange={(event) => setImagenEsquineros(event.target.value)}
                      disabled={guardando}
                      className={inputClass}
                      placeholder="Opcional"
                    />
                  </div>
                  <div>
                    <label htmlFor="libro-imagen-cantos" className={labelClass}>
                      Imagen con cantos tintados (URL)
                    </label>
                    <input
                      id="libro-imagen-cantos"
                      type="url"
                      value={imagenCantos}
                      onChange={(event) => setImagenCantos(event.target.value)}
                      disabled={guardando}
                      className={inputClass}
                      placeholder="Opcional"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="libro-imagen" className={labelClass}>
                    Imagen subida (legado)
                  </label>
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <label
                        htmlFor="libro-imagen"
                        className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm font-semibold text-muted transition hover:bg-slate-50"
                      >
                        <ImagePlus className="h-4 w-4" aria-hidden="true" />
                        Seleccionar archivo
                      </label>
                      <input
                        ref={fileInputRef}
                        id="libro-imagen"
                        type="file"
                        accept="image/*"
                        onChange={handleImagenChange}
                        disabled={guardando}
                        className="sr-only"
                      />
                      <p className="mt-1 text-xs text-muted">
                        {imagenFile ? imagenFile.name : "Opcional (compatibilidad)."}
                      </p>
                    </div>
                  </div>
                </div>

              <div className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2.5 text-sm text-blue-900">
                {calculo ? (
                  <div className="space-y-2">
                    <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
                      <span className="flex items-center gap-1.5">
                        <Sparkles className="h-4 w-4" aria-hidden="true" />
                        Costo total de producción {money(calculo.costo_total, "CUP")} +
                        margen por {calculo.paginas} páginas ={" "}
                        <strong>{money(precioSugeridoUsd, "USD")}</strong> <span className="text-muted">({money(precioSugeridoCup, "CUP")})</span>
                      </span>
                      {precioManual ? (
                        <button
                          type="button"
                          onClick={usarPrecioSugerido}
                          className="self-start font-semibold underline underline-offset-2 sm:self-auto"
                        >
                          Usar precio USD sugerido
                        </button>
                      ) : null}
                    </div>
                    {edicionEspecial ? (
                      <p className="text-xs text-blue-800">
                        Edición especial: esquineros {money(costosEdicionEspecial?.esquineros ?? 0, "CUP")} +
                        cantos pintados {money(costosEdicionEspecial?.cantosPintados ?? 0, "CUP")} =
                        {money(costoEdicionEspecialTotal, "CUP")} incluidos en el costo total.
                      </p>
                    ) : null}
                    <DesgloseCostos
                      costo={calculo}
                      className="border-t border-blue-200 pt-2 text-blue-800"
                    />
                  </div>
                ) : parametrosError ? (
                  <span className="text-red-700">{parametrosError}</span>
                ) : (
                  <span>
                    Escribe la cantidad de páginas para calcular el precio
                    sugerido.
                  </span>
                )}
              </div>

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={cerrar}
                  disabled={guardando}
                  className="rounded-lg border border-line px-4 py-2 text-sm font-semibold text-muted transition hover:bg-slate-50 disabled:cursor-not-allowed"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={guardando}
                  className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {guardando ? (
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  ) : null}
                  {guardando
                    ? "Guardando..."
                    : esEdicion
                      ? "Guardar cambios"
                      : "Crear libro"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </>
  );
}
