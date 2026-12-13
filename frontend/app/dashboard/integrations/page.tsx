"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type {
  CalendarEvent, GmailMessage, IntegrationStatus, WhatsAppMessageItem,
} from "@/lib/types";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function IntegrationsPage() {
  const { t } = useI18n();
  const { user } = useAuth();
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [messages, setMessages] = useState<GmailMessage[]>([]);
  const [opened, setOpened] = useState<GmailMessage | null>(null);
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [mail, setMail] = useState({ to: "", subject: "", body: "", confirm: false });
  const [event, setEvent] = useState({ summary: "", start: "", end: "" });
  const [wa, setWa] = useState({ to: "", text: "", confirm: false });
  const [waInbox, setWaInbox] = useState<WhatsAppMessageItem[]>([]);
  const isAdmin = user?.role === "admin";

  const load = useCallback(async () => {
    try {
      const s = await api<IntegrationStatus>("/integrations");
      setStatus(s);
      if (s.google.connected) {
        const [m, e] = await Promise.all([
          api<{ messages: GmailMessage[] }>("/integrations/google/gmail/messages"),
          api<{ events: CalendarEvent[] }>("/integrations/google/calendar/events"),
        ]);
        setMessages(m.messages); setEvents(e.events);
      }
      if (isAdmin && s.whatsapp.configured) {
        setWaInbox(await api<WhatsAppMessageItem[]>("/integrations/whatsapp/messages"));
      }
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t, isAdmin]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (typeof window !== "undefined" &&
        new URLSearchParams(window.location.search).get("connected")) {
      setNotice(t("connected"));
    }
  }, [t]);

  async function connectGoogle() {
    setError("");
    try {
      const res = await api<{ authorization_url: string }>(
        "/integrations/google/connect");
      window.location.href = res.authorization_url;
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function disconnectGoogle() {
    try {
      await api("/integrations/google", { method: "DELETE" });
      setMessages([]); setEvents([]); setOpened(null);
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function searchMail() {
    try {
      const res = await api<{ messages: GmailMessage[] }>(
        `/integrations/google/gmail/messages?q=${encodeURIComponent(query)}`);
      setMessages(res.messages);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function openMail(id: string) {
    try {
      setOpened(await api<GmailMessage>(
        `/integrations/google/gmail/messages/${encodeURIComponent(id)}`));
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function sendMail() {
    setError(""); setNotice("");
    try {
      await api("/integrations/google/gmail/send", {
        method: "POST", body: mail,
      });
      setMail({ to: "", subject: "", body: "", confirm: false });
      setNotice(t("saved"));
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function createEvent() {
    setError("");
    try {
      await api("/integrations/google/calendar/events", {
        method: "POST",
        body: {
          summary: event.summary,
          start: new Date(event.start).toISOString(),
          end: new Date(event.end).toISOString(),
        },
      });
      setEvent({ summary: "", start: "", end: "" });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function sendWhatsApp() {
    setError(""); setNotice("");
    try {
      await api("/integrations/whatsapp/send", { method: "POST", body: wa });
      setWa({ to: "", text: "", confirm: false });
      setNotice(t("saved"));
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading || !status) return <Spinner />;
  const badge = (ok: boolean, label: string) => (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${
      ok ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-200"
         : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"}`}>
      {label}
    </span>
  );
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("integrations")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      {notice && <p className="text-sm text-green-600">{notice}</p>}

      <section className={card + " space-y-3"}>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-bold">Google — {t("gmail")} + {t("calendar")}</h2>
          {badge(status.google.connected,
                 status.google.connected ? t("connected")
                 : status.google.configured ? t("not_connected")
                 : t("not_configured"))}
          {status.google.account_email && (
            <span className="text-sm text-slate-500" dir="ltr">
              {status.google.account_email}
            </span>
          )}
          <span className="ms-auto">
            {status.google.connected
              ? <button className={btnGhost} onClick={disconnectGoogle}>
                  {t("disconnect")}
                </button>
              : <button className={btn} disabled={!status.google.configured}
                  onClick={connectGoogle}>{t("connect")}</button>}
          </span>
        </div>
        {!status.google.configured && (
          <p className="text-sm text-slate-500">{t("not_configured")}</p>
        )}
      </section>

      {status.google.connected && (
        <>
          <section className={card + " space-y-3"}>
            <h2 className="font-bold">{t("gmail")} — {t("inbox")}</h2>
            <div className="flex gap-2">
              <input className={input} value={query} placeholder={t("search")}
                onChange={(e) => setQuery(e.target.value)} />
              <button className={btn} onClick={searchMail}>{t("search")}</button>
            </div>
            {messages.length === 0 ? <Empty /> : (
              <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                {messages.map((m) => (
                  <li key={m.id}>
                    <button className="w-full py-2 text-start hover:text-brand-600"
                      onClick={() => openMail(m.id)}>
                      <span className="font-medium">{m.subject || "(no subject)"}</span>
                      <span className="block text-sm text-slate-500" dir="auto">
                        {m.from} — {m.snippet}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {opened && (
              <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3 text-sm">
                <p className="font-bold">{opened.subject}</p>
                <p className="text-slate-500" dir="auto">{opened.from}</p>
                <p className="mt-2 whitespace-pre-wrap">{opened.body || opened.snippet}</p>
              </div>
            )}
            <div className="space-y-2 border-t border-slate-100 dark:border-slate-800 pt-3">
              <input className={input} dir="ltr" placeholder="to@example.com"
                value={mail.to}
                onChange={(e) => setMail({ ...mail, to: e.target.value })} />
              <input className={input} placeholder={t("subject")}
                value={mail.subject}
                onChange={(e) => setMail({ ...mail, subject: e.target.value })} />
              <textarea className={input} rows={4} placeholder={t("message_body")}
                value={mail.body}
                onChange={(e) => setMail({ ...mail, body: e.target.value })} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={mail.confirm}
                  onChange={(e) => setMail({ ...mail, confirm: e.target.checked })} />
                {t("confirm_send")}
              </label>
              <button className={btn} disabled={!mail.confirm || !mail.to || !mail.body}
                onClick={sendMail}>{t("send")}</button>
            </div>
          </section>

          <section className={card + " space-y-3"}>
            <h2 className="font-bold">{t("calendar")} — {t("upcoming_events")}</h2>
            {events.length === 0 ? <Empty /> : (
              <ul className="space-y-1 text-sm">
                {events.map((e) => (
                  <li key={e.id}>
                    <strong>{e.summary}</strong>{" "}
                    <span className="text-slate-500" dir="ltr">
                      {e.start} → {e.end}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <div className="grid gap-2 sm:grid-cols-3">
              <input className={input} placeholder={t("event_title")}
                value={event.summary}
                onChange={(e) => setEvent({ ...event, summary: e.target.value })} />
              <label className="text-sm">{t("start")}
                <input className={input} type="datetime-local" value={event.start}
                  onChange={(e) => setEvent({ ...event, start: e.target.value })} />
              </label>
              <label className="text-sm">{t("end")}
                <input className={input} type="datetime-local" value={event.end}
                  onChange={(e) => setEvent({ ...event, end: e.target.value })} />
              </label>
            </div>
            <button className={btn}
              disabled={!event.summary || !event.start || !event.end}
              onClick={createEvent}>{t("create_event")}</button>
          </section>
        </>
      )}

      <section className={card + " space-y-3"}>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-bold">{t("whatsapp")}</h2>
          {badge(status.whatsapp.configured,
                 status.whatsapp.configured ? t("connected")
                                            : t("not_configured"))}
          {status.whatsapp.phone_number_id_hint && (
            <span className="text-sm text-slate-500" dir="ltr">
              {status.whatsapp.phone_number_id_hint}
            </span>
          )}
          <span className="text-sm text-slate-500">
            {t("auto_reply")}: {status.whatsapp.auto_reply ? "on" : "off"}
          </span>
        </div>
        {!isAdmin && <p className="text-sm text-slate-500">{t("admin_only_note")}</p>}
        {isAdmin && status.whatsapp.configured && (
          <>
            <div className="space-y-2">
              <input className={input} dir="ltr" placeholder="93700000000"
                value={wa.to}
                onChange={(e) => setWa({ ...wa, to: e.target.value })} />
              <textarea className={input} rows={3} placeholder={t("message_body")}
                value={wa.text}
                onChange={(e) => setWa({ ...wa, text: e.target.value })} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={wa.confirm}
                  onChange={(e) => setWa({ ...wa, confirm: e.target.checked })} />
                {t("confirm_send")}
              </label>
              <button className={btn} disabled={!wa.confirm || !wa.to || !wa.text}
                onClick={sendWhatsApp}>{t("send")}</button>
            </div>
            <h3 className="font-bold">{t("whatsapp_inbox")}</h3>
            {waInbox.length === 0 ? <Empty /> : (
              <ul className="space-y-1 text-sm">
                {waInbox.map((m) => (
                  <li key={m.id}>
                    <strong dir="auto">{m.contact_name || m.from_number}</strong>
                    <span className="text-slate-500" dir="ltr"> {m.from_number}</span>
                    <span className="block">{m.body || `(${m.type})`}</span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <section className={card + " space-y-2"}>
        <div className="flex items-center gap-2">
          <h2 className="font-bold">{t("web_search")}</h2>
          {badge(status.web_search.configured,
                 status.web_search.configured ? t("connected")
                                              : t("not_configured"))}
        </div>
        <p className="text-sm text-slate-500">Tavily</p>
      </section>
    </div>
  );
}
