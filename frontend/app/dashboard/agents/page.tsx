"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { AgentInfo, AgentRun, AgentRunDetail, AgentRunResult, Approval } from "@/lib/types";
import { Markdown } from "@/components/markdown";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function AgentsPage() {
  const { t, lang } = useI18n();
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [task, setTask] = useState("");
  const [agentKey, setAgentKey] = useState("");
  const [result, setResult] = useState<AgentRunResult | null>(null);
  const [detail, setDetail] = useState<AgentRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [a, r, ap] = await Promise.all([
        api<AgentInfo[]>("/agents"),
        api<AgentRun[]>("/agents/runs"),
        api<Approval[]>("/approvals?status=pending"),
      ]);
      setAgents(a); setRuns(r); setApprovals(ap);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);

  async function run() {
    if (!task.trim()) return;
    setBusy(true); setError(""); setResult(null);
    try {
      const res = await api<AgentRunResult>("/agents/run", {
        method: "POST",
        body: { task, agent: agentKey || null },
      });
      setResult(res);
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setBusy(false); }
  }

  async function decide(id: number, ok: boolean) {
    setBusy(true); setError("");
    try {
      await api(`/approvals/${id}/${ok ? "approve" : "reject"}`, { method: "POST" });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setBusy(false); }
  }

  async function openRun(id: number) {
    try { setDetail(await api<AgentRunDetail>(`/agents/runs/${id}`)); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  const name = (a: AgentInfo) => a.name[lang] || a.name.en || a.key;
  const desc = (a: AgentInfo) => a.description[lang] || a.description.en || "";

  if (loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("agents")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}

      <section className="grid gap-3 sm:grid-cols-2">
        {agents.map((a) => (
          <button key={a.key} onClick={() => setAgentKey(a.key)}
            className={card + " text-start " +
              (agentKey === a.key ? "ring-2 ring-brand-600" : "")}>
            <p className="font-bold">{name(a)}</p>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{desc(a)}</p>
            <p className="mt-2 text-xs text-slate-500">
              {t("tools")}: {a.tools.join(", ") || "—"}
            </p>
          </button>
        ))}
      </section>

      <section className={card + " space-y-3"}>
        <div className="flex flex-wrap gap-2">
          <select className="rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent px-2 py-2 text-sm"
            value={agentKey} onChange={(e) => setAgentKey(e.target.value)}>
            <option value="">{t("auto_route")}</option>
            {agents.map((a) => <option key={a.key} value={a.key}>{name(a)}</option>)}
          </select>
          <input className={input + " flex-1"} placeholder={t("task_placeholder")}
            value={task} onChange={(e) => setTask(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && run()} />
          <button className={btn} disabled={busy || !task.trim()} onClick={run}>
            {busy ? t("thinking") : t("run_agent")}
          </button>
        </div>
        {result && (
          <div className="rounded-lg border border-slate-200 dark:border-slate-700 p-3">
            <p className="text-sm text-slate-500">
              {result.agent} · {result.status}
              {result.tools_used?.length ? ` · ${result.tools_used.join(", ")}` : ""}
            </p>
            {result.output && <Markdown text={result.output} />}
            {result.status === "awaiting_approval" && (
              <p className="text-sm font-medium text-amber-600">{t("approvals")} ↓</p>
            )}
          </div>
        )}
      </section>

      <section className={card}>
        <h2 className="font-bold">{t("approvals")}</h2>
        {approvals.length === 0 ? <Empty text={t("no_approvals")} /> : (
          <ul className="mt-3 space-y-2">
            {approvals.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono" dir="ltr">{a.action}</span>
                <span className="text-slate-500">{JSON.stringify(a.arguments)}</span>
                <span className="ms-auto flex gap-2">
                  <button className={btn} disabled={busy}
                    onClick={() => decide(a.id, true)}>{t("approve")}</button>
                  <button className={btnGhost} disabled={busy}
                    onClick={() => decide(a.id, false)}>{t("reject")}</button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={card}>
        <h2 className="font-bold">{t("history")}</h2>
        {runs.length === 0 ? <Empty /> : (
          <ul className="mt-3 space-y-1 text-sm">
            {runs.map((r) => (
              <li key={r.id}>
                <button className="flex w-full flex-wrap gap-2 rounded-lg px-2 py-1.5 text-start hover:bg-slate-100 dark:hover:bg-slate-800"
                  onClick={() => openRun(r.id)}>
                  <span className="font-medium">{r.agent}</span>
                  <span className="min-w-0 flex-1 truncate">{r.task}</span>
                  <span className="text-slate-500">{r.status}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {detail && (
          <div className="mt-4 rounded-lg border border-slate-200 dark:border-slate-700 p-3 text-sm">
            <p className="font-bold">#{detail.id} {detail.agent} — {detail.status}</p>
            {detail.output && <Markdown text={detail.output} />}
            <ol className="mt-2 list-decimal space-y-1 ps-6 text-slate-600 dark:text-slate-300">
              {detail.steps.map((s) => (
                <li key={s.step_index}>
                  {s.kind}/{s.name} — {s.status}
                  {s.output ? `: ${s.output.slice(0, 200)}` : ""}
                </li>
              ))}
            </ol>
          </div>
        )}
      </section>
    </div>
  );
}
