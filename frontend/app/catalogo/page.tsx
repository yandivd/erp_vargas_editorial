"use client";

import Image from "next/image";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Heart, Loader2 } from "lucide-react";
import AutoCarousel from "@/components/catalogos/AutoCarousel";
import BookCatalog from "@/components/catalogos/BookCatalog";
import CartDrawer from "@/components/catalogos/CartDrawer";
import CatalogoBanners from "@/components/catalogos/CatalogoBanners";
import CatalogoNavbar from "@/components/catalogos/CatalogoNavbar";
import ShopBookCard from "@/components/catalogos/ShopBookCard";
import { CatalogoDecoracion } from "@/components/catalogos/CatalogoDecoracion";
import { fetchBanners, type BannerPublico } from "@/lib/banners";
import { fetchCatalogoLibro, fetchCatalogoPage, fetchRecomendaciones, type LibroPublico } from "@/lib/catalogos";
import { fetchDecoracionTema, normalizarTemaDecoracion, type TemaDecoracion } from "@/lib/decoracion";
import { escribirCarrito, escribirFavoritos, precioItem, sanitizarCarritoPorConfig, useCarrito, useFavoritos, type CarritoItem } from "@/lib/tienda";
import { fetchAcabadosConfigPublic, type AcabadosConfig } from "@/lib/configuracion";

const PER_PAGE = 20;
const SEARCH_DEBOUNCE_MS = 350;

type TabId = "catalogo" | "favoritos";

function mismoItem(a: CarritoItem, b: CarritoItem): boolean {
  return a.libroId === b.libroId && a.esquineros === b.esquineros && a.cantosPintados === b.cantosPintados;
}

function getRandomSeed(): string {
  if (typeof window === "undefined") return "catalogo";
  const key = "vargas_catalogo_seed";
  const existing = window.sessionStorage.getItem(key);
  if (existing) return existing;
  const seed = String(Math.floor(Math.random() * 1_000_000_000));
  window.sessionStorage.setItem(key, seed);
  return seed;
}

