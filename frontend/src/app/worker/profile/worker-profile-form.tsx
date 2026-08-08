"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import toast from "react-hot-toast";

import { CATEGORIES, CITIES, CATEGORY_LABELS, type KycStatus } from "@/types";
import { assetUrl, platformApi, uploadKycDocument } from "@/lib/api-browser";

const KYC_BADGE: Record<KycStatus, { label: string; className: string }> = {
  verified: { label: "Verified", className: "bg-lime-300 text-neutral-950" },
  pending: { label: "Under review", className: "bg-amber-200 text-amber-900" },
  rejected: { label: "Rejected", className: "bg-red-200 text-red-900" },
  unverified: { label: "Not submitted", className: "bg-neutral-200 text-neutral-700" },
};

function DocumentField(props: {
  label: string;
  hint: string;
  existingKey: string;
  file: File | null;
  onFile: (f: File | null) => void;
}) {
  const { label, hint, existingKey, file, onFile } = props;
  const existingUrl = assetUrl(existingKey);
  return (
    <label className="hk-label">
      {label}
      <span className="mb-2 block text-xs font-medium text-neutral-500">{hint}</span>
      <input
        type="file"
        accept="image/jpeg,image/png,image/webp,application/pdf"
        className="block w-full text-sm file:mr-3 file:rounded-full file:border-0 file:bg-neutral-950 file:px-4 file:py-2 file:text-xs file:font-black file:text-lime-300"
        onChange={(e) => onFile(e.target.files?.[0] ?? null)}
      />
      {file ? (
        <span className="mt-2 block text-xs font-bold text-lime-700">Selected: {file.name}</span>
      ) : existingUrl ? (
        <a
          href={existingUrl}
          target="_blank"
          rel="noreferrer"
          className="mt-2 inline-block text-xs font-bold text-neutral-600 underline"
        >
          View current document
        </a>
      ) : null}
    </label>
  );
}

