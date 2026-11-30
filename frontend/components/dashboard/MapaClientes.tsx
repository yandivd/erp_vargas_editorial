"use client";

import "leaflet/dist/leaflet.css";

import type { FeatureCollection, Geometry } from "geojson";
import { useEffect, useMemo, useState } from "react";
import { GeoJSON, MapContainer, TileLayer, useMap } from "react-leaflet";
import type { ClienteDistribucion } from "@/lib/clientes";

type GeoProps = {
  province?: string;
  municipality?: string;
  country?: string;
  region?: string;
  province_id?: string;
  DPA_province_code?: string;
  DPA_municipality_code?: string;
};

const PROVINCIAS_OCCIDENTE = new Set([
  "artemisa",
  "la habana",
  "mayabeque",
  "matanzas",
  "pinar del rio",
]);

const CENTRO_FOCO: [number, number] = [22.95, -82.55];
const ZOOM_FOCO = 10;

function normalizar(valor: string | undefined): string {
  return String(valor ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function claveMunicipio(provincia: string | undefined, municipio: string | undefined): string {
  return `${normalizar(provincia)}|${normalizar(municipio)}`;
}

function colorParaTotal(total: number, maximo: number): string {
  if (total <= 0) {
    return "#e2e8f0";
  }
  const razon = Math.min(1, total / Math.max(1, maximo));
  const claro = [226, 247, 239];
  const oscuro = [6, 95, 70];
  const canales = claro.map((valor, indice) =>
    Math.round(valor + (oscuro[indice] - valor) * razon),
  );
  return `rgb(${canales.join(", ")})`;
}

function AjustarVista() {
  const mapa = useMap();

  useEffect(() => {
    mapa.setView(CENTRO_FOCO, ZOOM_FOCO, { animate: false });
  }, [mapa]);

  return null;
}

export default function MapaClientes({ compact = false }: { compact?: boolean }) {
  const [geojson, setGeojson] = useState<FeatureCollection<Geometry, GeoProps> | null>(
    null,
  );
  const [distribucion, setDistribucion] = useState<ClienteDistribucion[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let activo = true;

    async function cargar() {
      try {
        const [respuestaGeo, respuestaClientes] = await Promise.all([
          fetch("/geojson/cuba_municipios.geojson", { cache: "no-store" }),
          fetch("/api/bff/clientes/mapa-distribucion/", { cache: "no-store" }),
        ]);

        if (!respuestaGeo.ok) {
          throw new Error("No se pudo cargar el GeoJSON de municipios.");
        }

        if (!respuestaClientes.ok) {
          throw new Error("No se pudo cargar la distribución de clientes.");
        }

        const datosGeo =
          (await respuestaGeo.json()) as FeatureCollection<Geometry, GeoProps>;
        const datosClientes =
          (await respuestaClientes.json()) as ClienteDistribucion[];

        if (!Array.isArray(datosClientes)) {
          throw new Error("La distribución de clientes no tiene el formato esperado.");
        }

        if (!activo) {
          return;
        }

        setGeojson(datosGeo);
        setDistribucion(datosClientes);
        setError(null);
      } catch (errorCarga) {
        if (activo) {
          setError(
            errorCarga instanceof Error
              ? errorCarga.message
              : "No se pudo cargar el mapa de clientes.",
          );
        }
      } finally {
        if (activo) {
          setCargando(false);
        }
      }
    }

    void cargar();

    return () => {
      activo = false;
    };
  }, []);

  const totalesPorMunicipio = useMemo(
    () =>
      new Map(
        distribucion.map((item) => [
          claveMunicipio(item.provincia, item.municipio),
          item.total,
        ]),
      ),
    [distribucion],
  );

  const maximo = useMemo(
    () => distribucion.reduce((mayor, item) => Math.max(mayor, item.total), 0),
    [distribucion],
  );

  const totalClientes = useMemo(
    () => distribucion.reduce((suma, item) => suma + item.total, 0),
    [distribucion],
  );

  const geojsonOccidente = useMemo(() => {
    if (!geojson) {
      return null;
    }
    return {
      type: "FeatureCollection",
      features: geojson.features.filter((feature) =>
        PROVINCIAS_OCCIDENTE.has(normalizar(feature.properties?.province)),
      ),
    } as FeatureCollection<Geometry, GeoProps>;
  }, [geojson]);

  if (cargando) {
    return (
      <div className="flex h-[420px] items-center justify-center rounded-lg border border-line bg-app text-sm text-muted">
        Cargando mapa…
      </div>
    );
  }

  if (error || !geojsonOccidente) {
    return (
      <div className="flex h-[420px] items-center justify-center rounded-lg border border-red-200 bg-red-50 px-4 text-center text-sm text-red-700">
        {error ?? "No se pudo cargar el mapa de clientes."}
      </div>
    );
  }

  return (
    <>
      <div
        className={
          compact
            ? "mb-3 grid grid-cols-2 gap-2"
            : "mb-4 grid grid-cols-2 gap-3 md:grid-cols-3"
        }
      >
        <div
          className={`rounded-lg border border-line bg-app ${compact ? "p-2" : "p-3"}`}
        >
          <div className="text-[0.7rem] font-bold uppercase tracking-wide text-muted">
            Clientes ubicados
          </div>
          <div
            className={`mt-1 font-extrabold text-ink ${compact ? "text-base" : "text-xl"}`}
          >
            {totalClientes}
          </div>
        </div>
        <div
          className={`rounded-lg border border-line bg-app ${compact ? "p-2" : "p-3"}`}
        >
          <div className="text-[0.7rem] font-bold uppercase tracking-wide text-muted">
            Municipios con clientes
          </div>
          <div
            className={`mt-1 font-extrabold text-ink ${compact ? "text-base" : "text-xl"}`}
          >
            {distribucion.length}
          </div>
        </div>
        <div
          className={`rounded-lg border border-line bg-app ${compact ? "hidden" : "p-3"}`}
        >
          <div className="text-[0.7rem] font-bold uppercase tracking-wide text-muted">
            Provincias incluidas
          </div>
          <div className="mt-1 text-xl font-extrabold text-ink">5</div>
        </div>
      </div>

      <div
        className={
          compact
            ? "h-[320px] w-full overflow-hidden rounded-lg border border-line"
            : "h-[480px] w-full overflow-hidden rounded-lg border border-line md:h-[560px]"
        }
      >
        <MapContainer
          center={CENTRO_FOCO}
          zoom={ZOOM_FOCO}
          minZoom={8}
          maxZoom={13}
          scrollWheelZoom
          className="h-full w-full"
        >
          <AjustarVista />
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          <GeoJSON
            data={geojsonOccidente}
            style={(feature) => {
              const total =
                totalesPorMunicipio.get(
                  claveMunicipio(
                    feature?.properties?.province as string | undefined,
                    feature?.properties?.municipality as string | undefined,
                  ),
                ) ?? 0;
              return {
                color: "#ffffff",
                weight: 1,
                fillColor: colorParaTotal(total, maximo),
                fillOpacity: total > 0 ? 0.9 : 0.35,
              };
            }}
            onEachFeature={(feature, layer) => {
              const propiedades = feature.properties as GeoProps | null;
              const total =
                totalesPorMunicipio.get(
                  claveMunicipio(propiedades?.province, propiedades?.municipality),
                ) ?? 0;
              layer.bindTooltip(
                `Municipio: ${propiedades?.municipality ?? "Desconocido"} - ${total} clientes`,
                { sticky: true, direction: "top" },
              );
            }}
          />
        </MapContainer>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-3 text-[0.7rem] text-muted">
        <span className="font-bold uppercase tracking-wide">Densidad</span>
        <span>0</span>
        <div
          className="h-2 w-40 rounded-full border border-line"
          style={{
            background: "linear-gradient(to right, #e2e8f0, #d1fae5, #34d399, #065f46)",
          }}
        />
        <span>{maximo}</span>
      </div>
    </>
  );
}
