/**
 * Browser-safe URLs for the Next.js BFF only. Never put FastAPI origins here —
 * the server resolves `API_BASE_URL` in `api-internal.ts` and proxies under `/api/*`.
 */
const BFF_PLATFORM = "/api/platform";
const BFF_AUTH = "/api/auth";

function join(base: string, path: string): string {
  const p = path.startsWith("/") ? path : `/${path}`;
  return `${base}${p}`;
}

/** e.g. `platformApi("/jobs/me")` → `/api/platform/jobs/me` */
export function platformApi(path: string): string {
  return join(BFF_PLATFORM, path);
}

/** e.g. `authApi("/login")` → `/api/auth/login` */
export function authApi(path: string): string {
  return join(BFF_AUTH, path);
}

/**
 * Resolve a stored document/avatar reference to a browser URL.
 * Uploaded files are stored as an S3 object key (e.g. `kyc/<uid>/<uuid>.jpg`) and
 * streamed back through the authenticated BFF proxy. Legacy full URLs pass through.
 */
export function assetUrl(value?: string | null): string | null {
  if (!value) return null;
  if (/^https?:\/\//i.test(value) || value.startsWith("data:")) return value;
  return platformApi(`/uploads/file/${value}`);
}

/** Upload a KYC document to object storage; resolves to its stored object key. */
export async function uploadKycDocument(file: File): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(platformApi("/uploads/kyc"), { method: "POST", body: form });
  const data = (await res.json().catch(() => ({}))) as { key?: string; detail?: unknown };
  if (!res.ok || !data.key) {
    const detail = typeof data.detail === "string" ? data.detail : "Upload failed";
    throw new Error(detail);
  }
  return data.key;
}
