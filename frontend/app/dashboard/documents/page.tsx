"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { Citation, DocumentItem, SearchResult } from "@/lib/types";
import { Markdown } from "@/components/markdown";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function DocumentsPage() {
  const { t } = useI18n();
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [citations, setCitations] = useState<Citation[]>([]);
  const [found, setFound] = useState<boolean | null>(null);

  const load = useCallback(async () => {
    try { setDocs(await api<DocumentItem[]>("/documents")); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);

  async function upload(file: File) {
    setBusy(true); setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      await api("/documents/upload", { method: "POST", formData: form });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setBusy(false); }
  }

  async function remove(id: number) {
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function search() {
    if (!query.trim()) return;
    setBusy(true); setError("");
    try {
      const res = await api<{ results: SearchResult[] }>("/documents/search", {
        method: "POST", body: { query },
      });
      setResults(res.results);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setBusy(false); }
  }

  async function ask() {
    if (!question.trim()) return;
    setBusy(true); setError("");
    try {
      const res = await api<{ answer: string; citations: Citation[]; found: boolean }>(
        "/documents/ask", { method: "POST", body: { question } });
      setAnswer(res.answer); setCitations(res.citations); setFound(res.found);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setBusy(false); }
  }

  if (loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("documents")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}

      <section className={card}>
        <label className="block text-sm font-medium">{t("upload")}
          <span className="block text-xs font-normal text-slate-500">{t("upload_hint")}</span>
          <input type="file" accept=".pdf,.docx,.txt,.md" disabled={busy}
            className="mt-2 block text-sm"
            onChange={(e) => { const f = e.target.files?.[0];
                               if (f) upload(f); e.target.value = ""; }} />
        </label>
        {busy && <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>}
      </section>

      <section>
        {docs.length === 0 ? <Empty text={t("no_documents")} /> : (
          <ul className="space-y-2">
            {docs.map((d) => (
              <li key={d.id} className={card + " flex flex-wrap items-center gap-3 py-3"}>
                <span className="font-medium">{d.filename}</span>
                <span className="text-sm text-slate-500">
                  {(d.size_bytes / 1024).toFixed(1)} KB · {d.chunk_count} chunks · {d.status}
                </span>
                <button className={btnGhost + " ms-auto"} onClick={() => remove(d.id)}>
                  {t("delete")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("ask_docs")}</h2>
        <div className="flex gap-2">
          <input className={input} value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask()} />
          <button className={btn} disabled={busy} onClick={ask}>{t("ask")}</button>
        </div>
        {found === false && <p className="text-sm text-slate-500">{t("not_found_docs")}</p>}
        {answer && found && <Markdown text={answer} />}
        {citations.length > 0 && (
          <div className="text-sm">
            <p className="font-medium">{t("citations")}:</p>
            <ul className="list-disc ps-6 text-slate-600 dark:text-slate-300">
              {citations.map((c, i) => (
                <li key={i}>{c.filename} #{c.chunk_index} ({c.score.toFixed(3)})</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("search_docs")}</h2>
        <div className="flex gap-2">
          <input className={input} value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className={btn} disabled={busy} onClick={search}>{t("search")}</button>
        </div>
        {results.map((r, i) => (
          <div key={i} className="rounded-lg border border-slate-200 dark:border-slate-700 p-3 text-sm">
            <p className="font-medium">{r.filename} #{r.chunk_index}
              <span className="ms-2 text-slate-500">{r.score.toFixed(3)}</span></p>
            <p className="mt-1 whitespace-pre-wrap text-slate-600 dark:text-slate-300">{r.text}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
