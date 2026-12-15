import { AlertTriangle, ClipboardList, SearchX } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";
import CrearEntregaModal from "@/components/entregas/CrearEntregaModal";
import NuevoPedidoModal from "@/components/pedidos/NuevoPedidoModal";
import PedidosContentSkeleton from "@/components/pedidos/PedidosContentSkeleton";
import PedidosFilters from "@/components/pedidos/PedidosFilters";
import PedidosPagination from "@/components/pedidos/PedidosPagination";
import PedidosTable from "@/components/pedidos/PedidosTable";
import {
  apiFetch,
  apiFetchEnvelope,
  type ApiPagination,
} from "@/lib/api";
import {
  type EstadoPedido,
  type PedidoListItem,
} from "@/lib/pedidos";

export const dynamic = "force-dynamic";

type PageProps = {
  searchParams: Promise<{
    search?: string;
    estado?: string;
    page?: string;
    en_taller?: string;
    orden?: string;
    estancados?: string;
    por_confirmar?: string;
    acabado?: string;
  }>;
};

type PedidosContentProps = {
  search: string;
  estado: string;
  enTaller: boolean;
  orden: string;
  estancados: boolean;
  porConfirmar: boolean;
  acabado: string;
  page: number;
};

export default async function PedidosPage({ searchParams }: PageProps) {
  const params = await searchParams;
  const search = (params.search ?? "").trim();
  const estado = (params.estado ?? "").trim();
  const estancados =
    params.estancados === "true" || params.estancados === "1";
  const porConfirmar = params.por_confirmar === "true" || params.por_confirmar === "1";
  const enTaller = params.en_taller
    ? params.en_taller !== "false" && params.en_taller !== "0"
    : !estancados && !porConfirmar;
  const orden = (params.orden ?? "").trim();
  const acabadoRaw = (params.acabado ?? "").trim().toLowerCase();
  const acabado = acabadoRaw === "cantos" || acabadoRaw === "esquineros" ? acabadoRaw : "";
  const parsedPage = Number(params.page ?? "1");
  const page =
    Number.isInteger(parsedPage) && parsedPage > 0 ? parsedPage : 1;

  return (
    <div>
      <PageHeader enTaller={enTaller} estancados={estancados} porConfirmar={porConfirmar} />
      <ViewTabs
        enTaller={enTaller && !porConfirmar}
        search={search}
        orden={orden}
        estancados={estancados}
        porConfirmar={porConfirmar}
        acabado={acabado}
      />

      {estancados ? (
        <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <strong>Vista del dashboard: Pedidos estancados.</strong> Más de 5
          días sin avanzar de estado.
          <Link
            href="/pedidos?en_taller=false"
            className="ml-1 font-semibold text-red-700 underline"
          >
            Ver todos los pedidos
          </Link>
        </div>
      ) : null}
      {porConfirmar ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>Pedidos por confirmar.</strong> Creados desde la web; confírmalos cuando llegue el anticipo. Se eliminan automáticamente a los 5 días.
        </div>
      ) : null}

      <Suspense fallback={<PedidosContentSkeleton />}>
        <PedidosContent
          search={search}
          estado={estado}
          enTaller={enTaller && !porConfirmar}
          orden={orden}
          estancados={estancados}
          porConfirmar={porConfirmar}
          acabado={acabado}
          page={page}
        />
      </Suspense>
    </div>
  );
}

