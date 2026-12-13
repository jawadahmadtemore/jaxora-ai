"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { TaskItem } from "@/lib/types";
import { btn, btnGhost, card, Empty, ErrorBox, input, Spinner } from "@/components/ui";

export default function TasksPage() {
  const { t } = useI18n();
  const [items, setItems] = useState<TaskItem[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setItems(await api<TaskItem[]>("/tasks")); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);

  async function add() {
    if (!draft.trim()) return;
    try {
      await api("/tasks", { method: "POST", body: { title: draft } });
      setDraft(""); await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function toggle(task: TaskItem) {
    try {
      await api(`/tasks/${task.id}`, {
        method: "PATCH", body: { is_done: !task.is_done },
      });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function remove(id: number) {
    try { await api(`/tasks/${id}`, { method: "DELETE" }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("tasks")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      <section className={card}>
        <div className="flex gap-2">
          <input className={input} placeholder={t("add_task")} value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && add()} />
          <button className={btn} onClick={add}>{t("save")}</button>
        </div>
      </section>
      {items.length === 0 ? <Empty text={t("no_tasks")} /> : (
        <ul className="space-y-2">
          {items.map((task) => (
            <li key={task.id} className={card + " flex items-center gap-3 py-3"}>
              <input type="checkbox" checked={task.is_done}
                onChange={() => toggle(task)} className="h-5 w-5" />
              <span className={`min-w-0 flex-1 ${task.is_done
                ? "text-slate-400 line-through" : ""}`}>{task.title}</span>
              {task.is_done && (
                <span className="text-sm text-green-600">{t("done_word")}</span>
              )}
              <button className={btnGhost} onClick={() => remove(task.id)}>
                {t("delete")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
