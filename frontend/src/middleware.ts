import { NextResponse, type NextRequest } from "next/server";

import { AUTH_COOKIE_NAME } from "@/lib/auth-cookie";

/**
 * Read-only, unverified peek at the JWT's `role` claim for early UX redirects.
 * This is defense in depth only — every real admin endpoint independently checks
 * the signed token server-side (`_require_admin` in FastAPI), so a forged/edited
 * claim here can at most make the middleware *behave* as if the role were
 * different; it can never grant access to actual admin data.
 */
function unverifiedRole(token: string): string | null {
  try {
    const payload = token.split(".")[1];
    if (!payload) return null;
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const claims = JSON.parse(json) as { role?: string };
    return claims.role ?? null;
  } catch {
    return null;
  }
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const token = request.cookies.get(AUTH_COOKIE_NAME)?.value;
  if (
    (pathname.startsWith("/customer") ||
      pathname.startsWith("/worker") ||
      pathname.startsWith("/admin")) &&
    !token
  ) {
    const u = new URL("/login", request.url);
    u.searchParams.set("next", pathname);
    return NextResponse.redirect(u);
  }
  if (pathname.startsWith("/admin") && token && unverifiedRole(token) !== "admin") {
    return NextResponse.redirect(new URL("/", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/customer/:path*", "/worker/:path*", "/admin/:path*"],
};
