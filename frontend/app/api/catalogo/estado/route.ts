import { NextResponse } from "next/server";

const DJANGO_API = (process.env.DJANGO_API_URL || process.env.NEXT_PUBLIC_DJANGO_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

export async function GET() {
  try {
    const res = await fetch(`${DJANGO_API}/configuracion/catalogo/`, {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok !== true) {
      // Si Django respondió pero no OK, no asumir habilitado.
      return NextResponse.json(
        { ok: true, data: { habilitado: false, mensaje: "Hoy estamos cerrados. Pero pronto volveremos. Gracias." } },
        { status: 200 },
      );
    }
    return NextResponse.json(data, { status: 200 });
  } catch {
    // fail-open solo ante error de red para no tumbar catálogo por caída temporal
    return NextResponse.json({ ok: true, data: { habilitado: true, mensaje: "Hoy estamos cerrados. Pero pronto volveremos. Gracias." } });
  }
}
