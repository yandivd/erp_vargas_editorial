"use client";

import { useEffect, useState } from "react";
import { Ban, Database, RefreshCw, Search } from "lucide-react";
import {
  anularRegistro,
  fetchDbEditor,
  type DbEditorModelo,
  type DbEditorRegistro,
} from "@/lib/configuracion";
import { formatDateTime, integer, money } from "@/lib/format";

type Columna = {
  key: string;
  label: string;
  format?: "money" | "integer" | "date";
  align?: "right";
};

const MODELOS: {
  id: DbEditorModelo;
  label: string;
  columnas: Columna[];
}[] = [
  {
    id: "pedido",
    label: "Pedidos",
    columnas: [
      { key: "referencia", label: "Pedido" },
      { key: "cliente", label: "Cliente" },
      { key: "libro", label: "Libro" },
      { key: "cantidad", label: "Cant.", format: "integer", align: "right" },
      { key: "precio_venta", label: "Venta", format: "money", align: "right" },
      { key: "estado", label: "Estado" },
      { key: "fecha", label: "Fecha", format: "date" },
    ],
  },
  {
    id: "movimiento_caja",
    label: "Movimientos de caja",
    columnas: [
      { key: "fecha", label: "Fecha", format: "date" },
      { key: "tipo", label: "Tipo" },
      { key: "categoria", label: "Categoría" },
      { key: "monto", label: "Monto", format: "money", align: "right" },
      { key: "moneda", label: "Moneda" },
      { key: "concepto", label: "Concepto" },
    ],
  },
  {
    id: "movimiento_inventario",
    label: "Movimientos de inventario",
    columnas: [
      { key: "fecha", label: "Fecha", format: "date" },
      { key: "tipo", label: "Tipo" },
      { key: "material", label: "Material" },
      { key: "cantidad", label: "Cant.", format: "integer", align: "right" },
      { key: "costo_total", label: "Costo", format: "money", align: "right" },
      { key: "pedido_id", label: "Pedido", align: "right" },
    ],
  },
  {
    id: "servicio_externo",
    label: "Servicios externos",
    columnas: [
      { key: "tipo", label: "Tipo" },
      { key: "pedido_id", label: "Pedido", align: "right" },
      { key: "proveedor", label: "Proveedor" },
      { key: "monto", label: "Monto", format: "money", align: "right" },
      { key: "estado", label: "Estado" },
      { key: "fecha", label: "Fecha", format: "date" },
    ],
  },
];

const inputClass =
  "w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none focus:border-brand focus:ring-2 focus:ring-brand/20";

const tdClass = "border-b border-line px-2 py-2 align-top text-ink";
const thClass =
  "border-b border-line px-2 py-2 text-left text-xs font-bold uppercase tracking-wide text-muted";

type Usuario = {
  is_superuser?: boolean;
};

function valorCelda(registro: DbEditorRegistro, columna: Columna) {
  const valor = registro[columna.key];
  if (columna.format === "money") {
    return money(valor as number);
  }
  if (columna.format === "integer") {
    return integer(valor as number);
  }
  if (columna.format === "date") {
    return formatDateTime(valor as string) || "—";
  }
  if (valor === null || valor === undefined || valor === "") {
    return "—";
  }
  return String(valor);
}

