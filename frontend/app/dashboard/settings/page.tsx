"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, clearTokens } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { API_KEY_SCOPES, LANGUAGES, type ApiKeyItem, type Language, type Usage } from "@/lib/types";
import { btn, btnGhost, card, ErrorBox, input, QuotaBar, Spinner } from "@/components/ui";

export default function SettingsPage() {
  const { t, lang, setLang } = useI18n();
  const { user, refreshUser } = useAuth();
  const router = useRouter();
  const [name, setName] = useState(user?.display_name || "");
  const [usage, setUsage] = useState<Usage | null>(null);
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [keyName, setKeyName] = useState("default");
  const [scopes, setScopes] = useState<string[]>(["chat", "read"]);
  const [newKey, setNewKey] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [u, k] = await Promise.all([
        api<Usage>("/usage"), api<ApiKeyItem[]>("/api-keys"),
      ]);
      setUsage(u); setKeys(k);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setName(user?.display_name || ""); }, [user]);

  async function saveProfile(language?: Language) {
    setError(""); setNotice("");
    try {
      await api("/auth/me", {
        method: "PATCH",
        body: { display_name: name, language: language || lang },
      });
      await refreshUser();
      setNotice(t("saved"));
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function createKey() {
    setError("");
    try {
      const res = await api<{ api_key: string }>("/api-keys", {
        method: "POST", body: { name: keyName || "default", scopes },
      });
      setNewKey(res.api_key);
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function revokeKey(id: number) {
    try { await api(`/api-keys/${id}`, { method: "DELETE" }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function exportData() {
    try {
      const data = await api<unknown>("/auth/export");
      const url = URL.createObjectURL(new Blob(
        [JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = "jaxora-export.json"; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function deleteAccount() {
    if (!password) return;
    try {
      await api("/auth/me", { method: "DELETE", body: { password } });
      clearTokens();
      router.push("/");
      router.refresh();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading || !user) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("settings")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      {notice && <p className="text-sm text-green-600">{notice}</p>}

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("profile")}</h2>
        <p className="text-sm text-slate-500" dir="ltr">{user.email}</p>
        <label className="block text-sm">{t("display_name")}
          <input className={input + " mt-1"} value={name}
            onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block text-sm">{t("language")}
          <select className={input + " mt-1"} value={lang}
            onChange={(e) => {
              const l = e.target.value as Language;
              setLang(l); saveProfile(l);
            }}>
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>{l.label}</option>
            ))}
          </select>
        </label>
        <button className={btn} onClick={() => saveProfile()}>{t("save")}</button>
        <p className="text-sm">
          {t("plan")}: <strong className="capitalize">{user.plan}</strong>
          <a className="ms-2 text-brand-600 underline" href="/dashboard/billing">
            {t("billing")}
          </a>
        </p>
      </section>

      {usage && (
        <section className={card + " space-y-3"}>
          <h2 className="font-bold">{t("usage")}</h2>
          <QuotaBar label={t("tokens_month")}
            used={usage.month.total_tokens} limit={usage.quota.tokens} />
          <QuotaBar label={t("messages_month")}
            used={usage.month.messages} limit={usage.quota.messages} />
          <p className="text-sm text-slate-500">
            ${usage.month.cost_usd.toFixed(4)} · {usage.models.join(", ")}
          </p>
        </section>
      )}

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("api_keys")}</h2>
        <div className="flex gap-2">
          <input className={input} value={keyName} placeholder={t("name")}
            onChange={(e) => setKeyName(e.target.value)} />
          <button className={btn} onClick={createKey}>{t("create_key")}</button>
        </div>
        <div className="flex flex-wrap gap-3 text-sm">
          <span>{t("scopes")}:</span>
          {API_KEY_SCOPES.map((scope) => (
            <label key={scope} className="flex items-center gap-1" dir="ltr">
              <input type="checkbox" checked={scopes.includes(scope)}
                onChange={() => setScopes(scopes.includes(scope)
                  ? scopes.filter((x) => x !== scope) : [...scopes, scope])} />
              {scope}
            </label>
          ))}
        </div>
        {newKey && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/40 p-3 text-sm">
            <p className="font-medium">{t("key_once")}</p>
            <code className="mt-1 block break-all" dir="ltr">{newKey}</code>
            <button className={btnGhost + " mt-2"}
              onClick={() => navigator.clipboard.writeText(newKey).catch(() => {})}>
              {t("copy")}
            </button>
          </div>
        )}
        <ul className="space-y-1 text-sm">
          {keys.map((k) => (
            <li key={k.id} className="flex flex-wrap items-center gap-2">
              <span>{k.name}</span>
              <code dir="ltr" className="text-slate-500">{k.prefix}…</code>
              <span className="text-slate-500" dir="ltr">
                {(k.scopes || []).join(", ")}
              </span>
              {k.revoked
                ? <span className="text-red-500">revoked</span>
                : <button className={btnGhost + " ms-auto"}
                    onClick={() => revokeKey(k.id)}>{t("revoke")}</button>}
            </li>
          ))}
        </ul>
      </section>

      <section className={card + " space-y-3"}>
        <button className={btnGhost} onClick={exportData}>{t("export_data")}</button>
        <div className="border-t border-red-200 dark:border-red-900 pt-3">
          <h2 className="font-bold text-red-600">{t("delete_account")}</h2>
          <p className="mt-1 text-sm text-slate-500">{t("delete_confirm")}</p>
          <div className="mt-2 flex gap-2">
            <input className={input} type="password" dir="ltr" value={password}
              placeholder={t("password")}
              onChange={(e) => setPassword(e.target.value)} />
            <button disabled={!password}
              className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
              onClick={deleteAccount}>
              {t("delete")}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
