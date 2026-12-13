"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, streamChat } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { ChatMessage, Conversation, ConversationDetail, Usage } from "@/lib/types";
import { Markdown } from "@/components/markdown";
import { btn, btnGhost, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function ChatPage() {
  const { t, lang } = useI18n();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState<string>("");
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const fileRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadConversations = useCallback(async (q = "") => {
    const rows = await api<Conversation[]>(
      `/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`);
    setConversations(rows);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        await loadConversations();
        const usage = await api<Usage>("/usage");
        setModels(usage.models);
        if (usage.models.length) setModel(usage.models[0]);
      } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
      finally { setLoading(false); }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function openConversation(id: number) {
    setError("");
    try {
      const detail = await api<ConversationDetail>(`/conversations/${id}`);
      setActiveId(id);
      setMessages(detail.messages);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  function newChat() { setActiveId(null); setMessages([]); setError(""); }

  async function deleteConversation(id: number) {
    try {
      await api(`/conversations/${id}`, { method: "DELETE" });
      if (id === activeId) newChat();
      await loadConversations(search);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true); setError(""); setNotice("");
    setMessages((m) => [...m,
      { role: "user", content: message },
      { role: "assistant", content: "" }]);
    setDraft("");
    try {
      const done = await streamChat(
        { message, conversation_id: activeId, model: model || null },
        (delta) => setMessages((m) => {
          const copy = [...m];
          copy[copy.length - 1] = {
            ...copy[copy.length - 1],
            content: copy[copy.length - 1].content + delta,
          };
          return copy;
        }));
      setActiveId(done.conversation_id);
      await loadConversations(search);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("error"));
      setMessages((m) => m.slice(0, -1));
    } finally { setBusy(false); }
  }

  async function attach(file: File) {
    setNotice(""); setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const doc = await api<{ filename: string; chunk_count: number }>(
        "/documents/upload", { method: "POST", formData: form });
      setNotice(`${doc.filename} ✓ (${doc.chunk_count})`);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  function voice() {
    const w = window as unknown as Record<string, unknown>;
    const Ctor = (w.SpeechRecognition || w.webkitSpeechRecognition) as
      (new () => { lang: string; onresult: (e: unknown) => void;
                   onerror: () => void; start: () => void }) | undefined;
    if (!Ctor) { setNotice(t("voice_unsupported")); return; }
    const rec = new Ctor();
    rec.lang = lang === "ps" ? "ps-AF" : lang === "fa" ? "fa-IR" : lang;
    rec.onresult = (e: unknown) => {
      const ev = e as { results: { [i: number]: { [j: number]: { transcript: string } } } };
      const transcript = ev.results[0][0].transcript;
      setDraft((d) => (d ? d + " " : "") + transcript);
    };
    rec.onerror = () => setNotice(t("voice_unsupported"));
    rec.start();
  }

  function exportChat() {
    const md = messages
      .map((m) => `## ${m.role === "user" ? "You" : "JAXORA AI"}\n\n${m.content}`)
      .join("\n\n");
    const url = URL.createObjectURL(new Blob([md], { type: "text/markdown" }));
    const a = document.createElement("a");
    a.href = url; a.download = "jaxora-chat.md"; a.click();
    URL.revokeObjectURL(url);
  }

  const lastUser = [...messages].reverse().find((m) => m.role === "user");

  if (loading) return <Spinner />;
  return (
    <div className="grid gap-4 md:grid-cols-[240px_1fr]">
      <aside className="space-y-2">
        <button className={btn + " w-full"} onClick={newChat}>{t("new_chat")}</button>
        <input className={input} placeholder={t("search_conversations")}
          value={search}
          onChange={(e) => { setSearch(e.target.value);
                             loadConversations(e.target.value).catch(() => {}); }} />
        <ul className="max-h-[50vh] space-y-1 overflow-y-auto">
          {conversations.map((c) => (
            <li key={c.id} className={`flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm ${
              c.id === activeId ? "bg-brand-100 dark:bg-brand-900" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
              <button className="min-w-0 flex-1 truncate text-start"
                onClick={() => openConversation(c.id)}>{c.title}</button>
              <button aria-label={t("delete")} className="text-slate-400 hover:text-red-600"
                onClick={() => deleteConversation(c.id)}>×</button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="flex min-h-[60vh] flex-col">
        {error && <ErrorBox message={error} />}
        {notice && <p className="py-1 text-sm text-brand-700 dark:text-brand-300">{notice}</p>}
        <div className="flex-1 space-y-4 overflow-y-auto py-4">
          {messages.length === 0 && <Empty text={t("empty_chat")} />}
          {messages.map((m, i) => (
            <div key={i} className={m.role === "user" ? "flex justify-end" : "flex"}>
              <div className={`max-w-[85%] rounded-2xl px-4 py-2 ${
                m.role === "user"
                  ? "bg-brand-600 text-white"
                  : "bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700"}`}>
                {m.role === "user"
                  ? <p className="whitespace-pre-wrap text-[15px] leading-7">{m.content}</p>
                  : m.content
                    ? <Markdown text={m.content} />
                    : <p className="text-slate-500">{t("thinking")}</p>}
                {m.role === "assistant" && m.content && (
                  <button className="mt-1 text-xs text-slate-400 hover:text-brand-600"
                    onClick={() => navigator.clipboard.writeText(m.content).catch(() => {})}>
                    {t("copy")}
                  </button>
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 dark:border-slate-700 pt-3">
          {models.length > 0 && (
            <label className="text-sm text-slate-500">{t("model")}{" "}
              <select className="rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent px-2 py-1 text-sm"
                value={model} onChange={(e) => setModel(e.target.value)}>
                {models.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </label>
          )}
          <button className={btnGhost} onClick={() => fileRef.current?.click()}>
            {t("attach")}
          </button>
          <input ref={fileRef} type="file" className="hidden"
            accept=".pdf,.docx,.txt,.md"
            onChange={(e) => { const f = e.target.files?.[0];
                               if (f) attach(f); e.target.value = ""; }} />
          <button className={btnGhost} onClick={voice}>{t("voice")}</button>
          {lastUser && (
            <button className={btnGhost} disabled={busy}
              onClick={() => send(lastUser.content)}>{t("regenerate")}</button>
          )}
          {messages.length > 0 && (
            <button className={btnGhost} onClick={exportChat}>{t("export_chat")}</button>
          )}
        </div>
        <form className="mt-2 flex gap-2"
          onSubmit={(e) => { e.preventDefault(); send(draft); }}>
          <textarea className={input} rows={2} value={draft}
            placeholder={t("type_message")}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault(); send(draft);
              }
            }} />
          <button className={btn} disabled={busy || !draft.trim()}>
            {busy ? t("thinking") : t("send")}
          </button>
        </form>
      </section>
    </div>
  );
}
