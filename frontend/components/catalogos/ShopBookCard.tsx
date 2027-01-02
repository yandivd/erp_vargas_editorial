"use client";

import Link from "next/link";
import { useEffect, useState, type MouseEvent } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Heart, Plus, Share2, ShoppingBag, ShoppingCart } from "lucide-react";
import BookImage from "@/components/libros/BookImage";
import type { LibroPublico } from "@/lib/catalogos";
import { money } from "@/lib/format";
import { escribirCarrito, leerCarrito, type CarritoItem } from "@/lib/tienda";

type ShopBookCardProps = {
  libro: LibroPublico;
  favorito: boolean;
  onToggleFavorito: (libro: LibroPublico) => void;
  onClick?: (libro: LibroPublico) => void;
  href?: string;
  compact?: boolean;
  onIrAlCarrito?: () => void;
};

export default function ShopBookCard({
  libro,
  favorito,
  onToggleFavorito,
  onClick,
  href,
  compact = false,
  onIrAlCarrito,
}: ShopBookCardProps) {
  const reduceMotion = useReducedMotion();
  const [mensaje, setMensaje] = useState("");

  useEffect(() => {
    if (!mensaje) return;
    const handle = window.setTimeout(() => setMensaje(""), 5000);
    return () => window.clearTimeout(handle);
  }, [mensaje]);

  function handleAgregarCarrito(event: MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    event.stopPropagation();

    if (!libro.disponible) return;

    const item: CarritoItem = {
      libroId: libro.id,
      cantidad: 1,
      esquineros: false,
      cantosPintados: false,
    };
    const carrito = leerCarrito();
    const indice = carrito.findIndex(
      (actual) =>
        actual.libroId === item.libroId &&
        actual.esquineros === item.esquineros &&
        actual.cantosPintados === item.cantosPintados,
    );

    if (indice >= 0) {
      const next = [...carrito];
      next[indice] = { ...next[indice], cantidad: next[indice].cantidad + 1 };
      escribirCarrito(next);
    } else {
      escribirCarrito([...carrito, item]);
    }

    setMensaje("Agregado a la cesta.");
  }

  async function handleCompartir(event: MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    event.stopPropagation();

    if (!navigator.share) {
      setMensaje("Compartir no está disponible en este navegador.");
      return;
    }

    const datos = {
      title: libro.titulo,
      text: `Mira ${libro.titulo} en Vargas Editorial`,
      url: `${window.location.origin}/catalogo/${libro.id}`,
    };

    if (navigator.canShare && !navigator.canShare(datos)) {
      setMensaje("No se puede compartir este enlace.");
      return;
    }

    try {
      await navigator.share(datos);
      setMensaje("Enlace compartido.");
    } catch (error) {
      if ((error as DOMException).name !== "AbortError") {
        setMensaje("No se pudo compartir.");
      }
    }
  }

  const targetHref = href ?? (onClick ? undefined : `/catalogo/${libro.id}`);
  const iconoAccion = "h-[22px] w-[22px]";
  const botonAccion =
    "relative cursor-pointer rounded-full bg-white/95 p-3 text-slate-600 shadow-md ring-1 ring-amber-200/80 transition hover:scale-105 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-40";
  const cardProps = {
    whileHover: reduceMotion ? undefined : { y: -7, scale: 1.02, rotate: -0.4 },
    whileTap: reduceMotion ? undefined : { scale: 0.98 },
    transition: { type: "spring" as const, stiffness: 320, damping: 18 },
    className: compact
      ? "group relative flex cursor-pointer flex-col rounded-xl border border-red-500/60 bg-gradient-to-br from-white via-rose-50 to-emerald-50 p-2 text-left shadow-sm transition-shadow hover:shadow-md focus:outline-none focus:ring-2 focus:ring-amber-300/70 sm:rounded-2xl sm:border-2 sm:p-4"
      : "group relative flex cursor-pointer flex-col rounded-2xl border-2 border-red-500/70 bg-gradient-to-br from-white via-rose-50 to-emerald-50 p-3.5 text-left shadow-[0_18px_45px_-22px_rgba(0,0,0,0.85)] transition-shadow hover:shadow-[0_24px_60px_-20px_rgba(220,38,38,0.45)] focus:outline-none focus:ring-2 focus:ring-amber-300/70 sm:p-5",
  };

  const contenidoPrincipal = (
    <div className="relative flex-1">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 z-0 overflow-hidden rounded-2xl"
      >
        <div className="absolute inset-y-0 left-1/2 w-7 -translate-x-1/2 bg-gradient-to-b from-red-700 via-red-500 to-red-700 opacity-15" />
        <div className="absolute inset-x-0 top-1/2 h-7 -translate-y-1/2 bg-gradient-to-r from-emerald-700 via-emerald-500 to-emerald-700 opacity-15" />
      </div>

      {!compact ? (
        <svg
          aria-hidden="true"
          viewBox="0 0 64 40"
          className="absolute left-1/2 top-0 z-20 h-10 w-16 -translate-x-1/2 -translate-y-1/2 drop-shadow-[0_4px_6px_rgba(0,0,0,0.25)]"
        >
          <path d="M32 24C18 10 4 12 8 24c3 9 16 8 24 0Z" fill="#b91c1c" stroke="#fbbf24" strokeWidth="2" />
          <path d="M32 24C46 10 60 12 56 24c-3 9-16 8-24 0Z" fill="#b91c1c" stroke="#fbbf24" strokeWidth="2" />
          <circle cx="32" cy="24" r="5" fill="#fbbf24" stroke="#fef3c7" strokeWidth="1.5" />
        </svg>
      ) : null}

      <div className="pointer-events-none relative z-20 flex h-full flex-col">
        <BookImage
          libro={libro}
          className={
            compact
              ? "mb-1.5 aspect-[3/4.2] w-full rounded-md ring-1 ring-red-200/60 sm:mb-3 sm:rounded-lg"
              : "mb-3 aspect-[3/4.2] w-full max-w-[220px] self-center rounded-lg ring-1 ring-red-200/60 sm:mb-4 sm:max-w-none sm:aspect-[3/4]"
          }
          imgClassName="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]"
        />
        <div className="mt-auto flex flex-col">
          <div className="flex items-start justify-between gap-1 sm:gap-3">
            <div className="min-w-0">
              <h3 className={compact ? "line-clamp-2 text-[11px] font-bold leading-tight text-ink sm:text-sm" : "truncate text-lg font-bold text-ink"}>{libro.titulo}</h3>
              <p className={compact ? "truncate text-[10px] leading-tight text-muted sm:text-[11px]" : "truncate text-sm text-muted"}>
                {libro.autor || "Autor desconocido"}
              </p>
            </div>
            {!compact && !libro.disponible ? (
              <span className="shrink-0 rounded-full border border-amber-300/70 bg-amber-50 px-2 py-1 text-[11px] font-semibold text-amber-800">
                Agotado
              </span>
            ) : null}
          </div>

          {!compact && libro.descripcion ? <p className="mt-2 line-clamp-2 text-sm text-muted">{libro.descripcion}</p> : null}

          <div className={compact ? "mt-1 flex flex-col gap-0.5 pt-1 sm:mt-auto sm:flex-row sm:items-center sm:justify-between sm:gap-2 sm:pt-3" : "mt-auto flex items-center justify-between gap-3 pt-4"}>
            <div className="min-w-0">
              <span className={compact ? "block text-[11px] font-bold leading-tight text-red-700 sm:text-sm" : "block text-lg font-bold text-red-700"}>{money(libro.precio_usd ?? 0, "USD")}</span>
              <span className={compact ? "block text-[10px] leading-tight text-muted sm:text-[11px]" : "block text-xs text-muted"}>~ {money(libro.precio_cup_referencia ?? libro.precio_cup ?? libro.precio, "CUP")} (al cambio de hoy)</span>
            </div>
            {!compact ? (
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700">
                <ShoppingBag className="h-4 w-4" aria-hidden="true" />
                Ver detalle
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {targetHref ? (
        <Link
          href={targetHref}
          className="absolute inset-0 z-30 rounded-2xl"
          aria-label={`Ver detalle de ${libro.titulo}`}
        >
          <span className="sr-only">Ver detalle</span>
        </Link>
      ) : null}
    </div>
  );

  const pieAcciones = (
    <div
      onClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => event.stopPropagation()}
      className="pointer-events-auto relative z-40 mt-2.5 flex cursor-default flex-col gap-2 sm:mt-3"
    >
      {mensaje ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-1.5 text-[11px] font-semibold text-emerald-800 shadow-sm sm:text-xs"
        >
          <span>{mensaje}</span>
          {mensaje === "Agregado a la cesta." ? (
            onIrAlCarrito ? (
              <button
                type="button"
                onClick={onIrAlCarrito}
                className="shrink-0 cursor-pointer rounded-full bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white transition hover:bg-emerald-700 sm:text-[11px]"
              >
                Ir a la cesta
              </button>
            ) : (
              <Link
                href="/catalogo?tab=cesta"
                className="shrink-0 cursor-pointer rounded-full bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white transition hover:bg-emerald-700 sm:text-[11px]"
              >
                Ir a la cesta
              </Link>
            )
          ) : null}
        </div>
      ) : null}

      <div className="flex items-center justify-center gap-2 border-t border-red-100 pt-2.5 sm:pt-3">
        <button
          type="button"
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            onToggleFavorito(libro);
          }}
          className={botonAccion}
          aria-label={favorito ? "Quitar de favoritos" : "Añadir a favoritos"}
          aria-pressed={favorito}
        >
          <Heart className={`${iconoAccion} ${favorito ? "fill-red-500 text-red-500" : "text-slate-400 hover:text-red-500"}`} aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={handleAgregarCarrito}
          disabled={!libro.disponible}
          className={botonAccion}
          aria-label="Agregar a la cesta"
          title={libro.disponible ? "Agregar a la cesta" : "Libro agotado"}
        >
          <span className="relative block">
            <ShoppingCart className={`${iconoAccion} text-emerald-600`} aria-hidden="true" />
            <Plus className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-red-600 p-px text-white" aria-hidden="true" />
          </span>
        </button>
        <button
          type="button"
          onClick={handleCompartir}
          className={botonAccion}
          aria-label="Compartir libro"
          title="Compartir libro"
        >
          <Share2 className={`${iconoAccion} text-sky-600`} aria-hidden="true" />
        </button>
      </div>
    </div>
  );

  return (
    <motion.article
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onClick={
        onClick
          ? (event) => {
              event.preventDefault();
              event.stopPropagation();
              onClick(libro);
            }
          : undefined
      }
      onKeyDown={
        onClick
          ? (event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                event.stopPropagation();
                onClick(libro);
              }
            }
          : undefined
      }
      {...cardProps}
    >
      {contenidoPrincipal}
      {pieAcciones}
    </motion.article>
  );
}
