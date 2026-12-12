import { NextResponse, type NextRequest } from "next/server";
import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  accessCookieOptions,
  clearedCookieOptions,
} from "@/lib/authCookies";
import { isTokenExpired, refreshAccessToken } from "@/lib/authTokens";

const PUBLIC_PREFIXES = ["/fidelidad/", "/mi-tarjeta/", "/api/"];

function isCatalogPublicPath(pathname: string): boolean {
  return pathname === "/catalogo" || pathname.startsWith("/catalogo/") || pathname.startsWith("/mi-tarjeta/");
}

function isPublicPath(pathname: string): boolean {
  return (
    pathname === "/login" ||
    pathname === "/catalogo" ||
    pathname === "/tarjeta" ||
    pathname.startsWith("/catalogo/") ||
    PUBLIC_PREFIXES.some((prefix) => pathname.startsWith(prefix))
  );
}

function loginRedirect(request: NextRequest): NextResponse {
  const { pathname, search } = request.nextUrl;
  const loginUrl = new URL("/login", request.url);
  loginUrl.searchParams.set("next", `${pathname}${search}`);
  return NextResponse.redirect(loginUrl);
}

async function catalogoHabilitado(request: NextRequest): Promise<boolean> {
  const base = (process.env.DJANGO_API_URL || process.env.NEXT_PUBLIC_DJANGO_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
  try {
    const res = await fetch(`${base}/configuracion/catalogo/`, {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    const data = (await res.json().catch(() => null)) as { ok?: boolean; data?: { habilitado?: boolean } } | null;
    if (!res.ok || !data || data.ok !== true) return false; // si backend responde mal, cerrar catálogo
    return data.data?.habilitado !== false;
  } catch {
    // fallback a la ruta interna (mismo origen) antes de fail-open
    try {
      const url = new URL("/api/catalogo/estado", request.url);
      const res = await fetch(url, { cache: "no-store", headers: { Accept: "application/json" } });
      const data = (await res.json().catch(() => null)) as { ok?: boolean; data?: { habilitado?: boolean } } | null;
      if (res.ok && data?.ok) return data.data?.habilitado !== false;
    } catch { /* noop */ }
    return true; // fail-open solo si no hay forma de consultar
  }
}

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (isCatalogPublicPath(pathname)) {
    if (pathname === "/catalogo/cerrado") return NextResponse.next();
    const habilitado = await catalogoHabilitado(request);
    if (!habilitado) {
      const url = new URL("/catalogo/cerrado", request.url);
      return NextResponse.redirect(url);
    }
    return NextResponse.next();
  }

  if (isPublicPath(pathname)) {
    return NextResponse.next();
  }

  const accessToken = request.cookies.get(ACCESS_COOKIE)?.value;

  if (accessToken && !isTokenExpired(accessToken)) {
    return NextResponse.next();
  }

  const refreshToken = request.cookies.get(REFRESH_COOKIE)?.value;

  if (refreshToken) {
    const outcome = await refreshAccessToken(refreshToken);

    if (outcome.status === "ok") {
      request.cookies.set(ACCESS_COOKIE, outcome.access);

      const response = NextResponse.next({
        request: { headers: request.headers },
      });

      response.cookies.set(
        ACCESS_COOKIE,
        outcome.access,
        accessCookieOptions(),
      );

      return response;
    }

    if (outcome.status === "invalid") {
      const response = loginRedirect(request);
      response.cookies.set(REFRESH_COOKIE, "", clearedCookieOptions());
      return response;
    }
  }

  return loginRedirect(request);
}

export const config = {
  matcher: [
    "/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)",
  ],
};
