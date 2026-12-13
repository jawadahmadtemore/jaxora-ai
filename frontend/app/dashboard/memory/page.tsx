"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { MemoryItem } from "@/lib/types";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function MemoryPage() {
  const { t } = useI18n();
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setItems(await api<MemoryItem[]>("/memory")); setMode(""); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);

  async function add() {
    if (!draft.trim()) return;
    try {
      await api("/memory", { method: "POST", body: { content: draft } });
      setDraft(""); await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function search() {
    if (!query.trim()) { load(); return; }
    try {
      const res = await api<{ mode: string; results: MemoryItem[] }>(
        `/memory/search?q=${encodeURIComponent(query)}`);
      setItems(res.results); setMode(res.mode);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function saveEdit(id: number) {
    try {
      await api(`/memory/${id}`, { method: "PATCH", body: { content: editText } });
      setEditing(null); await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function remove(id: number) {
    try { await api(`/memory/${id}`, { method: "DELETE" }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("memory")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      <section className={card + " space-y-3"}>
        <div className="flex gap-2">
          <input className={input} placeholder={t("add_memory")} value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && add()} />
          <button className={btn} onClick={add}>{t("save")}</button>
        </div>
        <div className="flex gap-2">
          <input className={input} placeholder={t("search_memory")} value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className={btnGhost} onClick={search}>{t("search")}</button>
        </div>
        {mode && <p className="text-xs text-slate-500">mode: {mode}</p>}
      </section>
      {items.length === 0 ? <Empty text={t("no_memory")} /> : (
        <ul className="space-y-2">
          {items.map((m) => (
            <li key={m.id} className={card + " flex flex-wrap items-center gap-2 py-3"}>
              {editing === m.id ? (
                <>
                  <input className={input + " flex-1"} value={editText}
                    onChange={(e) => setEditText(e.target.value)} />
                  <button className={btn} onClick={() => saveEdit(m.id)}>{t("save")}</button>
                </>
              ) : (
                <>
                  <span className="min-w-0 flex-1">{m.content}</span>
                  <button className={btnGhost}
                    onClick={() => { setEditing(m.id); setEditText(m.content); }}>
                    ✎
                  </button>
                  <button className={btnGhost} onClick={() => remove(m.id)}>
                    {t("delete")}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
