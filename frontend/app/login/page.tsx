"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { btn, card, ErrorBox, input } from "@/components/ui";

export default function Login() {
  const { t } = useI18n();
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await login(email.trim(), password);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError && err.status === 503
        ? t("auth_not_configured")
        : err instanceof Error ? err.message : t("error"));
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-extrabold">{t("login_title")}</h1>
      <form onSubmit={submit} className={card + " mt-6 space-y-3"}>
        {error && <ErrorBox message={error} />}
        <label className="block text-sm">{t("email")}
          <input className={input + " mt-1"} type="email" required dir="ltr"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="block text-sm">{t("password")}
          <input className={input + " mt-1"} type="password" required dir="ltr"
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button className={btn + " w-full"} disabled={busy}>
          {busy ? t("loading") : t("login")}
        </button>
        <p className="text-center text-sm text-slate-500">
          {t("no_account")}{" "}
          <Link href="/register" className="text-brand-600 underline">{t("register")}</Link>
        </p>
      </form>
    </div>
  );
}
