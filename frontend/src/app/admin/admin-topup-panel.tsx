"use client";

import { useCallback, useEffect, useState } from "react";
import toast from "react-hot-toast";

import { platformApi } from "@/lib/api-browser";

type TopupRow = {
  id: string;
  full_name: string | null;
  phone: string | null;
  amount_minor: number;
  method: string;
  provider_reference: string | null;
  status: string;
  created_at: string | null;
};

type Mismatch = {
  user_id: string;
  full_name: string | null;
  wallet_balance_minor: number;
  ledger_sum_minor: number;
  diff_minor: number;
};

const TABS = ["pending", "approved", "rejected"] as const;
type Tab = (typeof TABS)[number];

export function AdminTopupPanel() {
  const [tab, setTab] = useState<Tab>("pending");
  const [rows, setRows] = useState<TopupRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [mismatches, setMismatches] = useState<Mismatch[] | null>(null);

  const load = useCallback(async (status: Tab) => {
    setLoading(true);
    try {
      const res = await fetch(platformApi(`/admin/topups?status=${status}`));
      setRows(res.ok ? ((await res.json()) as TopupRow[]) : []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(tab);
  }, [tab, load]);

  useEffect(() => {
    void (async () => {
      const res = await fetch(platformApi("/admin/wallet/reconcile"));
      if (res.ok) {
        const data = (await res.json()) as { mismatches: Mismatch[] };
        setMismatches(data.mismatches);
      }
    })();
  }, []);

  async function approve(id: string) {
    setBusy(id);
    try {
      const res = await fetch(platformApi(`/admin/topups/${id}/approve`), { method: "POST" });
      if (!res.ok) {
        toast.error("Could not approve");
        return;
      }
      toast.success("Wallet credited");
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
      const res = await fetch(platformApi(`/admin/topups/${id}/reject`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: reason.trim() }),
      });
      if (!res.ok) {
        toast.error("Could not reject");
        return;
      }
      toast.success("Request rejected");
      await load(tab);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4">
      {mismatches !== null && mismatches.length > 0 && (
        <div className="rounded-2xl border border-red-300 bg-red-50 p-4">
          <p className="text-sm font-black text-red-900">
            ⚠ Wallet integrity check failed — {mismatches.length} mismatch(es) between wallet balance and
            ledger. Investigate before this compounds.
          </p>
          <ul className="mt-2 space-y-1 text-xs font-bold text-red-800">
            {mismatches.map((m) => (
              <li key={m.user_id}>
                {m.full_name ?? m.user_id}: balance {m.wallet_balance_minor.toLocaleString()} vs ledger{" "}
                {m.ledger_sum_minor.toLocaleString()} (diff {m.diff_minor.toLocaleString()})
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="overflow-hidden rounded-2xl border border-neutral-950/10 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-950/10 p-6">
          <h4 className="text-lg font-black">Wallet top-up requests</h4>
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
          <p className="p-6 text-sm text-neutral-500">No {tab} requests.</p>
        ) : (
          <ul className="divide-y divide-neutral-950/10">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-4 p-6">
                <div>
                  <p className="font-black">
                    PKR {r.amount_minor.toLocaleString()} · {r.method}
                  </p>
                  <p className="text-xs text-neutral-500">
                    {r.full_name ?? "—"} · {r.phone ?? "—"}
                    {r.provider_reference ? ` · ref ${r.provider_reference}` : ""}
                  </p>
                </div>
                {tab === "pending" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy === r.id}
                      onClick={() => void approve(r.id)}
                      className="rounded-xl bg-lime-300 px-4 py-2 text-xs font-black text-neutral-950 disabled:opacity-50"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      disabled={busy === r.id}
                      onClick={() => void reject(r.id)}
                      className="rounded-xl bg-red-100 px-4 py-2 text-xs font-black text-red-800 disabled:opacity-50"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
