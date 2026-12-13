"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { btn, card, ErrorBox, input } from "@/components/ui";

function Reset() {
  const { t } = useI18n();
  const token = useSearchParams().get("token") || "";
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      await api("/auth/reset-password", {
        method: "POST", auth: false,
        body: { token, new_password: password },
      });
      setNotice(t("password_updated"));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("error"));
    } finally { setBusy(false); }
  }
  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-extrabold">{t("reset_password")}</h1>
      <form onSubmit={submit} className={card + " mt-6 space-y-3"}>
        {error && <ErrorBox message={error} />}
        {notice && <p className="text-sm text-green-600">{notice}</p>}
        <label className="block text-sm">{t("new_password")}
          <input className={input + " mt-1"} type="password" required dir="ltr"
            minLength={10} value={password}
            onChange={(e) => setPassword(e.target.value)} />
          <span className="mt-1 block text-xs text-slate-500">{t("password_hint")}</span>
        </label>
        <button className={btn + " w-full"} disabled={busy || !token}>
          {busy ? t("loading") : t("reset_password")}
        </button>
        <Link href="/login" className="block text-center text-sm text-brand-600 underline">
          {t("back_to_login")}
        </Link>
      </form>
    </div>
  );
}

export default function ResetPassword() {
  return <Suspense fallback={null}><Reset /></Suspense>;
}
