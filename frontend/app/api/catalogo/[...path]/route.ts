import { NextResponse, type NextRequest } from "next/server";

export const dynamic = "force-dynamic";

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

async function proxy(request: NextRequest, context: RouteContext, method: "GET" | "POST"): Promise<NextResponse> {
  const djangoApiUrl = process.env.DJANGO_API_URL;

  if (!djangoApiUrl) {
    return NextResponse.json(
      { ok: false, error: "Falta DJANGO_API_URL en el servidor." },
      { status: 500 },
    );
  }

  const { path } = await context.params;
  const baseUrl = djangoApiUrl.replace(/\/+$/, "");
  const targetUrl = new URL(
    `${baseUrl}/catalogo/${path.map(encodeURIComponent).join("/")}/`,
  );

  request.nextUrl.searchParams.forEach((value, key) => {
    targetUrl.searchParams.set(key, value);
  });

  const headers = new Headers({ Accept: "application/json" });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const session = request.headers.get("x-catalog-session");
  if (session) headers.set("X-Catalog-Session", session);

  if (process.env.VERCEL_BYPASS_SECRET) {
    headers.set(
      "x-vercel-protection-bypass",
      process.env.VERCEL_BYPASS_SECRET,
    );
  }

  let body: string | undefined;
  if (method === "POST") {
    body = await request.text();
  }

  let response: Response;
  try {
    response = await fetch(targetUrl, {
      method,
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
      "Content-Type": response.headers.get("content-type") ?? "application/json",
      "Cache-Control": "no-store",
    },
  });
}

export async function GET(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return proxy(request, context, "GET");
}

export async function POST(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return proxy(request, context, "POST");
}
