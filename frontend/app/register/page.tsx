"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { LANGUAGES, type Language } from "@/lib/types";
import { btn, card, ErrorBox, input } from "@/components/ui";

export default function Register() {
  const { t, lang } = useI18n();
  const { register } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [language, setLanguage] = useState<Language>(lang);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await register(email.trim(), password, name.trim(), language);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError && err.status === 503
        ? t("auth_not_configured")
        : err instanceof Error ? err.message : t("error"));
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-extrabold">{t("register_title")}</h1>
      <form onSubmit={submit} className={card + " mt-6 space-y-3"}>
        {error && <ErrorBox message={error} />}
        <label className="block text-sm">{t("display_name")}
          <input className={input + " mt-1"} value={name}
            onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block text-sm">{t("email")}
          <input className={input + " mt-1"} type="email" required dir="ltr"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="block text-sm">{t("password")}
          <input className={input + " mt-1"} type="password" required dir="ltr"
            minLength={10} value={password}
            onChange={(e) => setPassword(e.target.value)} />
          <span className="mt-1 block text-xs text-slate-500">{t("password_hint")}</span>
        </label>
        <label className="block text-sm">{t("language")}
          <select className={input + " mt-1"} value={language}
            onChange={(e) => setLanguage(e.target.value as Language)}>
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>{l.label}</option>
            ))}
          </select>
        </label>
        <button className={btn + " w-full"} disabled={busy}>
          {busy ? t("loading") : t("register")}
        </button>
        <p className="text-center text-sm text-slate-500">
          {t("have_account")}{" "}
          <Link href="/login" className="text-brand-600 underline">{t("login")}</Link>
        </p>
      </form>
    </div>
  );
}
