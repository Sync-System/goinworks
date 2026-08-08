"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import toast from "react-hot-toast";

import { authFailureToastMessage } from "@/lib/auth-error-message";
import { authApi } from "@/lib/api-browser";

const RESEND_COOLDOWN_SEC = 60;

export function RegisterForm() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"customer" | "worker">("customer");
  const [otpSent, setOtpSent] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(false);
  const cooldownTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    return () => {
      if (cooldownTimer.current) clearInterval(cooldownTimer.current);
    };
  }, []);

  function startCooldown() {
    setCooldown(RESEND_COOLDOWN_SEC);
    if (cooldownTimer.current) clearInterval(cooldownTimer.current);
    cooldownTimer.current = setInterval(() => {
      setCooldown((c) => {
        if (c <= 1 && cooldownTimer.current) clearInterval(cooldownTimer.current);
        return Math.max(0, c - 1);
      });
    }, 1000);
  }

  async function sendCode() {
    if (phone.trim().length < 8) {
      toast.error("Enter a valid phone number first");
      return;
    }
    setSending(true);
    try {
      const res = await fetch(authApi("/otp/request"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phone, purpose: "register" }),
      });
      const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
      if (!res.ok) {
        toast.error(authFailureToastMessage(data));
        return;
      }
      setOtpSent(true);
      startCooldown();
      toast.success("Verification code sent");
    } finally {
      setSending(false);
    }
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!otpSent) {
      toast.error("Send yourself a verification code first");
      return;
    }
    setLoading(true);
    try {
      const res = await fetch(authApi("/register"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: fullName,
          phone,
          password,
          role,
          otp_code: otpCode.trim(),
        }),
      });
      const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
      if (!res.ok) {
        toast.error(authFailureToastMessage(data));
        return;
      }
      toast.success("Account created");
      if (role === "worker") router.push("/worker/profile");
      else router.push("/customer/complete-profile");
      router.refresh();
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="hk-card mx-auto flex max-w-md flex-col gap-4">
      <p className="hk-eyebrow">Get started</p>
      <h1 className="text-3xl font-black tracking-[-0.04em] text-neutral-950">Create account</h1>
      <p className="text-sm leading-6 text-neutral-600">
        Start with your name and phone. Workers then complete <strong>KYC</strong> — city, CNIC photo,
        police character certificate and skills — for admin verification. Pakistan first; add more
        countries later.
      </p>
      <label className="hk-label">
        Full name
        <input
          className="hk-input"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          required
        />
      </label>
      <label className="hk-label">
        Phone (digits)
        <div className="flex gap-2">
          <input
            className="hk-input"
            value={phone}
            onChange={(e) => {
              setPhone(e.target.value);
              setOtpSent(false);
              setOtpCode("");
            }}
            required
            autoComplete="tel"
            disabled={otpSent}
          />
          <button
            type="button"
            onClick={() => void sendCode()}
            disabled={sending || cooldown > 0 || otpSent}
            className="shrink-0 rounded-2xl bg-neutral-950 px-4 text-xs font-black text-lime-300 disabled:opacity-50"
          >
            {otpSent ? "Sent" : cooldown > 0 ? `${cooldown}s` : sending ? "Sending…" : "Send code"}
          </button>
        </div>
      </label>
      {otpSent && (
        <label className="hk-label">
          Verification code
          <input
            className="hk-input tracking-[0.3em]"
            value={otpCode}
            onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
            inputMode="numeric"
            placeholder="000000"
            required
          />
          <button
            type="button"
            onClick={() => void sendCode()}
            disabled={sending || cooldown > 0}
            className="mt-1 text-left text-xs font-bold text-neutral-500 underline disabled:no-underline disabled:opacity-50"
          >
            {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
          </button>
        </label>
      )}
      <label className="hk-label">
        Password (min 8)
        <input
          type="password"
          className="hk-input"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={8}
        />
      </label>
      <fieldset className="text-sm font-bold text-neutral-700">
        <legend className="mb-2">I am a</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          <label
            className={`cursor-pointer rounded-2xl border px-4 py-3 transition ${
              role === "customer" ? "border-neutral-950 bg-lime-300" : "border-neutral-950/10 bg-neutral-50"
            }`}
          >
            <input
              type="radio"
              name="role"
              checked={role === "customer"}
              onChange={() => setRole("customer")}
              className="sr-only"
            />{" "}
            Customer (post jobs)
          </label>
          <label
            className={`cursor-pointer rounded-2xl border px-4 py-3 transition ${
              role === "worker" ? "border-neutral-950 bg-lime-300" : "border-neutral-950/10 bg-neutral-50"
            }`}
          >
            <input
              type="radio"
              name="role"
              checked={role === "worker"}
              onChange={() => setRole("worker")}
              className="sr-only"
            />{" "}
            Worker (bid & earn)
          </label>
        </div>
      </fieldset>
      <button
        type="submit"
        disabled={loading || !otpSent}
        className="hk-btn-lime mt-2"
      >
        {loading ? "Creating…" : !otpSent ? "Verify phone to continue" : "Sign up"}
      </button>
    </form>
  );
}