async function PedidosContent({
  search,
  estado,
  enTaller,
  orden,
  estancados,
  porConfirmar,
  acabado,
  page,
}: PedidosContentProps) {
  const query = new URLSearchParams();
  query.set("page", String(page));
  query.set("per_page", "20");
  if (search) {
    query.set("search", search);
  }
  if (porConfirmar) {
    query.set("estado", "Por Confirmar");
  } else if (estado) {
    query.set("estado", estado);
  }
  if (enTaller) {
    query.set("en_taller", "true");
  }
  if (estancados) {
    query.set("estancados", "true");
  }
  if (orden) {
    query.set("orden", orden);
  }
  if (acabado) {
    query.set("acabado", acabado);
  }

  const [estados, pedidosResult] = await Promise.all([
    apiFetch<EstadoPedido[]>("pedidos/estados").catch(() => []),
    apiFetchEnvelope<PedidoListItem[]>(`pedidos?${query.toString()}`)
      .then((envelope) => ({ envelope, error: null }))
      .catch((error: unknown) => ({
        envelope: null,
        error:
          error instanceof Error
            ? error.message
            : "No se pudieron cargar los pedidos.",
      })),
  ]);

  if (pedidosResult.error || !pedidosResult.envelope) {
    return (
      <div className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        <div>
          <strong>No se pudieron cargar los pedidos.</strong>
          <div>{pedidosResult.error}</div>
        </div>
      </div>
    );
  }

  const pedidos = pedidosResult.envelope.data;
  const pagination = pedidosResult.envelope.pagination as
    | ApiPagination
    | null
    | undefined;

  return (
    <>
      <PedidosFilters
        estados={estados}
        initialSearch={search}
        initialEstado={porConfirmar ? "Por Confirmar" : estado}
        enTaller={enTaller}
        initialOrden={orden}
        estancados={estancados}
        porConfirmar={porConfirmar}
        initialAcabado={acabado}
      />

      <section className="rounded-xl border border-line bg-white p-4 shadow-[0_4px_6px_-1px_rgba(0,0,0,0.02)] md:p-6">
        {pedidos.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-4 py-12 text-center text-muted">
            <SearchX className="mb-3 h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="font-semibold text-ink">
              {porConfirmar
                ? "No hay pedidos por confirmar"
                : estancados
                  ? "No hay pedidos estancados con estos filtros"
                  : enTaller
                    ? "No hay pedidos en taller con estos filtros"
                    : "No encontramos pedidos"}
            </p>
            <p className="mt-1 text-sm">
              {porConfirmar
                ? "Cuando un cliente confirme desde la web, aparecerá aquí."
                : estancados
                  ? "Todos los pedidos activos han avanzado en los últimos 5 días."
                  : enTaller
                    ? "Prueba con otro estado del taller o limpia la búsqueda."
                    : "Ajusta la búsqueda o el filtro de estado."}
            </p>
          </div>
        ) : (
          <>
            <PedidosTable pedidos={pedidos} estados={estados} porConfirmar={porConfirmar} />

            {pagination ? (
              <PedidosPagination
                pagination={pagination}
                search={search}
                estado={porConfirmar ? "Por Confirmar" : estado}
                enTaller={enTaller}
                orden={orden}
                estancados={estancados}
                porConfirmar={porConfirmar}
                acabado={acabado}
              />
            ) : null}
          </>
        )}
      </section>

      {typeof pagination?.count === "number" ? (
        <div className="mt-4 flex justify-end">
          <div className="rounded-lg border border-line bg-white px-3 py-2 text-sm text-muted">
            <span className="font-bold text-ink">{pagination.count}</span>{" "}
            {porConfirmar
              ? "por confirmar"
              : estancados
                ? "pedidos estancados"
                : enTaller
                  ? "en taller"
                  : `resultado${pagination.count === 1 ? "" : "s"}`}
          </div>
        </div>
      ) : null}
    </>
  );
}

function PageHeader({
  enTaller = false,
  estancados = false,
  porConfirmar = false,
}: {
  enTaller?: boolean;
  estancados?: boolean;
  porConfirmar?: boolean;
}) {
  return (
    <div className="mb-5 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-ink">
          <ClipboardList className="h-7 w-7 text-brand" aria-hidden="true" />
          Pedidos
        </h1>
        <p className="mt-1 text-sm text-muted">
          {porConfirmar
            ? "Pedidos web pendientes de confirmación de pago."
            : estancados
              ? "Pedidos activos con más de 5 días sin avanzar de estado."
              : enTaller
                ? "Pedidos activos en producción, desde impresión hasta encuadernado."
                : "Órdenes del taller, anticipos y estado de producción."}
        </p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <CrearEntregaModal />
        <NuevoPedidoModal />
      </div>
    </div>
  );
}

function ViewTabs({
  enTaller,
  search,
  orden,
  estancados,
  porConfirmar,
  acabado = "",
}: {
  enTaller: boolean;
  search: string;
  orden: string;
  estancados: boolean;
  porConfirmar: boolean;
  acabado?: string;
}) {
  const params = new URLSearchParams();
  if (search) {
    params.set("search", search);
  }
  if (orden) {
    params.set("orden", orden);
  }
  if (estancados) {
    params.set("estancados", "true");
  }
  if (acabado) {
    params.set("acabado", acabado);
  }

  const tallerParams = new URLSearchParams(params);
  tallerParams.set("en_taller", "true");
  const tallerQuery = tallerParams.toString();

  const todosParams = new URLSearchParams(params);
  todosParams.set("en_taller", "false");
  const todosQuery = todosParams.toString();

  const confirmarParams = new URLSearchParams(params);
  confirmarParams.set("en_taller", "false");
  confirmarParams.set("por_confirmar", "true");
  const confirmarQuery = confirmarParams.toString();

  const baseClass =
    "inline-flex items-center rounded-lg px-4 py-2 text-sm font-semibold transition";
  const activeClass = "bg-brand text-white shadow-sm";
  const inactiveClass = "text-muted hover:bg-slate-100 hover:text-ink";

  return (
    <div className="mb-4 inline-flex rounded-xl border border-line bg-white p-1 shadow-[0_4px_6px_-1px_rgba(0,0,0,0.02)]">
      <Link
        href={`/pedidos?${tallerQuery}`}
        className={`${baseClass} ${enTaller && !porConfirmar ? activeClass : inactiveClass}`}
        aria-current={enTaller && !porConfirmar ? "page" : undefined}
      >
        En Taller
      </Link>
      <Link
        href={`/pedidos?${confirmarQuery}`}
        className={`${baseClass} ${porConfirmar ? activeClass : inactiveClass}`}
        aria-current={porConfirmar ? "page" : undefined}
      >
        Por Confirmar
      </Link>
      <Link
        href={`/pedidos?${todosQuery}`}
        className={`${baseClass} ${!enTaller && !porConfirmar ? activeClass : inactiveClass}`}
        aria-current={!enTaller && !porConfirmar ? "page" : undefined}
      >
        Todos
      </Link>
    </div>
  );
}
