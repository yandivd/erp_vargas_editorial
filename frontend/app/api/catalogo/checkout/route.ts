import { NextResponse, type NextRequest } from "next/server";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest): Promise<NextResponse> {
  const djangoApiUrl = process.env.DJANGO_API_URL;

  if (!djangoApiUrl) {
    return NextResponse.json(
      { ok: false, error: "Falta DJANGO_API_URL en el servidor." },
      { status: 500 },
    );
  }

  const baseUrl = djangoApiUrl.replace(/\/+$/, "");
  const targetUrl = `${baseUrl}/catalogo/checkout/`;

  const headers = new Headers({
    Accept: "application/json",
    "Content-Type":
      request.headers.get("content-type") ?? "application/json",
  });

  if (process.env.VERCEL_BYPASS_SECRET) {
    headers.set(
      "x-vercel-protection-bypass",
      process.env.VERCEL_BYPASS_SECRET,
    );
  }

  let body: ArrayBuffer;

  try {
    body = await request.arrayBuffer();
  } catch {
    return NextResponse.json(
      { ok: false, error: "No se pudo leer el cuerpo de la solicitud." },
      { status: 400 },
    );
  }

  let response: Response;

  try {
    response = await fetch(targetUrl, {
      method: "POST",
      headers,
      body,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { ok: false, error: "No se pudo conectar con el servidor de Django." },
      { status: 502 },
    );
  }

  const responseBody = await response.text();

  return new NextResponse(responseBody, {
    status: response.status,
    headers: {
      "Content-Type":
        response.headers.get("content-type") ?? "application/json",
      "Cache-Control": "no-store",
    },
  });
}
