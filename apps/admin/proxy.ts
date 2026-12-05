import { NextResponse, type NextRequest } from "next/server";

// Acceso solo con usuario y contraseña (variables ADMIN_USERS="javier:clave,otra:clave" en Vercel).
function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export function proxy(req: NextRequest) {
  const users = (process.env.ADMIN_USERS ?? "")
    .split(",")
    .map((u) => u.trim())
    .filter((u) => u.includes(":"));
  const header = req.headers.get("authorization") ?? "";
  if (users.length && header.startsWith("Basic ")) {
    const decoded = atob(header.slice(6));
    const match = users.find((u) => timingSafeEqual(u, decoded));
    if (match) {
      const forwarded = new Headers(req.headers);
      forwarded.set("x-admin-user", match.split(":")[0] ?? "");
      return NextResponse.next({ request: { headers: forwarded } });
    }
  }
  return new NextResponse("Acceso restringido", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Dicho y Hecho admin", charset="UTF-8"' },
  });
}

export const config = { matcher: "/:path*" };
