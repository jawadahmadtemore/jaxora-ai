"use client";
import { useCallback, useEffect, useState } from "react";
import { api, API_URL } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import {
  API_KEY_SCOPES, WEBHOOK_EVENTS,
  type ApiKeyItem, type WebhookDeliveryItem, type WebhookItem,
} from "@/lib/types";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function DeveloperPage() {
  const { t } = useI18n();
  const [hooks, setHooks] = useState<WebhookItem[]>([]);
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<string[]>(["chat.completed"]);
  const [secret, setSecret] = useState("");
  const [keyName, setKeyName] = useState("default");
  const [scopes, setScopes] = useState<string[]>(["chat", "read"]);
  const [newKey, setNewKey] = useState("");
  const [deliveries, setDeliveries] = useState<Record<number, WebhookDeliveryItem[]>>({});

  const load = useCallback(async () => {
    try {
      const [h, k] = await Promise.all([
        api<WebhookItem[]>("/webhooks"), api<ApiKeyItem[]>("/api-keys"),
      ]);
      setHooks(h); setKeys(k);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);

  function toggle(list: string[], value: string, set: (v: string[]) => void) {
    set(list.includes(value) ? list.filter((x) => x !== value) : [...list, value]);
  }
  async function createWebhook() {
    setError("");
    try {
      const res = await api<WebhookItem>("/webhooks", {
        method: "POST", body: { url, events },
      });
      setSecret(res.secret || "");
      setUrl("");
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function removeWebhook(id: number) {
    try { await api(`/webhooks/${id}`, { method: "DELETE" }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function testWebhook(id: number) {
    setError(""); setNotice("");
    try {
      const res = await api<{ status: string; attempts: number }>(
        `/webhooks/${id}/test`, { method: "POST" });
      setNotice(`${res.status} (${res.attempts})`);
      setDeliveries({
        ...deliveries,
        [id]: await api<WebhookDeliveryItem[]>(`/webhooks/${id}/deliveries`),
      });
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

  if (loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("developer")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      {notice && <p className="text-sm text-green-600">{notice}</p>}
      <p className="text-sm text-slate-500" dir="ltr">
        API: {API_URL}/api/v1 · OpenAPI: {API_URL}/docs
      </p>

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("webhooks")}</h2>
        <input className={input} dir="ltr" placeholder={t("webhook_url")}
          value={url} onChange={(e) => setUrl(e.target.value)} />
        <div className="flex flex-wrap gap-3 text-sm">
          {WEBHOOK_EVENTS.map((event) => (
            <label key={event} className="flex items-center gap-1" dir="ltr">
              <input type="checkbox" checked={events.includes(event)}
                onChange={() => toggle(events, event, setEvents)} />
              {event}
            </label>
          ))}
        </div>
        <button className={btn} disabled={!url || events.length === 0}
          onClick={createWebhook}>{t("add_webhook")}</button>
        {secret && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/40 p-3 text-sm">
            <p className="font-medium">{t("secret_once")}</p>
            <code className="mt-1 block break-all" dir="ltr">{secret}</code>
          </div>
        )}
        {hooks.length === 0 ? <Empty /> : (
          <ul className="space-y-3 text-sm">
            {hooks.map((h) => (
              <li key={h.id} className="border-t border-slate-100 dark:border-slate-800 pt-2">
                <span dir="ltr" className="break-all">{h.url}</span>
                <span className="block text-slate-500" dir="ltr">
                  {h.events.join(", ")}
                </span>
                <span className="mt-1 flex gap-2">
                  <button className={btnGhost} onClick={() => testWebhook(h.id)}>
                    {t("test_delivery")}
                  </button>
                  <button className={btnGhost} onClick={() => removeWebhook(h.id)}>
                    {t("delete")}
                  </button>
                </span>
                {(deliveries[h.id] || []).map((d) => (
                  <span key={d.id} className="block text-slate-500">
                    {t("deliveries")}: {d.event} — {d.status}
                    {d.response_code ? ` (${d.response_code})` : ""}
                    {d.error ? ` — ${d.error}` : ""}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("api_keys")}</h2>
        <input className={input} value={keyName} placeholder={t("name")}
          onChange={(e) => setKeyName(e.target.value)} />
        <div className="flex flex-wrap gap-3 text-sm">
          <span>{t("scopes")}:</span>
          {API_KEY_SCOPES.map((scope) => (
            <label key={scope} className="flex items-center gap-1" dir="ltr">
              <input type="checkbox" checked={scopes.includes(scope)}
                onChange={() => toggle(scopes, scope, setScopes)} />
              {scope}
            </label>
          ))}
        </div>
        <button className={btn} disabled={scopes.length === 0} onClick={createKey}>
          {t("create_key")}
        </button>
        {newKey && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/40 p-3 text-sm">
            <p className="font-medium">{t("key_once")}</p>
            <code className="mt-1 block break-all" dir="ltr">{newKey}</code>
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
    </div>
  );
}
