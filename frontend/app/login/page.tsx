"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type { AuthProviders } from "@/lib/types";
import { btn, btnGhost, card, ErrorBox, input } from "@/components/ui";

function LoginForm() {
  const { t } = useI18n();
  const { login } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needMfa, setNeedMfa] = useState(params.get("error") === "mfa_required");
  const [google, setGoogle] = useState(false);
  const [error, setError] = useState(
    params.get("error") === "mfa_required" ? t("mfa_required_note") : "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<AuthProviders>("/auth/providers", { auth: false })
      .then((p) => setGoogle(p.google)).catch(() => setGoogle(false));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await login(email.trim(), password, needMfa ? code.trim() : undefined);
      router.push("/dashboard");
    } catch (err) {
      if (err instanceof ApiError && err.mfaRequired) {
        setNeedMfa(true);
        setError(t("mfa_required_note"));
      } else {
        setError(err instanceof ApiError && err.status === 503
          ? t("auth_not_configured")
          : err instanceof Error ? err.message : t("error"));
      }
    } finally { setBusy(false); }
  }

  async function googleLogin() {
    setBusy(true); setError("");
    try {
      const res = await api<{ authorization_url: string }>(
        "/auth/google/start", { auth: false });
      window.location.href = res.authorization_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : t("error"));
      setBusy(false);
    }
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
        {needMfa && (
          <label className="block text-sm">{t("mfa_code")}
            <input className={input + " mt-1"} dir="ltr" autoComplete="one-time-code"
              value={code} onChange={(e) => setCode(e.target.value)} />
            <span className="mt-1 block text-xs text-slate-500">
              {t("mfa_required_note")}
            </span>
          </label>
        )}
        <button className={btn + " w-full"} disabled={busy}>
          {busy ? t("loading") : t("login")}
        </button>
        {google && (
          <button type="button" className={btnGhost + " w-full"}
            disabled={busy} onClick={googleLogin}>
            {t("google_login")}
          </button>
        )}
        <p className="text-center text-sm text-slate-500">
          <Link href="/forgot-password" className="text-brand-600 underline">
            {t("forgot_password")}
          </Link>
        </p>
        <p className="text-center text-sm text-slate-500">
          {t("no_account")}{" "}
          <Link href="/register" className="text-brand-600 underline">{t("register")}</Link>
        </p>
      </form>
    </div>
  );
}

export default function Login() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}