export default function CatalogoPage() {
  const searchParams = useSearchParams();
  const tabParam = searchParams.get("tab");
  const [tab, setTab] = useState<TabId>(tabParam === "favoritos" ? "favoritos" : "catalogo");
  const [carritoAbierto, setCarritoAbierto] = useState(tabParam === "carrito" || tabParam === "cesta" || searchParams.get("carrito") === "1" || searchParams.get("cesta") === "1");
  const [tema, setTema] = useState<TemaDecoracion>("navidad");
  const [acabadosConfig, setAcabadosConfig] = useState<AcabadosConfig>({ esquineros: true, cantos_pintados: true });
  const [banners, setBanners] = useState<BannerPublico[]>([]);
  const [query, setQuery] = useState(searchParams.get("q") ?? "");

  useEffect(() => {
    const c = new AbortController();
    fetchDecoracionTema(c.signal).then((t) => setTema(normalizarTemaDecoracion(t)));
    fetchAcabadosConfigPublic(c.signal).then(setAcabadosConfig);
    return () => c.abort();
  }, []);

  useEffect(() => {
    const c = new AbortController();
    fetchBanners(c.signal).then(setBanners);
    return () => c.abort();
  }, []);

  useEffect(() => {
    const t = searchParams.get("tab");
    const nextTab = t === "favoritos" || t === "catalogo" ? t : null;
    const openCart = t === "carrito" || t === "cesta" || searchParams.get("carrito") === "1" || searchParams.get("cesta") === "1";
    if (!nextTab && !openCart) return;
    queueMicrotask(() => {
      if (nextTab) setTab((prev) => (prev === nextTab ? prev : nextTab));
      if (openCart) setCarritoAbierto(true);
    });
  }, [searchParams]);

  useEffect(() => {
    const q = searchParams.get("q");
    if (q === null) return;
    queueMicrotask(() => setQuery(q));
  }, [searchParams]);

  const favoritos = useFavoritos();
  const carrito = useCarrito();
  const favoritosSet = useMemo(() => new Set(favoritos), [favoritos]);

  useEffect(() => {
    if (carrito.length === 0) return;
    const saneado = sanitizarCarritoPorConfig(carrito, acabadosConfig);
    const changed = JSON.stringify(saneado) !== JSON.stringify(carrito);
    if (changed) escribirCarrito(saneado);
  }, [acabadosConfig, carrito]);

  // Recomendaciones personalizadas
  const [recomendados, setRecomendados] = useState<LibroPublico[]>([]);
  const [loadingRecs, setLoadingRecs] = useState(true);
  const [recLabel, setRecLabel] = useState("Recomendaciones para ti");

  // Más vendidos
  const [masVendidos, setMasVendidos] = useState<LibroPublico[]>([]);
  const [loadingVendidos, setLoadingVendidos] = useState(true);

  // Ediciones especiales
  const [edicionesEspeciales, setEdicionesEspeciales] = useState<LibroPublico[]>([]);
  const [loadingEspeciales, setLoadingEspeciales] = useState(true);

  // Todos los libros (aleatorio + búsqueda + infinite scroll)
  const [books, setBooks] = useState<LibroPublico[]>([]);
  const [appliedQuery, setAppliedQuery] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(true);
  const [loadingInitial, setLoadingInitial] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [seed] = useState(getRandomSeed);

  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const debounceRef = useRef<number | null>(null);
  const requestIdRef = useRef(0);
  const loadingMoreRef = useRef(false);

  // Favoritos/cesta data
  const [favoritosLibros, setFavoritosLibros] = useState<LibroPublico[]>([]);
  const [cargandoFavoritos, setCargandoFavoritos] = useState(true);
  const [errorFavoritos, setErrorFavoritos] = useState<string | null>(null);
  const [carritoLibros, setCarritoLibros] = useState<Record<number, LibroPublico>>({});
  const [cargandoCarrito, setCargandoCarrito] = useState(false);

  useEffect(() => () => { if (debounceRef.current !== null) window.clearTimeout(debounceRef.current); }, []);

  // Recomendaciones: usa favoritos si existen; si no, usa top vendidos como fallback
  useEffect(() => {
    const controller = new AbortController();
    let cancelado = false;
    const TARGET_MIN = 5;
    const TARGET_MAX = 10;

    const pushUnique = (dest: LibroPublico[], seen: Set<number>, items: LibroPublico[]) => {
      for (const item of items) {
        if (seen.has(item.id)) continue;
        seen.add(item.id);
        dest.push(item);
        if (dest.length >= TARGET_MAX) break;
      }
    };

    async function cargar() {
      setLoadingRecs(true);
      try {
        const seen = new Set<number>();
        const acumulado: LibroPublico[] = [];

        if (favoritos.length > 0) {
          const favId = favoritos[favoritos.length - 1];
          const [favLibro, recs] = await Promise.all([
            fetchCatalogoLibro(favId, controller.signal).catch(() => null),
            fetchRecomendaciones(favId, favoritos, controller.signal).catch(() => []),
          ]);
          if (cancelado) return;

          pushUnique(acumulado, seen, recs);
          setRecLabel(favLibro ? `Porque te gustó ${favLibro.titulo}` : "Recomendaciones para ti");

          // Si faltan, buscar "un nivel más arriba": recomendaciones de los libros ya recomendados.
          if (acumulado.length < TARGET_MIN) {
            const seedIds = acumulado.slice(0, 3).map((b) => b.id);
            const secondLevel = await Promise.all(
              seedIds.map((id) =>
                fetchRecomendaciones(id, [...favoritos, ...acumulado.map((b) => b.id)], controller.signal).catch(() => []),
              ),
            );
            if (cancelado) return;
            for (const group of secondLevel) {
              pushUnique(acumulado, seen, group);
              if (acumulado.length >= TARGET_MAX) break;
            }
          }
        } else {
          setRecLabel("Recomendaciones para ti");
        }

        // Rellenar con más vendidos si aún faltan (sin duplicados/favoritos ya vistos).
        if (acumulado.length < TARGET_MIN) {
          const fallback = await fetchCatalogoPage({
            page: 1,
            perPage: 12,
            ordering: "-ventas",
            signal: controller.signal,
          });
          if (cancelado) return;
          pushUnique(
            acumulado,
            seen,
            fallback.books.filter((b) => !favoritosSet.has(b.id)),
          );
        }

        if (!cancelado) setRecomendados(acumulado.slice(0, TARGET_MAX));
      } catch {
        if (!cancelado) setRecomendados([]);
      } finally {
        if (!cancelado) setLoadingRecs(false);
      }
    }
    cargar();
    return () => { cancelado = true; controller.abort(); };
  }, [favoritos, favoritosSet]);

  // Más vendidos
  useEffect(() => {
    const controller = new AbortController();
    let cancelado = false;
    async function cargar() {
      setLoadingVendidos(true);
      try {
        const res = await fetchCatalogoPage({ page: 1, perPage: 10, ordering: "-ventas", signal: controller.signal });
        if (!cancelado) setMasVendidos(res.books);
      } catch {
        if (!cancelado) setMasVendidos([]);
      } finally {
        if (!cancelado) setLoadingVendidos(false);
      }
    }
    cargar();
    return () => { cancelado = true; controller.abort(); };
  }, []);

  // Ediciones especiales
  useEffect(() => {
    const controller = new AbortController();
    let cancelado = false;
    async function cargar() {
      setLoadingEspeciales(true);
      try {
        const res = await fetchCatalogoPage({
          page: 1,
          perPage: 10,
          edicionEspecial: true,
          signal: controller.signal,
        });
        if (!cancelado) setEdicionesEspeciales(res.books);
      } catch {
        if (!cancelado) setEdicionesEspeciales([]);
      } finally {
        if (!cancelado) setLoadingEspeciales(false);
      }
    }
    cargar();
    return () => { cancelado = true; controller.abort(); };
  }, []);

  // Todos los libros: aleatorio o búsqueda
  useEffect(() => {
    const controller = new AbortController();
    const requestId = ++requestIdRef.current;
    const requestedPage = page;
    const ordering = appliedQuery ? undefined : "random";

    fetchCatalogoPage({
      page: requestedPage,
      perPage: PER_PAGE,
      query: appliedQuery,
      ordering,
      seed: ordering === "random" ? seed : undefined,
      signal: controller.signal,
    })
      .then(({ books: nextBooks, pagination }) => {
        if (requestId !== requestIdRef.current) return;
        setBooks((current) => (requestedPage === 1 ? nextBooks : [...current, ...nextBooks]));
        setHasNext(Boolean(pagination?.has_next));
        setError(null);
      })
      .catch((requestError: unknown) => {
        if (controller.signal.aborted || requestId !== requestIdRef.current) return;
        setError(requestError instanceof Error ? requestError.message : "No se pudo cargar el catálogo.");
        setHasNext(false);
      })
      .finally(() => {
        if (controller.signal.aborted || requestId !== requestIdRef.current) return;
        loadingMoreRef.current = false;
        setLoadingInitial(false);
        setLoadingMore(false);
      });

    return () => controller.abort();
  }, [appliedQuery, page, reloadKey, seed]);

  const loadMore = useCallback(() => {
    if (loadingInitial || loadingMore || loadingMoreRef.current || !hasNext) return;
    loadingMoreRef.current = true;
    setLoadingMore(true);
    setPage((p) => p + 1);
  }, [hasNext, loadingInitial, loadingMore]);

  useEffect(() => {
    if (tab !== "catalogo") return;
    const sentinel = sentinelRef.current;
    if (!sentinel) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) loadMore();
    }, { rootMargin: "400px 0px" });
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [loadMore, tab]);

  const handleQueryChange = useCallback((value: string) => {
    setQuery(value);
    if (debounceRef.current !== null) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      debounceRef.current = null;
      requestIdRef.current += 1;
      loadingMoreRef.current = false;
      setBooks([]);
      setPage(1);
      setHasNext(true);
      setError(null);
      setLoadingInitial(true);
      setLoadingMore(false);
      setAppliedQuery(value.trim());
      setReloadKey((k) => k + 1);
    }, SEARCH_DEBOUNCE_MS);
  }, [setQuery]);

  const retry = useCallback(() => {
    requestIdRef.current += 1;
    setError(null);
    setHasNext(true);
    if (books.length === 0) setLoadingInitial(true);
    else { loadingMoreRef.current = true; setLoadingMore(true); }
    setReloadKey((k) => k + 1);
  }, [books.length]);

  // Favoritos tab data
  useEffect(() => {
    if (tab !== "favoritos") return;
    const controller = new AbortController();
    let cancelado = false;
    async function cargarFavoritos() {
      if (favoritos.length === 0) {
        setFavoritosLibros([]); setCargandoFavoritos(false); setErrorFavoritos(null); return;
      }
      setCargandoFavoritos(true); setErrorFavoritos(null);
      try {
        const libros = await Promise.all(favoritos.map((id) => fetchCatalogoLibro(id, controller.signal).catch(() => null)));
        if (cancelado) return;
        setFavoritosLibros(libros.filter((l): l is LibroPublico => l !== null));
      } catch (e: unknown) {
        if (cancelado || controller.signal.aborted) return;
        setErrorFavoritos(e instanceof Error ? e.message : "No se pudieron cargar los favoritos.");
      } finally {
        if (!cancelado) setCargandoFavoritos(false);
      }
    }
    cargarFavoritos();
    return () => { cancelado = true; controller.abort(); };
  }, [tab, favoritos]);

  // Cesta data
  useEffect(() => {
    if (!carritoAbierto) return;
    const missing = Array.from(new Set(carrito.map((i) => i.libroId))).filter((id) => !carritoLibros[id]);
    if (missing.length === 0) return;
    const controller = new AbortController();
    let cancelado = false;
    async function cargarCarrito() {
      setCargandoCarrito(true);
      try {
        const libros = await Promise.all(missing.map((id) => fetchCatalogoLibro(id, controller.signal).catch(() => null)));
        if (cancelado) return;
        setCarritoLibros((actual) => {
          const next = { ...actual }; let cambio = false;
          libros.forEach((l) => { if (l && !next[l.id]) { next[l.id] = l; cambio = true; } });
          return cambio ? next : actual;
        });
      } finally {
        if (!cancelado) setCargandoCarrito(false);
      }
    }
    cargarCarrito();
    return () => { cancelado = true; controller.abort(); };
  }, [carritoAbierto, carrito, carritoLibros]);

  function handleToggleFavorito(libro: LibroPublico) {
    escribirFavoritos(favoritos.includes(libro.id) ? favoritos.filter((id) => id !== libro.id) : [...favoritos, libro.id]);
  }

  const carritoCount = useMemo(() => carrito.reduce((t, i) => t + i.cantidad, 0), [carrito]);
  const totalCarrito = useMemo(() => carrito.reduce((t, item) => {
    const libro = carritoLibros[item.libroId];
    return libro ? t + precioItem(libro, item) * item.cantidad : t;
  }, 0), [carrito, carritoLibros]);

  function actualizarCantidad(item: CarritoItem, delta: number) {
    escribirCarrito(carrito.map((c) => (mismoItem(c, item) ? { ...c, cantidad: c.cantidad + delta } : c)).filter((c) => c.cantidad > 0));
  }
  function quitarDelCarrito(item: CarritoItem) {
    escribirCarrito(carrito.filter((c) => !mismoItem(c, item)));
  }
  function vaciarCarrito() {
    if (carrito.length === 0) return;
    if (!window.confirm("¿Vaciar toda la cesta?")) return;
    escribirCarrito([]);
  }

  const bgImage = tema === "halloween"
    ? "radial-gradient(circle at top, rgba(251,146,60,0.14), transparent 35%), linear-gradient(to bottom, #0b0614 0%, #1a1025 55%, #09040f 100%)"
    : tema === "ninguno"
      ? "linear-gradient(to bottom, #020617 0%, #0f172a 55%, #020617 100%)"
      : "url('/img/navidad/stars.svg'), linear-gradient(to bottom, #020617 0%, #0f172a 55%, #020617 100%)";
  const titleClass = tema === "halloween" ? "from-orange-300 via-amber-100 to-orange-300" : "from-amber-200 via-yellow-50 to-amber-200";

  return (
    <div
      className="relative min-h-screen overflow-x-clip bg-slate-950"
      style={{ backgroundImage: bgImage, backgroundRepeat: tema === "navidad" ? "repeat, no-repeat" : "no-repeat", backgroundSize: "cover" }}
    >
      <CatalogoDecoracion tema={tema} />
      <CatalogoNavbar
        query={query}
        onQueryChange={handleQueryChange}
        seccion={tab}
        onSeccionChange={setTab}
        onCarritoClick={() => setCarritoAbierto(true)}
        favoritosCount={favoritos.length}
        carritoCount={carritoCount}
      />
      <CatalogoBanners banners={banners} />
      <div className="relative z-10 mx-auto max-w-7xl px-4 pb-20 pt-8 md:px-8">
        <header className="mb-8 text-center">
          <h1 className={`bg-gradient-to-r ${titleClass} bg-clip-text text-4xl font-black tracking-tight text-transparent drop-shadow-[0_2px_10px_rgba(251,191,36,0.25)] md:text-5xl`}>Vargas Editorial</h1>
          <p className="mt-2 text-sm text-slate-300 md:text-base">Catálogo público de encuadernación y edición.</p>
        </header>

        {tab === "catalogo" ? (
          <div className="space-y-8">
            {/* Sección 1: Recomendaciones personalizadas */}
            <section className="rounded-2xl border border-white/10 bg-slate-900/70 p-4 shadow-2xl shadow-black/30 backdrop-blur md:p-6">
              <div className="mb-4">
                <h2 className="text-xl font-extrabold text-amber-100">{recLabel}</h2>
                <p className="mt-1 text-sm text-slate-400">
                  {favoritos.length > 0 ? "Selección basada en tus favoritos y compras de otros clientes." : "Descubre títulos populares de Vargas Editorial."}
                </p>
              </div>
              {loadingRecs ? (
                <div className="flex items-center gap-2 py-8 text-sm text-slate-400"><Loader2 className="h-4 w-4 animate-spin" />Cargando recomendaciones...</div>
              ) : recomendados.length > 0 ? (
                <AutoCarousel itemCount={recomendados.length} ariaLabel="Recomendaciones">
                  <div className="flex gap-3 sm:gap-4" style={{ minWidth: "max-content" }}>
                    {recomendados.map((libro) => (
                      <div key={libro.id} className="w-[220px] shrink-0 snap-start sm:w-[260px] lg:w-[280px]">
                        <ShopBookCard libro={libro} favorito={favoritosSet.has(libro.id)} onToggleFavorito={handleToggleFavorito} href={`/catalogo/${libro.id}`} onIrAlCarrito={() => setCarritoAbierto(true)} />
                      </div>
                    ))}
                  </div>
                </AutoCarousel>
              ) : (
                <p className="text-sm text-slate-400">Marca favoritos para recibir recomendaciones personalizadas.</p>
              )}
            </section>

            <div className="overflow-hidden rounded-2xl border border-amber-300/20 shadow-2xl shadow-black/30">
              <Image
                src="/img/catalogo/banner-1.png"
                alt="Banner Vargas Editorial"
                width={1921}
                height={721}
                className="h-auto w-full object-cover"
                sizes="(max-width: 1280px) 100vw, 1280px"
              />
            </div>

            {/* Sección 2: Más vendidos */}
            <section className="rounded-2xl border border-white/10 bg-slate-900/70 p-4 shadow-2xl shadow-black/30 backdrop-blur md:p-6">
              <div className="mb-4">
                <h2 className="text-xl font-extrabold text-amber-100">Más vendidos</h2>
                <p className="mt-1 text-sm text-slate-400">Los títulos más pedidos por nuestros clientes.</p>
              </div>
              {loadingVendidos ? (
                <div className="flex items-center gap-2 py-8 text-sm text-slate-400"><Loader2 className="h-4 w-4 animate-spin" />Cargando más vendidos...</div>
              ) : masVendidos.length > 0 ? (
                <AutoCarousel itemCount={masVendidos.length} ariaLabel="Más vendidos">
                  <div className="flex gap-3 sm:gap-4" style={{ minWidth: "max-content" }}>
                    {masVendidos.map((libro) => (
                      <div key={libro.id} className="w-[220px] shrink-0 snap-start sm:w-[260px] lg:w-[280px]">
                        <ShopBookCard libro={libro} favorito={favoritosSet.has(libro.id)} onToggleFavorito={handleToggleFavorito} href={`/catalogo/${libro.id}`} onIrAlCarrito={() => setCarritoAbierto(true)} />
                      </div>
                    ))}
                  </div>
                </AutoCarousel>
              ) : (
                <p className="text-sm text-slate-400">Aún no hay datos de ventas.</p>
              )}
            </section>

            {/* Sección 3: Ediciones especiales */}
            {loadingEspeciales || edicionesEspeciales.length > 0 ? (
              <section className="rounded-2xl border border-white/10 bg-slate-900/70 p-4 shadow-2xl shadow-black/30 backdrop-blur md:p-6">
                <div className="mb-4">
                  <h2 className="text-xl font-extrabold text-amber-100">Ediciones especiales</h2>
                  <p className="mt-1 text-sm text-slate-400">Títulos con acabados y detalles exclusivos.</p>
                </div>
                {loadingEspeciales ? (
                  <div className="flex items-center gap-2 py-8 text-sm text-slate-400"><Loader2 className="h-4 w-4 animate-spin" />Cargando ediciones especiales...</div>
                ) : (
                  <AutoCarousel itemCount={edicionesEspeciales.length} ariaLabel="Ediciones especiales">
                    <div className="flex gap-3 sm:gap-4" style={{ minWidth: "max-content" }}>
                      {edicionesEspeciales.map((libro) => (
                        <div key={libro.id} className="w-[220px] shrink-0 snap-start sm:w-[260px] lg:w-[280px]">
                          <ShopBookCard libro={libro} favorito={favoritosSet.has(libro.id)} onToggleFavorito={handleToggleFavorito} href={`/catalogo/${libro.id}`} onIrAlCarrito={() => setCarritoAbierto(true)} />
                        </div>
                      ))}
                    </div>
                  </AutoCarousel>
                )}
              </section>
            ) : null}

            {/* Sección 4: Todos los libros */}
            <BookCatalog
              books={books}
              query={query}
              onQueryChange={handleQueryChange}
              error={error}
              loadingInitial={loadingInitial}
              loadingMore={loadingMore}
              hasNext={hasNext}
              onRetry={retry}
              sentinelRef={sentinelRef}
              favoritos={favoritosSet}
              onToggleFavorito={handleToggleFavorito}
              onIrAlCarrito={() => setCarritoAbierto(true)}
              mostrarBuscador={false}
            />
          </div>
        ) : null}

        {tab === "favoritos" ? (
          <section className="rounded-2xl border border-white/10 bg-slate-900/70 p-4 shadow-2xl shadow-black/30 backdrop-blur md:p-6">
            <div className="mb-6">
              <h2 className="text-xl font-extrabold text-amber-100">Tus favoritos</h2>
              <p className="mt-1 text-sm text-slate-400">Los libros que guardaste para comprar más tarde.</p>
            </div>
            {cargandoFavoritos ? (
              <div className="flex items-center justify-center gap-2 py-12 text-sm font-medium text-slate-400"><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />Cargando favoritos...</div>
            ) : errorFavoritos ? (
              <p className="rounded-lg border border-red-400/30 bg-red-950/40 px-4 py-6 text-center text-sm text-red-200">{errorFavoritos}</p>
            ) : favoritosLibros.length === 0 ? (
              <div className="px-4 py-12 text-center text-sm text-slate-400">
                <Heart className="mx-auto mb-3 h-8 w-8 text-slate-600" aria-hidden="true" />
                <p className="font-semibold text-slate-200">Aún no tienes libros favoritos.</p>
                <p className="mt-1">Toca el corazón (o el regalo) en cualquier libro para guardarlo aquí.</p>
              </div>
            ) : (
              <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                {favoritosLibros.map((libro) => (
                  <ShopBookCard key={libro.id} libro={libro} favorito={favoritosSet.has(libro.id)} onToggleFavorito={handleToggleFavorito} href={`/catalogo/${libro.id}`} onIrAlCarrito={() => setCarritoAbierto(true)} />
                ))}
              </div>
            )}
          </section>
        ) : null}
      </div>
      <CartDrawer
        abierto={carritoAbierto}
        onClose={() => setCarritoAbierto(false)}
        items={carrito}
        libros={carritoLibros}
        precioItem={precioItem}
        total={totalCarrito}
        cargando={cargandoCarrito}
        onCantidad={actualizarCantidad}
        onQuitar={quitarDelCarrito}
        onVaciar={vaciarCarrito}
        acabadosConfig={acabadosConfig}
      />
    </div>
  );
}
