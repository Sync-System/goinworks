"use client";

import { useEffect, useState } from "react";
import toast from "react-hot-toast";

import { platformApi } from "@/lib/api-browser";

type TopupRequest = {
  id: string;
  amount_minor: number;
  method: string;
  status: "pending" | "approved" | "rejected";
  admin_note: string | null;
  created_at: string;
};

const METHODS: { value: string; label: string }[] = [
  { value: "jazzcash", label: "JazzCash" },
  { value: "easypaisa", label: "Easypaisa" },
  { value: "bank_transfer", label: "Bank transfer" },
];

const STATUS_STYLE: Record<TopupRequest["status"], string> = {
  pending: "bg-amber-200 text-amber-900",
  approved: "bg-lime-300 text-neutral-950",
  rejected: "bg-red-200 text-red-900",
};

export function WalletPanel() {
  const [balance, setBalance] = useState<number | null>(null);
  const [amount, setAmount] = useState(5000);
  const [method, setMethod] = useState(METHODS[0]!.value);
  const [reference, setReference] = useState("");
  const [requests, setRequests] = useState<TopupRequest[]>([]);
  const [days, setDays] = useState(3);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const [balRes, reqRes] = await Promise.all([
      fetch(platformApi("/wallet/me")),
      fetch(platformApi("/wallet/topup/requests")),
    ]);
    if (balRes.ok) {
      const j = (await balRes.json()) as { balance_minor: number };
      setBalance(j.balance_minor);
    }
    if (reqRes.ok) {
      setRequests((await reqRes.json()) as TopupRequest[]);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function submitTopupRequest(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await fetch(platformApi("/wallet/topup/request"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          amount_minor: amount,
          method,
          provider_reference: reference || null,
        }),
      });
      const data = (await res.json().catch(() => ({}))) as { detail?: unknown };
      if (!res.ok) {
        toast.error(typeof data.detail === "string" ? data.detail : "Could not submit request");
        return;
      }
      toast.success("Top-up request submitted — an admin will verify it shortly");
      setReference("");
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function doBoost() {
    setBusy(true);
    try {
      const res = await fetch(platformApi("/wallet/boost"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ days }),
      });
      if (!res.ok) {
        toast.error(await res.text());
        return;
      }
      toast.success("Boost activated");
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="hk-card space-y-6">
      <div className="rounded-[1.5rem] bg-neutral-950 p-5 text-white">
        <p className="text-xs font-black uppercase tracking-[0.2em] text-lime-300">Available balance</p>
        <p className="mt-2 text-3xl font-black tracking-tight">
          {balance === null ? "…" : `PKR ${balance.toLocaleString()}`}
        </p>
        {balance !== null && balance < 0 && (
          <p className="mt-2 rounded-xl bg-red-500/20 px-3 py-2 text-xs font-bold text-red-200">
            Negative balance — bidding is paused until a top-up brings this back to zero or above.
          </p>
        )}
      </div>

      <form onSubmit={submitTopupRequest} className="space-y-3">
        <p className="text-sm font-black text-neutral-800">Request a top-up</p>
        <p className="text-xs text-neutral-500">
          Send the amount via JazzCash / Easypaisa / bank transfer, then submit the details here. An
          admin verifies the transfer and credits your wallet.
        </p>
        <label className="hk-label">
          Amount (PKR)
          <input
            type="number"
            className="hk-input"
            value={amount}
            onChange={(e) => setAmount(Number(e.target.value))}
            min={1}
            required
          />
        </label>
        <label className="hk-label">
          Method
          <select className="hk-input" value={method} onChange={(e) => setMethod(e.target.value)}>
            {METHODS.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label className="hk-label">
          Transaction reference <span className="font-normal text-neutral-500">(optional)</span>
          <input
            className="hk-input"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            placeholder="TID / receipt number from the payment app"
          />
        </label>
        <button type="submit" disabled={busy} className="hk-btn-lime mt-1">
          Submit for review
        </button>
      </form>

      {requests.length > 0 && (
        <div>
          <p className="mb-2 text-sm font-black text-neutral-800">Your top-up requests</p>
          <ul className="space-y-2">
            {requests.map((r) => (
              <li
                key={r.id}
                className="flex items-center justify-between gap-3 rounded-2xl bg-neutral-100 px-4 py-3 text-sm"
              >
                <div>
                  <p className="font-black">PKR {r.amount_minor.toLocaleString()}</p>
                  <p className="text-xs text-neutral-500">
                    {r.method} · {new Date(r.created_at).toLocaleDateString()}
                  </p>
                  {r.status === "rejected" && r.admin_note && (
                    <p className="mt-1 text-xs font-bold text-red-700">{r.admin_note}</p>
                  )}
                </div>
                <span className={`shrink-0 rounded-full px-3 py-1 text-xs font-black capitalize ${STATUS_STYLE[r.status]}`}>
                  {r.status}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <label className="hk-label">Featured boost (days)</label>
        <input type="number" className="hk-input" value={days} onChange={(e) => setDays(Number(e.target.value))} min={1} max={30} />
        <button type="button" disabled={busy} onClick={doBoost} className="hk-btn-primary mt-3">
          Pay for boost
        </button>
      </div>
    </div>
  );
}
