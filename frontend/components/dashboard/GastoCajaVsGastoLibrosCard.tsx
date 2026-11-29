"use client";

import { BookOpen } from "lucide-react";
import { useState } from "react";
import type { GastoCajaVsGastoLibros } from "@/lib/dashboard";
import { money } from "@/lib/format";
import { GastoCajaVsGastoLibrosChart } from "./charts";
import {
  SectionCard,
  tableClass,
  tableRowClass,
  tableWrapClass,
  tdClass,
  thClass,
} from "./ui";

const valorMaterial = (id: number | null) =>
  id === null ? "sin-material" : String(id);

export default function GastoCajaVsGastoLibrosCard({
  data,
}: {
  data: GastoCajaVsGastoLibros;
}) {
  const [seleccion, setSeleccion] = useState("todos");
  const material =
    seleccion === "todos"
      ? null
      : data.materiales.find(
          (item) => valorMaterial(item.material_id) === seleccion,
        ) ?? null;
  const serie = material ? material.serie : data.resumen;
  const totalesResumen = data.resumen.reduce(
    (acumulado, fila) => ({
      gasto_caja: acumulado.gasto_caja + fila.gasto_caja,
      gasto_libros: acumulado.gasto_libros + fila.gasto_libros,
      pendiente: fila.pendiente,
    }),
    { gasto_caja: 0, gasto_libros: 0, pendiente: 0 },
  );

  return (
    <SectionCard
      title="Gasto en caja vs gasto en libros"
      icon={<BookOpen className="h-5 w-5 text-brand" aria-hidden="true" />}
    >
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="mb-0 text-sm text-muted">
          Dinero salido de caja al pagar material frente al gasto imputado cuando se consume.
        </p>
        <select
          aria-label="Material del gráfico"
          className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink sm:w-64"
          value={seleccion}
          onChange={(event) => setSeleccion(event.target.value)}
        >
          <option value="todos">Todos los materiales</option>
          {data.materiales.map((item) => (
            <option key={valorMaterial(item.material_id)} value={valorMaterial(item.material_id)}>
              {item.material}
              {item.unidad ? ` (${item.unidad})` : ""}
            </option>
          ))}
        </select>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="rounded-lg border border-line bg-app p-3">
          <h5 className="mb-3 text-sm font-bold text-ink">
            {material ? material.material : "Todos los materiales"}
          </h5>
          <div className="h-[300px] w-full md:h-[340px]">
            <GastoCajaVsGastoLibrosChart data={serie} />
          </div>
        </div>

        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead>
              <tr>
                <th className={thClass}>Material</th>
                <th className={`${thClass} text-right`}>Gasto caja</th>
                <th className={`${thClass} text-right`}>Gasto</th>
                <th className={`${thClass} text-right`}>Pendiente</th>
              </tr>
            </thead>
            <tbody>
              <tr
                className={`${tableRowClass} ${
                  seleccion === "todos" ? "bg-slate-50" : ""
                }`}
              >
                <td className={tdClass}>
                  <button
                    type="button"
                    className="text-left font-bold text-brand hover:underline"
                    onClick={() => setSeleccion("todos")}
                  >
                    Todos
                  </button>
                </td>
                <td className={`${tdClass} text-right`}>
                  {money(totalesResumen.gasto_caja)}
                </td>
                <td className={`${tdClass} text-right`}>
                  {money(totalesResumen.gasto_libros)}
                </td>
                <td className={`${tdClass} text-right`}>
                  {money(totalesResumen.pendiente)}
                </td>
              </tr>
              {data.materiales.map((item) => (
                <tr
                  key={valorMaterial(item.material_id)}
                  className={`${tableRowClass} ${
                    seleccion === valorMaterial(item.material_id)
                      ? "bg-slate-50"
                      : ""
                  }`}
                >
                  <td className={tdClass}>
                    <button
                      type="button"
                      className="text-left font-bold text-brand hover:underline"
                      onClick={() =>
                        setSeleccion(valorMaterial(item.material_id))
                      }
                    >
                      {item.material}
                    </button>
                  </td>
                  <td className={`${tdClass} text-right`}>
                    {money(item.totales.gasto_caja)}
                  </td>
                  <td className={`${tdClass} text-right`}>
                    {money(item.totales.gasto_libros)}
                  </td>
                  <td className={`${tdClass} text-right`}>
                    {money(item.totales.pendiente)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </SectionCard>
  );
}
