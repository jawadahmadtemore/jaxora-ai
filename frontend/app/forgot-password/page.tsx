"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { btn, card, ErrorBox, input } from "@/components/ui";

export default function ForgotPassword() {
  const { t } = useI18n();
  const [email, setEmail] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      await api("/auth/forgot-password", {
        method: "POST", auth: false, body: { email: email.trim() },
      });
      setNotice(t("reset_sent"));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("error"));
    } finally { setBusy(false); }
  }
  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-extrabold">{t("forgot_password")}</h1>
      <form onSubmit={submit} className={card + " mt-6 space-y-3"}>
        {error && <ErrorBox message={error} />}
        {notice && <p className="text-sm text-green-600">{notice}</p>}
        <label className="block text-sm">{t("email")}
          <input className={input + " mt-1"} type="email" required dir="ltr"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <button className={btn + " w-full"} disabled={busy}>
          {busy ? t("loading") : t("send_reset_link")}
        </button>
        <Link href="/login" className="block text-center text-sm text-brand-600 underline">
          {t("back_to_login")}
        </Link>
      </form>
    </div>
  );
}