export default function DbEditor() {
  const [autorizado, setAutorizado] = useState<boolean | null>(null);
  const [modelo, setModelo] = useState<DbEditorModelo>("pedido");
  const [busqueda, setBusqueda] = useState("");
  const [registros, setRegistros] = useState<DbEditorRegistro[]>([]);
  const [cargando, setCargando] = useState(false);
  const [anulando, setAnulando] = useState<number | null>(null);
  const [refresco, setRefresco] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);

  const configuracion = MODELOS.find((item) => item.id === modelo) ?? MODELOS[0];

  useEffect(() => {
    let cancelado = false;
    fetch("/api/bff/auth/me", { headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : null))
      .then((payload: unknown) => {
        if (cancelado) {
          return;
        }
        const data =
          payload && typeof payload === "object" && "data" in payload
            ? (payload as { data?: Usuario }).data
            : (payload as Usuario | null);
        setAutorizado(Boolean(data?.is_superuser));
      })
      .catch(() => {
        if (!cancelado) {
          setAutorizado(false);
        }
      });
    return () => {
      cancelado = true;
    };
  }, []);

  useEffect(() => {
    if (!autorizado) {
      return;
    }

    let cancelado = false;
    const timer = window.setTimeout(() => {
      setCargando(true);
      setError(null);
      fetchDbEditor(modelo, busqueda)
        .then((data) => {
          if (!cancelado) {
            setRegistros(data);
          }
        })
        .catch((requestError: unknown) => {
          if (!cancelado) {
            setError(
              requestError instanceof Error
                ? requestError.message
                : "No se pudieron cargar los registros.",
            );
          }
        })
        .finally(() => {
          if (!cancelado) {
            setCargando(false);
          }
        });
    }, 300);

    return () => {
      cancelado = true;
      window.clearTimeout(timer);
    };
  }, [autorizado, modelo, busqueda, refresco]);

  async function anular(id: number) {
    if (
      !window.confirm(
        "¿Anular este registro? Se revertirán los efectos sobre caja e inventario y no se podrá deshacer.",
      )
    ) {
      return;
    }
    setAnulando(id);
    setError(null);
    setMensaje(null);
    try {
      await anularRegistro(modelo, id);
      setMensaje("Registro anulado. Se revirtieron sus automatizaciones.");
      setRefresco((valor) => valor + 1);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "No se pudo anular el registro.",
      );
    } finally {
      setAnulando(null);
    }
  }

  if (autorizado === null) {
    return (
      <section className="rounded-xl border border-line bg-white p-6 text-sm text-muted">
        Verificando permisos...
      </section>
    );
  }

  if (!autorizado) {
    return (
      <section className="rounded-xl border border-line bg-white p-6">
        <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
          <Database className="h-5 w-5" />Editor de base de datos
        </h2>
        <p className="mt-2 text-sm text-muted">
          Solo un superusuario puede ver y anular registros.
        </p>
      </section>
    );
  }

  return (
    <section className="rounded-xl border border-line bg-white p-4 shadow-sm md:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
          <Database className="h-5 w-5" />Editor de base de datos
        </h2>
        <button
          type="button"
          onClick={() => setRefresco((valor) => valor + 1)}
          disabled={cargando}
          className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm font-semibold text-ink transition hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw className="h-4 w-4" />Actualizar
        </button>
      </div>

      <p className="mb-4 text-xs text-muted">
        Anular conserva el registro para auditoría, pero lo excluye de los
        reportes y revierte los movimientos de caja e inventario asociados.
      </p>

      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-semibold text-ink">
          Tabla
          <select
            className={inputClass}
            value={modelo}
            onChange={(event) => {
              setModelo(event.target.value as DbEditorModelo);
              setMensaje(null);
            }}
          >
            {MODELOS.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm font-semibold text-ink">
          Buscar
          <span className="relative mt-1 block">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
            <input
              className={`${inputClass} pl-9`}
              value={busqueda}
              onChange={(event) => setBusqueda(event.target.value)}
              placeholder="Folio, cliente, concepto, material..."
            />
          </span>
        </label>
      </div>

      {mensaje ? (
        <p
          role="status"
          className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          {mensaje}
        </p>
      ) : null}
      {error ? (
        <p
          role="alert"
          className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {error}
        </p>
      ) : null}

      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className={thClass}>ID</th>
              {configuracion.columnas.map((columna) => (
                <th
                  key={columna.key}
                  className={`${thClass} ${columna.align === "right" ? "text-right" : ""}`}
                >
                  {columna.label}
                </th>
              ))}
              <th className={thClass}>Estado</th>
              <th className={thClass}>Acción</th>
            </tr>
          </thead>
          <tbody>
            {cargando ? (
              <tr>
                <td className={`${tdClass} text-muted`} colSpan={configuracion.columnas.length + 3}>
                  Cargando registros...
                </td>
              </tr>
            ) : registros.length ? (
              registros.map((registro) => {
                const id = Number(registro.id);
                const anulado = Boolean(registro.anulado);
                return (
                  <tr
                    key={id}
                    className={anulado ? "bg-slate-50 text-muted" : "hover:bg-slate-50"}
                  >
                    <td className={tdClass}>{id}</td>
                    {configuracion.columnas.map((columna) => (
                      <td
                        key={columna.key}
                        className={`${tdClass} ${columna.align === "right" ? "text-right" : ""}`}
                      >
                        {valorCelda(registro, columna)}
                      </td>
                    ))}
                    <td className={tdClass}>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[0.62rem] font-bold uppercase tracking-wide ${
                          anulado
                            ? "border-slate-200 bg-slate-100 text-slate-500"
                            : "border-emerald-200 bg-emerald-50 text-emerald-600"
                        }`}
                      >
                        {anulado ? "Anulado" : "Activo"}
                      </span>
                    </td>
                    <td className={tdClass}>
                      <button
                        type="button"
                        disabled={anulado || anulando === id}
                        onClick={() => void anular(id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <Ban className="h-3.5 w-3.5" />
                        {anulando === id ? "Anulando..." : "Anular"}
                      </button>
                    </td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td className={`${tdClass} text-muted`} colSpan={configuracion.columnas.length + 3}>
                  No hay registros.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
