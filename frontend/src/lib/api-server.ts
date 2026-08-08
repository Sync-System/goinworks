import "server-only";

import { cookies } from "next/headers";

import { apiInternalBase } from "@/lib/api-internal";
import { AUTH_COOKIE_NAME } from "@/lib/auth-cookie";

async function getToken(): Promise<string | undefined> {
  return (await cookies()).get(AUTH_COOKIE_NAME)?.value;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await getToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    return await fetch(`${apiInternalBase()}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch (err) {
    // Network-level failure (backend unreachable, DNS, API_BASE_URL misconfigured, …).
    // SiteHeader calls this from the root layout on every page — throwing here would
    // take down the entire site instead of just degrading to "logged out".
    console.error(`[apiFetch] ${path} failed:`, err);
    return new Response(null, { status: 503, statusText: "Backend unreachable" });
  }
}

export async function getMeJson(): Promise<Record<string, unknown> | null> {
  const res = await apiFetch("/users/me");
  if (!res.ok) return null;
  return (await res.json()) as Record<string, unknown>;
}
