"use client";

import { AlertCircle, CheckCircle2, Loader2, Pencil, Plus, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import {
  TIPOS_PROVEEDOR,
  type Proveedor,
  type ProveedorTipo,
} from "@/lib/proveedores";

const inputClass =
  "w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50";
const labelClass = "mb-1.5 block text-sm font-semibold text-ink";

type NuevoProveedorModalProps = {
  proveedor?: Proveedor;
};

export default function NuevoProveedorModal({
  proveedor,
}: NuevoProveedorModalProps) {
  const router = useRouter();
  const esEdicion = Boolean(proveedor);
  const [abierto, setAbierto] = useState(false);
  const [nombre, setNombre] = useState("");
  const [tipo, setTipo] = useState<ProveedorTipo>("IMPRENTA_PORTADA");
  const [telefono, setTelefono] = useState("");
  const [direccion, setDireccion] = useState("");
  const [notas, setNotas] = useState("");
  const [cobraEnUsd, setCobraEnUsd] = useState(false);
  const [costoBaseUsd, setCostoBaseUsd] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exito, setExito] = useState<string | null>(null);

  useEffect(() => {
    if (!abierto) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !guardando) {
        setAbierto(false);
        setError(null);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [abierto, guardando]);

  function abrir() {
    setNombre(proveedor?.nombre ?? "");
    setTipo(proveedor?.tipo ?? "IMPRENTA_PORTADA");
    setTelefono(proveedor?.telefono ?? "");
    setDireccion(proveedor?.direccion ?? "");
    setNotas(proveedor?.notas ?? "");
    setCobraEnUsd(proveedor?.cobra_en_usd ?? false);
    setCostoBaseUsd(
      proveedor?.costo_base_usd != null
        ? String(proveedor.costo_base_usd)
        : "",
    );
    setError(null);
    setExito(null);
    setAbierto(true);
  }

  function cerrar() {
    if (guardando) {
      return;
    }
    setAbierto(false);
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (guardando) {
      return;
    }

    if (!nombre.trim()) {
      setError("El nombre es obligatorio.");
      return;
    }

    const costo = Number(costoBaseUsd || 0);
    if (cobraEnUsd && (!Number.isFinite(costo) || costo <= 0)) {
      setError("Indica un costo base en USD mayor que cero.");
      return;
    }

    setGuardando(true);
    setError(null);

    try {
      const proveedorGuardado = await apiFetch<Proveedor>(
        esEdicion ? `proveedores/${proveedor?.id}` : "proveedores",
        {
          method: esEdicion ? "PATCH" : "POST",
          body: JSON.stringify({
            nombre: nombre.trim(),
            tipo,
            telefono: telefono.trim(),
            direccion: direccion.trim(),
            notas: notas.trim(),
            cobra_en_usd: cobraEnUsd,
            costo_base_usd: cobraEnUsd ? costo : 0,
          }),
        },
      );

      setAbierto(false);
      setExito(
        esEdicion
          ? `Proveedor "${proveedorGuardado.nombre}" actualizado.`
          : `Proveedor "${proveedorGuardado.nombre}" registrado.`,
      );
      router.refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : esEdicion
            ? "No se pudo actualizar el proveedor."
            : "No se pudo crear el proveedor.",
      );
    } finally {
      setGuardando(false);
    }
  }

  return (
    <>
      {esEdicion ? (
        <button
          type="button"
          onClick={abrir}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs font-semibold text-muted transition hover:border-brand hover:bg-blue-50 hover:text-brand"
        >
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
          Editar
        </button>
      ) : (
        <button
          type="button"
          onClick={abrir}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Nuevo Proveedor
        </button>
      )}

      {exito ? (
        <div
          role="status"
          className="fixed bottom-4 right-4 z-[60] flex max-w-sm items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 shadow-lg"
        >
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <span className="flex-1">{exito}</span>
          <button
            type="button"
            onClick={() => setExito(null)}
            className="rounded p-0.5 text-emerald-700 transition hover:bg-emerald-100"
            aria-label="Cerrar mensaje"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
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
            aria-labelledby="nuevo-proveedor-modal-title"
            className="my-auto w-full max-w-lg rounded-2xl border border-line bg-white p-5 shadow-2xl"
          >
            <div className="mb-5 flex items-start justify-between gap-3">
              <div>
                <h2
                  id="nuevo-proveedor-modal-title"
                  className="text-lg font-extrabold text-ink"
                >
                  {esEdicion ? "Editar Proveedor" : "Nuevo Proveedor"}
                </h2>
                <p className="mt-1 text-sm text-muted">
                  {esEdicion
                    ? "Actualiza los datos y el costo del proveedor."
                    : "Registra los datos de contacto del proveedor."}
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
              <div>
                <label htmlFor="proveedor-form-nombre" className={labelClass}>
                  Nombre *
                </label>
                <input
                  id="proveedor-form-nombre"
                  type="text"
                  value={nombre}
                  onChange={(event) => setNombre(event.target.value)}
                  disabled={guardando}
                  required
                  autoFocus
                  className={inputClass}
                  placeholder="Nombre del proveedor"
                />
              </div>

              <div>
                <label htmlFor="proveedor-form-tipo" className={labelClass}>
                  Tipo *
                </label>
                <select
                  id="proveedor-form-tipo"
                  value={tipo}
                  onChange={(event) =>
                    setTipo(event.target.value as ProveedorTipo)
                  }
                  disabled={guardando}
                  className={inputClass}
                >
                  {TIPOS_PROVEEDOR.map((item) => (
                    <option key={item.value} value={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="rounded-lg border border-line bg-slate-50 p-3">
                <label className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={cobraEnUsd}
                    onChange={(event) => setCobraEnUsd(event.target.checked)}
                    disabled={guardando}
                    className="h-4 w-4 cursor-pointer accent-blue-600"
                  />
                  Cobra en USD
                </label>
                <p className="mt-1 text-xs text-muted">
                  El costo del servicio se calcula en CUP usando la tasa de
                  cambio actual.
                </p>

                {cobraEnUsd ? (
                  <div className="mt-3">
                    <label
                      htmlFor="proveedor-form-costo-usd"
                      className={labelClass}
                    >
                      Costo base (USD) *
                    </label>
                    <input
                      id="proveedor-form-costo-usd"
                      type="number"
                      min="0"
                      step="0.01"
                      value={costoBaseUsd}
                      onChange={(event) => setCostoBaseUsd(event.target.value)}
                      disabled={guardando}
                      className={inputClass}
                      placeholder="Ej. 5.00"
                    />
                  </div>
                ) : null}
              </div>

              <div>
                <label htmlFor="proveedor-form-telefono" className={labelClass}>
                  Teléfono
                </label>
                <input
                  id="proveedor-form-telefono"
                  type="text"
                  value={telefono}
                  onChange={(event) => setTelefono(event.target.value)}
                  disabled={guardando}
                  className={inputClass}
                  placeholder="Ej. +53 5555 5555"
                />
              </div>

              <div>
                <label htmlFor="proveedor-form-direccion" className={labelClass}>
                  Dirección
                </label>
                <input
                  id="proveedor-form-direccion"
                  type="text"
                  value={direccion}
                  onChange={(event) => setDireccion(event.target.value)}
                  disabled={guardando}
                  className={inputClass}
                  placeholder="Dirección del proveedor"
                />
              </div>

              <div>
                <label htmlFor="proveedor-form-notas" className={labelClass}>
                  Notas
                </label>
                <textarea
                  id="proveedor-form-notas"
                  value={notas}
                  onChange={(event) => setNotas(event.target.value)}
                  disabled={guardando}
                  rows={3}
                  className={inputClass}
                  placeholder="Notas internas (opcional)"
                />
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
                      : "Crear proveedor"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </>
  );
}
