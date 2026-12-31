"use client";

import { AlertCircle, GitBranch, Loader2, Plus, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  ESTADOS_PARALELOS_PRODUCCION,
  estadoStyle,
  extraerProveedoresRequeridos,
  type EstadoParaleloPedido,
  type PedidoDetail,
  type ProveedoresRequeridos,
} from "@/lib/pedidos";

type Props = {
  pedidoId: number;
  estadosParalelos: EstadoParaleloPedido[];
  libroEdicionEspecial?: boolean;
};

type SolicitudProveedorParalelo = ProveedoresRequeridos & {
  estado: string;
  notas: string;
};

export default function PedidoEstadosParalelos({
  pedidoId,
  estadosParalelos,
  libroEdicionEspecial = false,
}: Props) {
  const router = useRouter();
  const [estado, setEstado] = useState("");
  const [notas, setNotas] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [solicitudProveedor, setSolicitudProveedor] =
    useState<SolicitudProveedorParalelo | null>(null);
  const [proveedorElegido, setProveedorElegido] = useState("");

  const activos = new Set(estadosParalelos.map((item) => item.nombre));
  const disponibles = ESTADOS_PARALELOS_PRODUCCION.filter(
    (nombre) =>
      !activos.has(nombre) &&
      (libroEdicionEspecial || nombre !== "Pendiente a Cantos Pintados"),
  );

  async function ejecutar(
    url: string,
    nombreEstado: string,
    notasEstado = "",
    proveedorId?: number,
  ) {
    setLoading(true);
    setError(null);

    try {
      await apiFetch<PedidoDetail>(url, {
        method: "POST",
        body: JSON.stringify({
          estado: nombreEstado,
          notas: notasEstado,
          ...(proveedorId ? { proveedor_id: proveedorId } : {}),
        }),
      });
      setSolicitudProveedor(null);
      setProveedorElegido("");
      setEstado("");
      setNotas("");
      router.refresh();
    } catch (requestError) {
      const requeridos = extraerProveedoresRequeridos(requestError);
      if (requeridos && requeridos.proveedores.length > 0) {
        setSolicitudProveedor({
          ...requeridos,
          estado: nombreEstado,
          notas: notasEstado,
        });
        setProveedorElegido("");
        setError(null);
        return;
      }
      setError(
        requestError instanceof Error
          ? requestError.message
          : "No se pudo actualizar el estado paralelo.",
      );
    } finally {
      setLoading(false);
    }
  }

  function activar() {
    if (!estado) {
      setError("Selecciona un estado paralelo.");
      return;
    }
    void ejecutar(
      `pedidos/${pedidoId}/activar-estado-paralelo`,
      estado,
      notas.trim(),
    );
  }

  function confirmarConProveedor() {
    if (!solicitudProveedor || !proveedorElegido) {
      setError("Selecciona un proveedor.");
      return;
    }
    void ejecutar(
      `pedidos/${pedidoId}/activar-estado-paralelo`,
      solicitudProveedor.estado,
      solicitudProveedor.notas,
      Number(proveedorElegido),
    );
  }

  function cerrar(nombre: string) {
    void ejecutar(
      `pedidos/${pedidoId}/cerrar-estado-paralelo`,
      nombre,
    );
  }

  return (
    <div className="rounded-xl border border-line bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center gap-2">
        <GitBranch className="h-5 w-5 text-brand" aria-hidden="true" />
        <h2 className="text-sm font-extrabold text-ink">
          Producción externa en paralelo
        </h2>
      </div>

      {error ? (
        <div
          role="alert"
          className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mb-4 space-y-2">
        {estadosParalelos.length === 0 ? (
          <p className="text-sm text-muted">Sin estados paralelos activos.</p>
        ) : (
          estadosParalelos.map((item) => (
            <div
              key={item.id}
              className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2"
            >
              <div>
                <span
                  className="inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold"
                  style={estadoStyle(item.color)}
                >
                  {item.nombre}
                </span>
                <p className="mt-1 text-xs text-muted">
                  Desde {formatDateTime(item.fecha_inicio)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => cerrar(item.nombre)}
                disabled={loading}
                className="rounded-lg border border-red-200 p-1.5 text-red-600 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                aria-label={`Cerrar ${item.nombre}`}
              >
                {loading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <X className="h-4 w-4" />
                )}
              </button>
            </div>
          ))
        )}
      </div>

      <div className="space-y-2">
        <select
          value={estado}
          onChange={(event) => {
            setEstado(event.target.value);
            setError(null);
          }}
          disabled={loading || disponibles.length === 0}
          className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
        >
          <option value="">Seleccionar estado...</option>
          {disponibles.map((nombre) => (
            <option key={nombre} value={nombre}>
              {nombre}
            </option>
          ))}
        </select>
        <input
          value={notas}
          onChange={(event) => setNotas(event.target.value)}
          disabled={loading}
          placeholder="Notas (opcional)"
          className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
        />
        <button
          type="button"
          onClick={activar}
          disabled={loading || disponibles.length === 0}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-700 transition hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Plus className="h-4 w-4" />
          )}
          Activar estado paralelo
        </button>

        {solicitudProveedor ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
            <p className="text-sm font-semibold text-ink">
              Selecciona proveedor de{" "}
              {solicitudProveedor.proveedores[0]?.tipo_label ??
                solicitudProveedor.tipo_servicio}
            </p>
            <select
              value={proveedorElegido}
              onChange={(event) => setProveedorElegido(event.target.value)}
              disabled={loading}
              className="mt-2 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
            >
              <option value="">Selecciona un proveedor...</option>
              {solicitudProveedor.proveedores.map((proveedor) => (
                <option key={proveedor.id} value={String(proveedor.id)}>
                  {proveedor.nombre}
                </option>
              ))}
            </select>
            <div className="mt-2 flex gap-2">
              <button
                type="button"
                onClick={() => setSolicitudProveedor(null)}
                disabled={loading}
                className="rounded-lg border border-line px-3 py-2 text-sm font-semibold text-muted transition hover:bg-white disabled:cursor-not-allowed"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={confirmarConProveedor}
                disabled={loading || !proveedorElegido}
                className="rounded-lg bg-brand px-3 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
              >
                Aplicar
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
