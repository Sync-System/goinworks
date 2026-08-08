import { NextResponse } from "next/server";

import { apiInternalBase } from "@/lib/api-internal";

export async function POST(request: Request) {
  const base = apiInternalBase();
  try {
    let body: unknown;
    try {
      body = await request.json();
    } catch {
      return NextResponse.json({ detail: "Invalid JSON body" }, { status: 400 });
    }

    let res: Response;
    try {
      res = await fetch(`${base}/auth/otp/request`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (err) {
      console.error("[api/auth/otp/request] upstream fetch failed:", base, err);
      return NextResponse.json(
        { detail: "Cannot reach the API backend. Try again shortly." },
        { status: 503 },
      );
    }

    const raw = await res.text();
    let data: Record<string, unknown> = {};
    try {
      data = raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
    } catch {
      data = { detail: raw.slice(0, 500) || `Upstream returned status ${res.status}` };
    }
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    console.error("[api/auth/otp/request] unexpected:", base, err);
    return NextResponse.json({ detail: "OTP request handler failed" }, { status: 500 });
  }
}
