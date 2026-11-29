"use client";

import { useState, type FormEvent } from "react";
import { AlertTriangle, ArrowDownToLine, HandCoins, Save } from "lucide-react";
import { KpiCard, SectionCard } from "@/components/dashboard/ui";
import { apiFetch } from "@/lib/api";
import { guardarParametros } from "@/lib/configuracion";
import type { DashboardDistribucionUtilidades } from "@/lib/dashboard";
import { formatDateTime, money, number } from "@/lib/format";

const CLAVES_PARTICIPACION = [
  "participacion_dueno_1",
  "participacion_dueno_2",
] as const;

const DESCRIPCIONES_PARTICIPACION = [
  "Porcentaje de participación del primer dueño en la distribución de utilidades",
  "Porcentaje de participación del segundo dueño en la distribución de utilidades",
] as const;

function valorParticipacion(
  data: DashboardDistribucionUtilidades,
  indice: number,
): string {
  if (indice === 0) {
    return String(data.parametros.participacion_dueno_1);
  }
  if (indice === 1) {
    return String(data.parametros.participacion_dueno_2);
  }
  return "0";
}

export default function DistribucionUtilidadesTab({
  data,
}: {
  data: DashboardDistribucionUtilidades;
}) {
  const [actual, setActual] = useState(data);
  const [propietarioId, setPropietarioId] = useState(
    String(data.participaciones.propietarios[0]?.id ?? ""),
  );
  const [importe, setImporte] = useState("");
  const [moneda, setMoneda] = useState<"CUP" | "USD">("CUP");
  const [metodo, setMetodo] = useState("EFECTIVO");
  const [tasa, setTasa] = useState("");
  const [observaciones, setObservaciones] = useState("");
  const [error, setError] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [porcentajes, setPorcentajes] = useState<Record<number, string>>(() =>
    Object.fromEntries(
      data.participaciones.propietarios.map((propietario, indice) => [
        propietario.id,
        valorParticipacion(data, indice),
      ]),
    ),
  );
  const [errorParticipacion, setErrorParticipacion] = useState("");
  const [mensajeParticipacion, setMensajeParticipacion] = useState("");
  const [guardandoParticipacion, setGuardandoParticipacion] = useState(false);

  const { kpis, desglose, participaciones, historial, parametros } = actual;
  const propietarios = participaciones.propietarios;

  async function recargar() {
    const actualizado = await apiFetch<DashboardDistribucionUtilidades>(
      "/api/bff/retiros-utilidades/?modo=global",
    );
    setActual(actualizado);
    setPorcentajes(
      Object.fromEntries(
        actualizado.participaciones.propietarios.map((propietario, indice) => [
          propietario.id,
          valorParticipacion(actualizado, indice),
        ]),
      ),
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setGuardando(true);
    try {
      const body: Record<string, unknown> = {
        propietario_id: Number(propietarioId),
        importe: Number(importe),
        moneda,
        metodo,
        observaciones,
      };
      if (moneda === "USD" && tasa) {
        body.tasa = Number(tasa);
      }
      await apiFetch("/api/bff/retiros-utilidades/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      setImporte("");
      setTasa("");
      setObservaciones("");
      await recargar();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo registrar el retiro.");
    } finally {
      setGuardando(false);
    }
  }

  async function handleGuardarParticipacion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorParticipacion("");
    setMensajeParticipacion("");

    const editables = propietarios.slice(0, 2).map((propietario, indice) => ({
      clave: CLAVES_PARTICIPACION[indice],
      valor: porcentajes[propietario.id] ?? "0",
      descripcion: DESCRIPCIONES_PARTICIPACION[indice],
    }));
    const valores = editables.map((item) => Number(item.valor));

    if (
      valores.some(
        (valor) => !Number.isFinite(valor) || valor < 0 || valor > 100,
      )
    ) {
      setErrorParticipacion("Los porcentajes deben estar entre 0 y 100.");
      return;
    }

    const total = valores.reduce((suma, valor) => suma + valor, 0);
    if (Math.abs(total - 100) > 0.0001) {
      setErrorParticipacion(
        `Los porcentajes suman ${number(total)}%, deben sumar 100%.`,
      );
      return;
    }

    setGuardandoParticipacion(true);
    try {
      await guardarParametros(editables);
      setMensajeParticipacion("Participación guardada.");
      await recargar();
    } catch (err) {
      setErrorParticipacion(
        err instanceof Error
          ? err.message
          : "No se pudo guardar la participación.",
      );
    } finally {
      setGuardandoParticipacion(false);
    }
  }

  return (
    <>
      <SectionCard
        title="Utilidad Retirable"
        icon={<HandCoins className="h-5 w-5 text-brand" aria-hidden="true" />}
      >
        <div className="grid gap-3 md:grid-cols-3">
          <KpiCard
            label="Utilidad retirable"
            value={money(kpis.utilidad_retirable)}
            sub="Máximo que se puede distribuir sin comprometer la operación"
            tone="emerald"
            valueClassName="text-emerald-600"
          />
          <KpiCard
            label="Efectivo valorado"
            value={money(kpis.efectivo_cup)}
            sub={`CUP ${money(desglose.efectivo.saldo_cup)} · USD ${number(desglose.efectivo.saldo_usd)}`}
            tone="blue"
          />
          <KpiCard
            label="Utilidad acumulada"
            value={money(kpis.utilidad_acumulada_cup)}
            sub="Pedidos entregados menos costos y gastos operativos"
            tone="violet"
          />
        </div>
        <div className="mt-4 rounded-lg border border-line bg-app px-3 py-2 text-xs text-muted">
          U = MAX(0, MIN(C - (O × (1 + Reserva)), P)) · Reserva{" "}
          {number(parametros.porcentaje_reserva_seguridad)}% · Tasa{" "}
          {number(parametros.tasa_cambio)} CUP/USD
        </div>
      </SectionCard>

      <SectionCard title="Desglose" icon={<ArrowDownToLine className="h-5 w-5 text-brand" aria-hidden="true" />}>
        <div className="grid gap-3 md:grid-cols-2">
          {[
            { label: "Efectivo (C + USD convertido)", value: kpis.efectivo_cup, tone: "emerald" as const },
            { label: "Obligaciones", value: desglose.obligaciones.total, tone: "amber" as const },
            { label: "Salarios pendientes", value: kpis.salarios_pendientes_cup, tone: "orange" as const },
            { label: `Reserva (${number(desglose.obligaciones.reserva_porcentaje)}%)`, value: kpis.reserva_cup, tone: "blue" as const },
            { label: "Obligaciones con reserva", value: desglose.obligaciones.total_con_reserva, tone: "red" as const },
            { label: "Utilidad acumulada (P)", value: desglose.utilidad_acumulada.total, tone: "violet" as const },
            { label: "Ingresos de pedidos entregados", value: desglose.utilidad_acumulada.ingresos, tone: "cyan" as const },
            { label: "Costos de producción", value: desglose.utilidad_acumulada.costos_produccion, tone: "pink" as const },
            { label: "Gastos operativos reales", value: desglose.utilidad_acumulada.gastos_operativos, tone: "neutral" as const },
            { label: "Retiros ya distribuidos", value: desglose.utilidad_acumulada.distribuciones, tone: "red" as const },
            { label: "Gasto fijo mensual (O)", value: parametros.gasto_operativo_fijo_mensual, tone: "neutral" as const },
            { label: "Deuda con proveedores (O)", value: desglose.obligaciones.deuda_proveedores, tone: "amber" as const },
            { label: "Total retirado históricamente", value: kpis.total_retirado_cup, tone: "red" as const },
          ].map((fila) => (
            <div
              key={fila.label}
              className="flex items-center justify-between gap-3 rounded-lg border border-line bg-app px-3 py-2"
            >
              <span className="text-sm text-muted">{fila.label}</span>
              <span className="text-sm font-bold text-ink">{money(fila.value)}</span>
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="Participación de dueños">
        {!participaciones.valido ? (
          <div className="mb-3 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-800">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            Los porcentajes suman {number(participaciones.total_porcentaje)}%, no 100%.
          </div>
        ) : null}
        <form
          onSubmit={handleGuardarParticipacion}
          className="mb-4 flex flex-wrap items-end gap-3 rounded-lg border border-line bg-app p-3"
        >
          {propietarios.slice(0, 2).map((propietario) => (
            <label
              key={propietario.id}
              className="flex min-w-[180px] flex-1 flex-col gap-1 text-xs font-bold text-muted"
            >
              {propietario.nombre} (%)
              <input
                type="number"
                min="0"
                max="100"
                step="0.01"
                value={porcentajes[propietario.id] ?? "0"}
                onChange={(event) =>
                  setPorcentajes((prev) => ({
                    ...prev,
                    [propietario.id]: event.target.value,
                  }))
                }
                className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink outline-none focus:border-brand focus:ring-2 focus:ring-brand/20"
                required
              />
            </label>
          ))}
          <button
            type="submit"
            disabled={guardandoParticipacion || propietarios.length === 0}
            className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-bold text-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Save className="h-4 w-4" aria-hidden="true" />
            {guardandoParticipacion ? "Guardando..." : "Guardar participación"}
          </button>
          {errorParticipacion ? (
            <span className="text-sm text-red-600">{errorParticipacion}</span>
          ) : null}
          {mensajeParticipacion ? (
            <span className="text-sm text-emerald-600">{mensajeParticipacion}</span>
          ) : null}
        </form>
        <div className="grid gap-3 md:grid-cols-2">
          {propietarios.map((propietario) => (
            <div key={propietario.id} className="rounded-lg border border-line bg-app p-4">
              <div className="text-sm font-bold text-ink">{propietario.nombre}</div>
              <div className="mt-1 text-xs text-muted">
                Participación {number(propietario.porcentaje)}%
              </div>
              <div className="mt-2 text-lg font-extrabold text-brand">
                {money(propietario.monto_disponible)}
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="Registrar retiro de utilidades">
        <form onSubmit={handleSubmit} className="grid gap-3 md:grid-cols-5">
          <label className="flex flex-col gap-1 text-xs font-bold text-muted">
            Propietario
            <select
              value={propietarioId}
              onChange={(event) => setPropietarioId(event.target.value)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
              required
            >
              {propietarios.map((propietario) => (
                <option key={propietario.id} value={propietario.id}>
                  {propietario.nombre}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-muted">
            Importe
            <input
              type="number"
              min="0.01"
              step="0.01"
              value={importe}
              onChange={(event) => setImporte(event.target.value)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
              required
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-muted">
            Moneda
            <select
              value={moneda}
              onChange={(event) => setMoneda(event.target.value as "CUP" | "USD")}
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
            >
              <option value="CUP">CUP</option>
              <option value="USD">USD</option>
            </select>
          </label>
          {moneda === "USD" ? (
            <label className="flex flex-col gap-1 text-xs font-bold text-muted">
              Tasa CUP/USD
              <input
                type="number"
                min="0.0001"
                step="0.0001"
                value={tasa}
                onChange={(event) => setTasa(event.target.value)}
                className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
                required
              />
            </label>
          ) : null}
          <label className="flex flex-col gap-1 text-xs font-bold text-muted">
            Método
            <select
              value={metodo}
              onChange={(event) => setMetodo(event.target.value)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
            >
              <option value="EFECTIVO">Efectivo</option>
              <option value="TRANSFERENCIA">Transferencia</option>
              <option value="TARJETA">Tarjeta</option>
              <option value="OTRO">Otro</option>
            </select>
          </label>
          <label className="md:col-span-5 flex flex-col gap-1 text-xs font-bold text-muted">
            Observaciones
            <input
              value={observaciones}
              onChange={(event) => setObservaciones(event.target.value)}
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
            />
          </label>
          <div className="md:col-span-5 flex items-center gap-3">
            <button
              type="submit"
              disabled={guardando || propietarios.length === 0}
              className="rounded-lg bg-brand px-4 py-2 text-sm font-bold text-white disabled:cursor-not-allowed disabled:opacity-50"
            >
              {guardando ? "Registrando..." : "Registrar retiro"}
            </button>
            {error ? <span className="text-sm text-red-600">{error}</span> : null}
          </div>
        </form>
      </SectionCard>

      <SectionCard title="Historial de retiros">
        {historial.length === 0 ? (
          <p className="text-sm text-muted">No hay retiros registrados en el período.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-xs uppercase text-muted">
                <tr>
                  <th className="py-2 pr-3">Fecha</th>
                  <th className="py-2 pr-3">Propietario</th>
                  <th className="py-2 pr-3">Origen</th>
                  <th className="py-2 pr-3">Importe</th>
                  <th className="py-2 pr-3">Equivalente CUP</th>
                  <th className="py-2 pr-3">Método</th>
                  <th className="py-2">Observaciones</th>
                </tr>
              </thead>
              <tbody>
                {historial.map((retiro) => (
                  <tr key={`${retiro.origen}-${retiro.id}`} className="border-t border-line">
                    <td className="py-2 pr-3">{formatDateTime(retiro.fecha)}</td>
                    <td className="py-2 pr-3">{retiro.propietario}</td>
                    <td className="py-2 pr-3">{retiro.origen}</td>
                    <td className="py-2 pr-3">{money(retiro.importe, retiro.moneda)}</td>
                    <td className="py-2 pr-3">{money(retiro.monto_cup_equivalente)}</td>
                    <td className="py-2 pr-3">{retiro.metodo}</td>
                    <td className="py-2">{retiro.observaciones || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </>
  );
}
