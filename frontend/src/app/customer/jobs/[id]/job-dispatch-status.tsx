"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import toast from "react-hot-toast";

import { platformApi } from "@/lib/api-browser";

function secondsLeft(expiresAt?: string | null): number {
  if (!expiresAt) return 0;
  return Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
}

function mmss(total: number): string {
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

/**
 * Customer-facing dispatch panel for a job that is still being broadcast.
 * Shows the live countdown + how many workers it reached, and a re-post button
 * once the window has expired.
 */
export function JobDispatchStatus(props: {
  jobId: string;
  status: string;
  expiresAt?: string | null;
  matchedWorkers?: number;
  bidCount: number;
}) {
  const { jobId, status, expiresAt, matchedWorkers = 0, bidCount } = props;
  const router = useRouter();
  const [left, setLeft] = useState(() => secondsLeft(expiresAt));
  const [reposting, setReposting] = useState(false);

  useEffect(() => {
    setLeft(secondsLeft(expiresAt));
    const id = setInterval(() => {
      const next = secondsLeft(expiresAt);
      setLeft(next);
      if (next === 0) {
        clearInterval(id);
        router.refresh();
      }
    }, 1000);
    return () => clearInterval(id);
  }, [expiresAt, router]);

  async function repost() {
    setReposting(true);
    try {
      const res = await fetch(platformApi(`/jobs/${jobId}/repost`), { method: "POST" });
      const data = (await res.json().catch(() => ({}))) as { matched_workers?: number; detail?: unknown };
      if (!res.ok) {
        toast.error(typeof data.detail === "string" ? data.detail : "Could not re-post");
        return;
      }
      toast.success(`Re-broadcasting to ${data.matched_workers ?? 0} workers`);
      router.refresh();
    } finally {
      setReposting(false);
    }
  }

  if (status === "expired") {
    return (
      <div className="mt-6 rounded-[2rem] border border-amber-300 bg-amber-50 p-5">
        <p className="text-lg font-black text-amber-900">Request timed out</p>
        <p className="mt-1 text-sm font-medium text-amber-800">
          No offer was accepted within the broadcast window. Re-post to reach available workers again.
        </p>
        <button
          type="button"
          onClick={() => void repost()}
          disabled={reposting}
          className="hk-btn-lime mt-4"
        >
          {reposting ? "Re-posting…" : "Re-post job"}
        </button>
      </div>
    );
  }

  if (status !== "open") return null;

  return (
    <div className="mt-6 rounded-[2rem] bg-neutral-950 p-5 text-white">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-xs font-black uppercase tracking-wide text-lime-300">Broadcasting live</p>
          <p className="mt-1 text-sm font-medium text-neutral-300">
            {bidCount > 0
              ? `${bidCount} offer${bidCount === 1 ? "" : "s"} received — pick one below.`
              : matchedWorkers > 0
                ? `Sent to ${matchedWorkers} available worker${matchedWorkers === 1 ? "" : "s"} in your area.`
                : "Searching for available workers who match this job…"}
          </p>
        </div>
        <div className="text-right">
          <p className="font-mono text-3xl font-black text-lime-300">{mmss(left)}</p>
          <p className="text-[10px] font-black uppercase text-neutral-500">Time left</p>
        </div>
      </div>
    </div>
  );
}
