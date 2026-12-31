"use client";

import {
  AlertCircle,
  CheckCheck,
  CheckCircle2,
  Eye,
  Loader2,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  tableClass,
  tableRowClass,
  tableWrapClass,
  tdClass,
  thClass,
} from "@/components/dashboard/ui";
import { SortableHeader } from "@/components/ui/SortableHeader";
import { apiFetch } from "@/lib/api";
import { formatDate, money } from "@/lib/format";
import {
  construirMensajeConfirmacion,
  estadoStyle,
  extraerProveedoresRequeridos,
  type CambioEstadoMasivoResultado,
  type EstadoPedido,
  type LotePendienteAsignacion,
  type PedidoConfirmadoMensaje,
  type PedidoListItem,
  type ProveedoresRequeridos,
} from "@/lib/pedidos";

type PedidosTableProps = {
  pedidos: PedidoListItem[];
  estados: EstadoPedido[];
  porConfirmar?: boolean;
};

type Message = {
  type: "success" | "warning";
  text: string;
};

type SolicitudCambioProveedor = ProveedoresRequeridos & {
  pedido_ids: number[];
  estado_id: number;
};

export default function PedidosTable({
  pedidos,
  estados,
  porConfirmar = false,
}: PedidosTableProps) {
  const router = useRouter();
  const [selectedIds, setSelectedIds] = useState<Set<number>>(
    () => new Set(),
  );
  const [modalOpen, setModalOpen] = useState(false);
  const [nuevoEstadoId, setNuevoEstadoId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [pendingLotes, setPendingLotes] = useState<LotePendienteAsignacion[]>([]);
  const [asignaciones, setAsignaciones] = useState<Record<number, string>>({});
  const [asignando, setAsignando] = useState(false);
  const [asignError, setAsignError] = useState<string | null>(null);
  const [solicitudProveedor, setSolicitudProveedor] =
    useState<SolicitudCambioProveedor | null>(null);
  const [proveedorElegido, setProveedorElegido] = useState("");
  const [proveedorError, setProveedorError] = useState<string | null>(null);
  const [confirmandoId, setConfirmandoId] = useState<number | null>(null);
  const [confirmandoMasivo, setConfirmandoMasivo] = useState(false);
  const [eliminandoId, setEliminandoId] = useState<number | null>(null);
  const selectAllRef = useRef<HTMLInputElement>(null);

  const selectedCount = selectedIds.size;
  const allSelected =
    pedidos.length > 0 &&
    pedidos.every((pedido) => selectedIds.has(pedido.id));
  const someSelected = selectedCount > 0 && !allSelected;

  const estadosDisponibles = estados.filter(
    (estado) =>
      estado.activo &&
      estado.nombre !== "Entregado" &&
      estado.nombre !== "Cancelado",
  );

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someSelected;
    }
  }, [someSelected]);

  useEffect(() => {
    if (!modalOpen) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !loading) {
        setModalOpen(false);
        setError(null);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [modalOpen, loading]);

  function toggleAll() {
    setSelectedIds(
      allSelected
        ? new Set()
        : new Set(pedidos.map((pedido) => pedido.id)),
    );
  }

  function toggleOne(pedidoId: number) {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(pedidoId)) {
        next.delete(pedidoId);
      } else {
        next.add(pedidoId);
      }
      return next;
    });
  }

  function clearSelection() {
    setSelectedIds(new Set());
  }

  function openModal() {
    if (selectedCount === 0) {
      return;
    }

    setNuevoEstadoId("");
    setError(null);
    setMessage(null);
    setModalOpen(true);
  }

  function closeModal() {
    if (loading) {
      return;
    }

    setModalOpen(false);
    setError(null);
  }

  function handleBulkSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void aplicarCambioMasivo();
  }

  async function aplicarCambioMasivo(
    proveedorId?: number,
    solicitud?: SolicitudCambioProveedor,
  ) {
    if (loading) {
      return;
    }

    const pedidoIds = solicitud?.pedido_ids ?? Array.from(selectedIds);
    const estadoId = solicitud?.estado_id ?? Number(nuevoEstadoId);

    if (!estadoId) {
      setError("Selecciona el estado al que quieres cambiar.");
      return;
    }

    if (pedidoIds.length === 0) {
      setError("Selecciona al menos un pedido.");
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const resultado = await apiFetch<CambioEstadoMasivoResultado>(
        "pedidos/cambiar-estado-masivo",
        {
          method: "POST",
          body: JSON.stringify({
            pedido_ids: pedidoIds,
            estado_id: estadoId,
            ...(proveedorId ? { proveedor_id: proveedorId } : {}),
          }),
        },
      );

      setSolicitudProveedor(null);
      setProveedorElegido("");
      setProveedorError(null);
      clearSelection();
      setModalOpen(false);
      setMessage(
        resultado.errores.length > 0
          ? {
              type: "warning",
              text: `${resultado.actualizados} pedido(s) actualizados. ${resultado.errores.join(" ")}`,
            }
          : {
              type: "success",
              text: `${resultado.actualizados} pedido(s) cambiados a "${resultado.estado.nombre}".`,
            },
      );

      const pendientes = resultado.lotes_pendientes ?? [];
      if (pendientes.length > 0) {
        setPendingLotes(pendientes);
        setAsignaciones(
          Object.fromEntries(pendientes.map((lote) => [lote.lote_id, ""])),
        );
        setAsignError(null);
      }

      router.refresh();
    } catch (requestError) {
      const requeridos = extraerProveedoresRequeridos(requestError);
      if (requeridos && requeridos.proveedores.length > 0) {
        setSolicitudProveedor({
          ...requeridos,
          pedido_ids: pedidoIds,
          estado_id: estadoId,
        });
        setProveedorElegido("");
        setProveedorError(null);
        setError(null);
        return;
      }
      setError(
        requestError instanceof Error
          ? requestError.message
          : "No se pudo cambiar el estado de los pedidos.",
      );
    } finally {
      setLoading(false);
    }
  }

  function confirmarCambioConProveedor() {
    if (!solicitudProveedor) {
      return;
    }
    if (!proveedorElegido) {
      setProveedorError("Selecciona un proveedor.");
      return;
    }
    setProveedorError(null);
    void aplicarCambioMasivo(
      Number(proveedorElegido),
      solicitudProveedor,
    );
  }

  function cerrarAsignacion() {
    if (asignando) {
      return;
    }
    setPendingLotes([]);
    setAsignaciones({});
    setAsignError(null);
  }

  async function handleAsignarProveedores() {
    if (asignando) {
      return;
    }
    if (pendingLotes.length === 0) {
      return;
    }
    const faltantes = pendingLotes.filter(
      (lote) => !asignaciones[lote.lote_id],
    );
    if (faltantes.length > 0) {
      setAsignError("Selecciona un proveedor para cada lote pendiente.");
      return;
    }

    setAsignando(true);
    setAsignError(null);
    try {
      for (const lote of pendingLotes) {
        await apiFetch(`proveedores/lotes/${lote.lote_id}/asignar-proveedor`, {
          method: "POST",
          body: JSON.stringify({
            proveedor_id: Number(asignaciones[lote.lote_id]),
          }),
        });
      }
      const cantidad = pendingLotes.length;
      setPendingLotes([]);
      setAsignaciones({});
      setMessage({
        type: "success",
        text: `Proveedor asignado a ${cantidad} lote${cantidad === 1 ? "" : "s"}.`,
      });
      router.refresh();
    } catch (requestError) {
      setAsignError(
        requestError instanceof Error
          ? requestError.message
          : "No se pudo asignar el proveedor.",
      );
    } finally {
      setAsignando(false);
    }
  }

  function mensajeConfirmacion(
    pedido: PedidoListItem,
    opciones?: { anticipo?: number; saldo?: number; bonoAplicado?: number },
  ): string {
    const anticipo = Math.round(
      Number(opciones?.anticipo ?? pedido.anticipo_requerido ?? 0),
    );
    const total = Math.round(Number(pedido.precio_venta || 0));
    const saldo = Math.max(
      0,
      Math.round(Number(opciones?.saldo ?? total - anticipo)),
    );
    const lineas = [
      `Hola ${pedido.cliente_nombre || ""}, confirmamos la recepción del anticipo de su pedido.`.trim(),
      "",
      `Libro: ${pedido.libro_titulo}`,
    ];
    if ((opciones?.bonoAplicado ?? 0) > 0) {
      lineas.push(`Bono fidelidad aplicado: ${Math.round(opciones?.bonoAplicado ?? 0)} CUP`);
    }
    lineas.push(
      `Anticipo recibido: ${anticipo} CUP`,
      `Saldo pendiente al entregar: ${saldo} CUP`,
      "",
      "Su pedido ya pasó a producción. Le avisaremos cuando esté listo para la entrega.",
    );
    return lineas.join("\n");
  }

  async function confirmarPago(pedido: PedidoListItem) {
    if (confirmandoId) return;
    const bonoSaldo = Number(pedido.cliente_bono_saldo || 0);
    const puedeAplicarBono = Boolean(pedido.cliente_id) && bonoSaldo >= 5000;
    let aplicarBono = false;

    if (puedeAplicarBono) {
      const aplicar = window.confirm(
        `El cliente tiene bono de fidelidad disponible (${Math.round(Math.min(bonoSaldo, 5000))} CUP).\n\n` +
          `¿Aplicar bono antes de confirmar?\n` +
          `Se descuentan 5000 CUP del precio: 2500 CUP del anticipo y 2500 CUP del saldo.\n\n` +
          `Aceptar = aplicar bono y confirmar.\nCancelar = continuar sin aplicar bono.`,
      );
      if (aplicar) {
        aplicarBono = true;
      } else {
        const continuar = window.confirm(
          `¿Confirmar pago/anticipo del pedido #${pedido.referencia_externa ?? pedido.id} SIN aplicar bono?`,
        );
        if (!continuar) return;
      }
    } else {
      const ok = window.confirm(
        `¿Confirmar pago/anticipo del pedido #${pedido.referencia_externa ?? pedido.id}? Pasará a "Pendiente a impresión".`,
      );
      if (!ok) return;
    }

    setConfirmandoId(pedido.id);
    setMessage(null);
    try {
      const monto = Math.max(
        0,
        Number(pedido.anticipo_requerido || 0) - (aplicarBono ? 2500 : 0),
      );
      const respuesta = await apiFetch<{
        pedido?: PedidoListItem & { referencia_externa?: number | null };
        bono_aplicado?: number;
      }>(`pedidos/${pedido.id}/confirmar-pago`, {
        method: "POST",
        body: JSON.stringify({
          metodo: "EFECTIVO",
          monto_cup: monto > 0 ? monto : 0,
          monto_usd: 0,
          aplicar_bono_fidelidad: aplicarBono,
        }),
      });
      const pedidoConfirmado = respuesta?.pedido;
      const referencia =
        pedidoConfirmado?.referencia_externa ?? pedido.referencia_externa ?? pedido.id;
      const texto = mensajeConfirmacion(pedidoConfirmado ?? pedido, {
        anticipo:
          pedidoConfirmado != null
            ? Math.max(
                0,
                Number(pedidoConfirmado.precio_venta || 0) -
                  Number(pedidoConfirmado.saldo_pendiente || 0),
              )
            : monto,
        saldo:
          pedidoConfirmado != null
            ? Number(pedidoConfirmado.saldo_pendiente || 0)
            : Math.max(0, Number(pedido.precio_venta || 0) - (aplicarBono ? 5000 : 0) - monto),
        bonoAplicado: Number(respuesta?.bono_aplicado || (aplicarBono ? 5000 : 0)),
      });
      try {
        await navigator.clipboard.writeText(texto);
        setMessage({
          type: "success",
          text:
            Number(respuesta?.bono_aplicado || 0) > 0
              ? `Pedido #${referencia} confirmado con bono aplicado. Mensaje copiado al portapapeles.`
              : `Pedido #${referencia} confirmado. Mensaje copiado al portapapeles.`,
        });
      } catch {
        window.prompt("Pedido confirmado. Copia este mensaje para el cliente:", texto);
        setMessage({ type: "success", text: `Pedido #${referencia} confirmado.` });
      }
      router.refresh();
    } catch (e) {
      setMessage({ type: "warning", text: e instanceof Error ? e.message : "No se pudo confirmar el pago." });
    } finally {
      setConfirmandoId(null);
    }
  }

  async function confirmarSeleccionados() {
    if (confirmandoMasivo || selectedCount === 0) {
      return;
    }
    const ok = window.confirm(
      `¿Confirmar pago/anticipo de ${selectedCount} pedido${selectedCount === 1 ? "" : "s"}? Pasarán a "Pendiente a impresión".`,
    );
    if (!ok) return;
    setConfirmandoMasivo(true);
    setMessage(null);
    try {
      const respuesta = await apiFetch<{
        total: number;
        confirmados: PedidoConfirmadoMensaje[];
      }>("pedidos/confirmar-masivo", {
        method: "POST",
        body: JSON.stringify({
          pedido_ids: Array.from(selectedIds),
          metodo: "EFECTIVO",
        }),
      });
      const confirmados = respuesta?.confirmados ?? [];
      const total = respuesta?.total ?? confirmados.length;
      const texto = construirMensajeConfirmacion(confirmados);
      clearSelection();
      try {
        await navigator.clipboard.writeText(texto);
        setMessage({
          type: "success",
          text: `${total} pedido${total === 1 ? "" : "s"} confirmado${total === 1 ? "" : "s"}. Mensaje copiado al portapapeles.`,
        });
      } catch {
        window.prompt(
          "Pedidos confirmados. Copia este mensaje para los clientes:",
          texto,
        );
        setMessage({
          type: "success",
          text: `${total} pedido${total === 1 ? "" : "s"} confirmado${total === 1 ? "" : "s"}.`,
        });
      }
      router.refresh();
    } catch (requestError) {
      setMessage({
        type: "warning",
        text:
          requestError instanceof Error
            ? requestError.message
            : "No se pudieron confirmar los pedidos.",
      });
    } finally {
      setConfirmandoMasivo(false);
    }
  }

  async function eliminarPedido(pedido: PedidoListItem) {
    if (eliminandoId) return;
    const ref = pedido.referencia_externa ?? pedido.id;
    const ok = window.confirm(`¿Eliminar el pedido #${ref} por confirmar? Esta acción no se puede deshacer.`);
    if (!ok) return;
    setEliminandoId(pedido.id);
    setMessage(null);
    try {
      await apiFetch<null>(`pedidos/${pedido.id}`, { method: "DELETE" });
      setMessage({ type: "success", text: `Pedido #${ref} eliminado.` });
      router.refresh();
    } catch (e) {
      setMessage({ type: "warning", text: e instanceof Error ? e.message : "No se pudo eliminar el pedido." });
    } finally {
      setEliminandoId(null);
    }
  }

  return (
    <div>
      {porConfirmar ? (
        <div className="mb-4 flex flex-col gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-emerald-900">
            Selecciona pedidos para confirmar su pago y enviarlos a producción.
          </div>
          <button
            type="button"
            onClick={confirmarSeleccionados}
            disabled={selectedCount === 0 || confirmandoMasivo}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {confirmandoMasivo ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <CheckCheck className="h-4 w-4" aria-hidden="true" />
            )}
            Confirmar Seleccionados
            {selectedCount > 0 ? ` (${selectedCount})` : ""}
          </button>
        </div>
      ) : null}

      {selectedCount > 0 ? (
        <div className="mb-4 flex flex-col gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm font-semibold text-amber-900">
            {selectedCount} pedido{selectedCount === 1 ? "" : "s"}{" "}
            seleccionado{selectedCount === 1 ? "" : "s"}
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={openModal}
              className="inline-flex items-center gap-2 rounded-lg bg-brand px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark"
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Cambiar Estado
            </button>
            <button
              type="button"
              onClick={clearSelection}
              className="rounded-lg border border-amber-300 bg-white px-3.5 py-2 text-sm font-semibold text-amber-900 transition hover:bg-amber-100"
            >
              Cancelar
            </button>
          </div>
        </div>
      ) : null}

      {message ? (
        <div
          role="status"
          className={`mb-4 flex items-start gap-2 rounded-lg border px-4 py-3 text-sm ${
            message.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-amber-200 bg-amber-50 text-amber-800"
          }`}
        >
          {message.type === "success" ? (
            <CheckCircle2
              className="mt-0.5 h-5 w-5 shrink-0"
              aria-hidden="true"
            />
          ) : (
            <AlertCircle
              className="mt-0.5 h-5 w-5 shrink-0"
              aria-hidden="true"
            />
          )}
          <span>{message.text}</span>
        </div>
      ) : null}

      <div className={tableWrapClass}>
        <table className={tableClass}>
          <thead>
            <tr>
              <th className={`${thClass} w-10`}>
                <input
                  ref={selectAllRef}
                  type="checkbox"
                  checked={allSelected}
                  onChange={toggleAll}
                  aria-label="Seleccionar todos los pedidos de esta página"
                  className="h-4 w-4 cursor-pointer accent-blue-600"
                />
              </th>
              <SortableHeader sortKey="ref" label="Ref." isDefault />
              <SortableHeader sortKey="cliente" label="Cliente" />
              <th className={thClass}>Ubicación</th>
              <SortableHeader sortKey="libro" label="Libro" />
              <th className={thClass}>Acabados</th>
              <SortableHeader sortKey="estado" label="Estado" />
              <SortableHeader sortKey="fecha_pedido" label="Creado" defaultDirection="desc" />
              <SortableHeader sortKey="entrega" label="Entrega estimada" />
              <SortableHeader sortKey="saldo" label="Saldo pendiente" align="right" defaultDirection="desc" />
              <th className={thClass}>Opciones</th>
            </tr>
          </thead>
          <tbody>
            {pedidos.map((pedido) => {
              const selected = selectedIds.has(pedido.id);
              const referencia = pedido.referencia_externa ?? pedido.id;
              const ubicacion = [pedido.cliente_municipio, pedido.cliente_provincia]
                .filter(Boolean)
                .join(", ");

              return (
                <tr
                  key={pedido.id}
                  className={`${tableRowClass} ${
                    selected ? "bg-blue-50" : ""
                  }`}
                >
                  <td className={tdClass}>
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={() => toggleOne(pedido.id)}
                      aria-label={`Seleccionar pedido ${referencia}`}
                      className="h-4 w-4 cursor-pointer accent-blue-600"
                    />
                  </td>
                  <td className={tdClass}>
                    <Link
                      href={`/pedidos/${pedido.id}`}
                      className="font-bold text-brand hover:underline"
                    >
                      #{referencia}
                    </Link>
                  </td>
                  <td className={tdClass}>
                    {pedido.cliente_id ? (
                      <Link
                        href={`/clientes/${pedido.cliente_id}`}
                        className="font-semibold text-ink hover:text-brand hover:underline"
                      >
                        {pedido.cliente_nombre}
                      </Link>
                    ) : (
                      <div className="font-semibold text-ink">
                        {pedido.cliente_nombre}
                      </div>
                    )}
                  </td>
                  <td className={tdClass}>
                    <div className="text-sm text-ink">{ubicacion || "—"}</div>
                  </td>
                  <td className={tdClass}>
                    <div className="font-medium text-ink">
                      {pedido.libro_titulo}
                    </div>
                    <div className="text-[0.75rem] text-muted">
                      {pedido.libro_autor || "Sin autor"}
                    </div>
                  </td>
                  <td className={tdClass}>
                    {pedido.lleva_cantos_tintados || pedido.lleva_esquineros ? (
                      <div className="flex flex-wrap gap-1">
                        {pedido.lleva_cantos_tintados ? (
                          <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-700">
                            Cantos pintados
                          </span>
                        ) : null}
                        {pedido.lleva_esquineros || pedido.lleva_cantos_tintados ? (
                          <span className="inline-flex items-center rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-sky-700">
                            Esquineros
                          </span>
                        ) : null}
                      </div>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className={tdClass}>
                    <div className="flex flex-wrap gap-1">
                      <span
                        className="inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold"
                        style={estadoStyle(pedido.estado_color)}
                      >
                        {pedido.estado_nombre}
                      </span>
                      {pedido.estados_paralelos.map((estado) => (
                        <span
                          key={estado.id}
                          className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold"
                          style={estadoStyle(estado.color)}
                        >
                          {estado.nombre}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className={tdClass}>
                    <div>{formatDate(pedido.fecha_pedido)}</div>
                  </td>
                  <td className={tdClass}>
                    <div>{formatDate(pedido.fecha_entrega_prometida) || "—"}</div>
                  </td>
                  <td className={`${tdClass} text-right`}>
                    <div
                      className={`font-semibold ${
                        Number(pedido.saldo_pendiente) > 0
                          ? "text-amber-600"
                          : "text-emerald-600"
                      }`}
                    >
                      {money(pedido.saldo_pendiente)}
                    </div>
                  </td>
                  <td className={tdClass}>
                    <div className="flex items-center gap-2">
                      {porConfirmar ? (
                        <>
                          <button
                            type="button"
                            onClick={() => confirmarPago(pedido)}
                            disabled={confirmandoId === pedido.id || eliminandoId === pedido.id}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100 disabled:opacity-60"
                          >
                            {confirmandoId === pedido.id ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                            Confirmar pago
                          </button>
                          <button
                            type="button"
                            onClick={() => eliminarPedido(pedido)}
                            disabled={eliminandoId === pedido.id || confirmandoId === pedido.id}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-60"
                          >
                            {eliminandoId === pedido.id ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Trash2 className="h-4 w-4" aria-hidden="true" />}
                            Eliminar
                          </button>
                        </>
                      ) : null}
                      <Link
                        href={`/pedidos/${pedido.id}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs font-semibold text-ink transition hover:border-brand hover:bg-blue-50 hover:text-brand"
                      >
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                        Ver
                      </Link>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {modalOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4 sm:items-center"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              closeModal();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="bulk-estado-modal-title"
            className="my-auto w-full max-w-md rounded-2xl border border-line bg-white p-5 shadow-2xl"
          >
            <div className="mb-5 flex items-start justify-between gap-3">
              <div>
                <h2
                  id="bulk-estado-modal-title"
                  className="text-lg font-extrabold text-ink"
                >
                  Cambiar estado
                </h2>
                <p className="mt-1 text-sm text-muted">
                  {selectedCount} pedido{selectedCount === 1 ? "" : "s"}{" "}
                  seleccionado{selectedCount === 1 ? "" : "s"}
                </p>
              </div>
              <button
                type="button"
                onClick={closeModal}
                disabled={loading}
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

            <form onSubmit={handleBulkSubmit} className="space-y-4">
              <div>
                <label
                  htmlFor="bulk-nuevo-estado"
                  className="mb-1.5 block text-sm font-semibold text-ink"
                >
                  Nuevo estado
                </label>
                <select
                  id="bulk-nuevo-estado"
                  value={nuevoEstadoId}
                  onChange={(event) => setNuevoEstadoId(event.target.value)}
                  disabled={loading}
                  required
                  className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
                >
                  <option value="">Selecciona un estado...</option>
                  {estadosDisponibles.map((estado) => (
                    <option key={estado.id} value={String(estado.id)}>
                      {estado.nombre}
                    </option>
                  ))}
                </select>
              </div>

              <p className="rounded-lg border border-blue-100 bg-blue-50 px-3 py-2 text-sm text-blue-800">
                Si el estado activa una automatización, Django creará los
                lotes de servicio y sus servicios externos correspondientes.
              </p>

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={closeModal}
                  disabled={loading}
                  className="rounded-lg border border-line px-4 py-2 text-sm font-semibold text-muted transition hover:bg-slate-50 disabled:cursor-not-allowed"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={loading || selectedCount === 0}
                  className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {loading ? (
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  ) : null}
                  {loading ? "Aplicando..." : "Aplicar cambio"}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {pendingLotes.length > 0 ? (
        <div
          className="fixed inset-0 z-50 flex justify-center overflow-y-auto bg-slate-900/50 p-4 backdrop-blur-sm"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              cerrarAsignacion();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="asignar-proveedor-modal-title"
            className="my-auto w-full max-w-lg rounded-2xl border border-line bg-white p-5 shadow-2xl"
          >
            <div className="mb-5 flex items-start justify-between gap-3">
              <div>
                <h2
                  id="asignar-proveedor-modal-title"
                  className="text-lg font-extrabold text-ink"
                >
                  Asignar proveedor
                </h2>
                <p className="mt-1 text-sm text-muted">
                  El estado se aplicó, pero hay varios proveedores disponibles.
                </p>
              </div>
              <button
                type="button"
                onClick={cerrarAsignacion}
                disabled={asignando}
                className="rounded-lg p-1.5 text-muted transition hover:bg-slate-100 hover:text-ink disabled:cursor-not-allowed"
                aria-label="Cerrar"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            {asignError ? (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
              >
                <AlertCircle
                  className="mt-0.5 h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                <span>{asignError}</span>
              </div>
            ) : null}

            <div className="space-y-4">
              {pendingLotes.map((lote) => (
                <div
                  key={lote.lote_id}
                  className="rounded-lg border border-amber-200 bg-amber-50 p-4"
                >
                  <p className="text-sm font-semibold text-amber-900">
                    Hay varios proveedores de {lote.tipo_label}. ¿A cuál quieres
                    asignar el lote {lote.numero}?
                  </p>
                  <select
                    value={asignaciones[lote.lote_id] ?? ""}
                    onChange={(event) =>
                      setAsignaciones((actual) => ({
                        ...actual,
                        [lote.lote_id]: event.target.value,
                      }))
                    }
                    disabled={asignando}
                    className="mt-3 w-full rounded-lg border border-amber-300 bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
                  >
                    <option value="">Selecciona un proveedor...</option>
                    {lote.proveedores.map((proveedor) => (
                      <option key={proveedor.id} value={String(proveedor.id)}>
                        {proveedor.nombre}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={cerrarAsignacion}
                disabled={asignando}
                className="rounded-lg border border-line px-4 py-2 text-sm font-semibold text-muted transition hover:bg-slate-50 disabled:cursor-not-allowed"
              >
                Asignar luego
              </button>
              <button
                type="button"
                onClick={() => void handleAsignarProveedores()}
                disabled={asignando}
                className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
              >
                {asignando ? (
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                ) : null}
                {asignando ? "Asignando..." : "Asignar proveedor"}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {solicitudProveedor ? (
        <div
          className="fixed inset-0 z-50 flex justify-center overflow-y-auto bg-slate-900/50 p-4 backdrop-blur-sm"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget && !loading) {
              setSolicitudProveedor(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="elegir-proveedor-modal-title"
            className="my-auto w-full max-w-lg rounded-2xl border border-line bg-white p-5 shadow-2xl"
          >
            <div className="mb-5 flex items-start justify-between gap-3">
              <div>
                <h2
                  id="elegir-proveedor-modal-title"
                  className="text-lg font-extrabold text-ink"
                >
                  Selecciona el proveedor
                </h2>
                <p className="mt-1 text-sm text-muted">
                  Hay varios proveedores activos. El monto se recalculará con la
                  tarifa seleccionada antes de aplicar el cambio.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSolicitudProveedor(null)}
                disabled={loading}
                className="rounded-lg p-1.5 text-muted transition hover:bg-slate-100 hover:text-ink disabled:cursor-not-allowed"
                aria-label="Cerrar"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            {proveedorError ? (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
              >
                <AlertCircle
                  className="mt-0.5 h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                <span>{proveedorError}</span>
              </div>
            ) : null}

            <label className="block text-sm font-semibold text-ink" htmlFor="proveedor-cambio-masivo">
              Proveedor de{" "}
              {solicitudProveedor.proveedores[0]?.tipo_label ??
                solicitudProveedor.tipo_servicio}
            </label>
            <select
              id="proveedor-cambio-masivo"
              value={proveedorElegido}
              onChange={(event) => {
                setProveedorElegido(event.target.value);
                setProveedorError(null);
              }}
              disabled={loading}
              className="mt-3 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:bg-slate-50"
            >
              <option value="">Selecciona un proveedor...</option>
              {solicitudProveedor.proveedores.map((proveedor) => (
                <option key={proveedor.id} value={String(proveedor.id)}>
                  {proveedor.nombre}
                </option>
              ))}
            </select>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setSolicitudProveedor(null)}
                disabled={loading}
                className="rounded-lg border border-line px-4 py-2 text-sm font-semibold text-muted transition hover:bg-slate-50 disabled:cursor-not-allowed"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={confirmarCambioConProveedor}
                disabled={loading || !proveedorElegido}
                className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? (
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                ) : null}
                {loading ? "Aplicando..." : "Aplicar con proveedor"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