export function WorkerProfileForm() {
  const router = useRouter();
  const [country, setCountry] = useState("PK");
  const [city, setCity] = useState("");
  const [cnic, setCnic] = useState("");
  const [cnicKey, setCnicKey] = useState("");
  const [policeKey, setPoliceKey] = useState("");
  const [cnicFile, setCnicFile] = useState<File | null>(null);
  const [policeFile, setPoliceFile] = useState<File | null>(null);
  const [skills, setSkills] = useState<string[]>([]);
  const [kycStatus, setKycStatus] = useState<KycStatus>("unverified");
  const [kycReason, setKycReason] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    void (async () => {
      const res = await fetch(platformApi("/users/me"));
      if (!res.ok) return;
      const u = (await res.json()) as {
        country?: string;
        city?: string | null;
        cnic_number?: string | null;
        cnic_photo_url?: string | null;
        police_certificate_url?: string | null;
        kyc_status?: KycStatus;
        kyc_rejection_reason?: string | null;
        skills?: string[];
      };
      if (u.country) setCountry(u.country);
      if (u.city) setCity(u.city);
      if (u.cnic_number) setCnic(u.cnic_number);
      if (u.cnic_photo_url) setCnicKey(u.cnic_photo_url);
      if (u.police_certificate_url) setPoliceKey(u.police_certificate_url);
      if (u.kyc_status) setKycStatus(u.kyc_status);
      setKycReason(u.kyc_rejection_reason ?? null);
      if (u.skills?.length) {
        const valid = new Set(CATEGORIES);
        setSkills(u.skills.filter((s) => valid.has(s as (typeof CATEGORIES)[number])));
      }
    })();
  }, []);

  function toggleSkill(s: string) {
    setSkills((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (skills.length === 0) {
      toast.error("Select at least one skill");
      return;
    }
    if (!city) {
      toast.error("Select your city");
      return;
    }
    setLoading(true);
    try {
      let resolvedCnic = cnicKey;
      let resolvedPolice = policeKey;
      if (cnicFile) resolvedCnic = await uploadKycDocument(cnicFile);
      if (policeFile) resolvedPolice = await uploadKycDocument(policeFile);
      if (!resolvedCnic) {
        toast.error("Upload your CNIC photo");
        return;
      }
      if (!resolvedPolice) {
        toast.error("Upload your police character certificate");
        return;
      }

      const p = await fetch(platformApi("/users/me"), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ country, city }),
      });
      if (!p.ok) {
        toast.error(await p.text());
        return;
      }
      const s = await fetch(platformApi("/users/me/skills"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skills }),
      });
      if (!s.ok) {
        toast.error(await s.text());
        return;
      }
      const k = await fetch(platformApi("/users/me/kyc"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          cnic_number: cnic,
          cnic_photo_url: resolvedCnic,
          police_certificate_url: resolvedPolice,
        }),
      });
      const kData = (await k.json().catch(() => ({}))) as { detail?: unknown };
      if (!k.ok) {
        toast.error(typeof kData.detail === "string" ? kData.detail : "Could not submit KYC");
        return;
      }
      toast.success(kycStatus === "verified" ? "Profile updated" : "Submitted for verification");
      router.push("/worker/dashboard");
      router.refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setLoading(false);
    }
  }

  const badge = KYC_BADGE[kycStatus];

  return (
    <form onSubmit={onSubmit} className="hk-card flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3 rounded-2xl bg-neutral-100 px-4 py-3">
        <div>
          <p className="text-xs font-black uppercase tracking-wide text-neutral-500">KYC verification</p>
          <p className="text-sm font-bold text-neutral-800">
            {kycStatus === "verified"
              ? "Your identity is verified."
              : kycStatus === "pending"
                ? "An admin is reviewing your documents."
                : kycStatus === "rejected"
                  ? "Your submission was rejected — please re-submit."
                  : "Submit your documents to get verified."}
          </p>
        </div>
        <span className={`shrink-0 rounded-full px-3 py-1 text-xs font-black ${badge.className}`}>{badge.label}</span>
      </div>
      {kycStatus === "rejected" && kycReason && (
        <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-800">
          Reason: {kycReason}
        </p>
      )}

      <label className="hk-label">
        Country (ISO-2)
        <input
          className="hk-input uppercase"
          value={country}
          onChange={(e) => setCountry(e.target.value.toUpperCase().slice(0, 2))}
          maxLength={2}
          required
        />
      </label>
      <label className="hk-label">
        City
        <select className="hk-input" value={city} onChange={(e) => setCity(e.target.value)} required>
          <option value="">Select</option>
          {CITIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </label>
      <label className="hk-label">
        CNIC (13 digits)
        <input className="hk-input" value={cnic} onChange={(e) => setCnic(e.target.value)} required />
      </label>

      <DocumentField
        label="CNIC photo"
        hint="Clear photo or scan of your CNIC (JPG, PNG or PDF, max 8 MB)."
        existingKey={cnicKey}
        file={cnicFile}
        onFile={setCnicFile}
      />
      <DocumentField
        label="Police character certificate"
        hint="Required for verification — upload your police character certificate (JPG, PNG or PDF)."
        existingKey={policeKey}
        file={policeFile}
        onFile={setPoliceFile}
      />

      <fieldset>
        <legend className="hk-label">Skills</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {CATEGORIES.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => toggleSkill(c)}
              className={`hk-chip ${skills.includes(c) ? "hk-chip-active" : ""}`}
            >
              {CATEGORY_LABELS[c].emoji} {CATEGORY_LABELS[c].en}
            </button>
          ))}
        </div>
      </fieldset>
      <button type="submit" disabled={loading} className="hk-btn-lime mt-2">
        {loading ? "Saving…" : kycStatus === "verified" ? "Save profile" : "Submit for verification"}
      </button>
    </form>
  );
}
