"use client";

import { useCallback, useEffect, useState } from "react";
import toast from "react-hot-toast";

import { assetUrl, platformApi } from "@/lib/api-browser";

type KycWorker = {
  id: string;
  full_name: string;
  phone: string;
  city: string | null;
  skills: string[];
  kyc_status: string;
  cnic_number: string | null;
  cnic_photo_url: string | null;
  police_certificate_url: string | null;
  kyc_submitted_at: string | null;
};

const TABS = ["pending", "verified", "rejected"] as const;
type Tab = (typeof TABS)[number];

export function AdminKycPanel() {
  const [tab, setTab] = useState<Tab>("pending");
  const [rows, setRows] = useState<KycWorker[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async (status: Tab) => {
    setLoading(true);
    try {
      const res = await fetch(platformApi(`/admin/kyc?status=${status}`));
      setRows(res.ok ? ((await res.json()) as KycWorker[]) : []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(tab);
  }, [tab, load]);

  async function verify(id: string) {
    setBusy(id);
    try {
      const res = await fetch(platformApi(`/admin/kyc/${id}/verify`), { method: "POST" });
      if (!res.ok) {
        toast.error("Could not verify");
        return;
      }
      toast.success("Worker verified");
      await load(tab);
    } finally {
      setBusy(null);
    }
  }

  async function reject(id: string) {
    const reason = window.prompt("Reason for rejection (shown to the worker):");
    if (!reason || reason.trim().length < 3) {
      toast.error("A short reason is required");
      return;
    }
    setBusy(id);
    try {
      const res = await fetch(platformApi(`/admin/kyc/${id}/reject`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: reason.trim() }),
      });
      if (!res.ok) {
        toast.error("Could not reject");
        return;
      }
      toast.success("Worker rejected");
      await load(tab);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="overflow-hidden rounded-2xl border border-neutral-950/10 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-950/10 p-6">
        <h4 className="text-lg font-black">Worker KYC verification</h4>
        <div className="flex gap-1 rounded-xl bg-neutral-100 p-1 text-sm font-black">
          {TABS.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`rounded-lg px-4 py-2 capitalize ${tab === t ? "bg-white shadow-sm" : "text-neutral-500"}`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <p className="p-6 text-sm text-neutral-500">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="p-6 text-sm text-neutral-500">No {tab} workers.</p>
      ) : (
        <ul className="divide-y divide-neutral-950/10">
          {rows.map((w) => {
            const cnic = assetUrl(w.cnic_photo_url);
            const police = assetUrl(w.police_certificate_url);
            return (
              <li key={w.id} className="flex flex-wrap items-center justify-between gap-4 p-6">
                <div className="min-w-0">
                  <p className="font-black">{w.full_name}</p>
                  <p className="text-xs text-neutral-500">
                    {w.phone} · {w.city ?? "—"} · CNIC {w.cnic_number ?? "—"}
                  </p>
                  <p className="mt-1 text-xs font-bold text-neutral-600">{w.skills.join(", ") || "No skills"}</p>
                  <div className="mt-2 flex gap-3 text-xs font-black">
                    {cnic && (
                      <a href={cnic} target="_blank" rel="noreferrer" className="text-neutral-950 underline">
                        CNIC photo
                      </a>
                    )}
                    {police && (
                      <a href={police} target="_blank" rel="noreferrer" className="text-neutral-950 underline">
                        Police certificate
                      </a>
                    )}
                  </div>
                </div>
                {tab === "pending" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy === w.id}
                      onClick={() => void verify(w.id)}
                      className="rounded-xl bg-lime-300 px-4 py-2 text-xs font-black text-neutral-950 disabled:opacity-50"
                    >
                      Verify
                    </button>
                    <button
                      type="button"
                      disabled={busy === w.id}
                      onClick={() => void reject(w.id)}
                      className="rounded-xl bg-red-100 px-4 py-2 text-xs font-black text-red-800 disabled:opacity-50"
                    >
                      Reject
                    </button>
                  </div>
                )}
                {tab !== "pending" && (
                  <span
                    className={`rounded-full px-3 py-1 text-xs font-black capitalize ${
                      w.kyc_status === "verified" ? "bg-lime-300 text-neutral-950" : "bg-red-200 text-red-900"
                    }`}
                  >
                    {w.kyc_status}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
