"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type { AdminStats, AuditLogItem, FeatureFlag, User } from "@/lib/types";
import { btnGhost, card, Empty, ErrorBox, Spinner } from "@/components/ui";

const PLANS = ["free", "pro", "business", "enterprise"];

export default function AdminPage() {
  const { t } = useI18n();
  const { user } = useAuth();
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [flags, setFlags] = useState<FeatureFlag[]>([]);
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [s, u, f, l] = await Promise.all([
        api<AdminStats>("/admin/stats"),
        api<User[]>("/admin/users"),
        api<FeatureFlag[]>("/admin/feature-flags"),
        api<AuditLogItem[]>("/admin/audit-logs?limit=50"),
      ]);
      setStats(s); setUsers(u); setFlags(f); setLogs(l);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { if (user?.role === "admin") load(); else setLoading(false); },
    [user, load]);

  async function patchUser(id: number, body: Record<string, unknown>) {
    try {
      await api(`/admin/users/${id}`, { method: "PATCH", body });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  async function toggleFlag(flag: FeatureFlag) {
    try {
      await api(`/admin/feature-flags/${flag.key}`, {
        method: "PUT", body: { enabled: !flag.enabled },
      });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading) return <Spinner />;
  if (user?.role !== "admin")
    return <ErrorBox message="Admin access required (403)." />;

  const cards: [string, string][] = stats ? [
    [t("users"), String(stats.web_users)],
    [t("chat"), String(stats.conversations)],
    [t("documents"), String(stats.documents)],
    [t("agents"), String(stats.agent_runs)],
    ["Tokens", stats.total_tokens.toLocaleString()],
    ["Cost", `$${stats.cost_usd.toFixed(4)}`],
  ] : [];

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("admin")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}

      <section>
        <h2 className="font-bold">{t("admin_stats")}</h2>
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {cards.map(([label, value]) => (
            <div key={label} className={card + " text-center"}>
              <p className="text-2xl font-extrabold">{value}</p>
              <p className="text-sm text-slate-500">{label}</p>
            </div>
          ))}
        </div>
        {stats && (
          <p className="mt-2 text-sm text-slate-500">
            AI: {stats.ai_configured ? "✓" : "✗"} · JWT: {stats.jwt_configured ? "✓" : "✗"}
            {" "}· {stats.models.join(", ")}
          </p>
        )}
      </section>

      <section className={card}>
        <h2 className="font-bold">{t("users")}</h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-700 text-start">
                <th className="py-2 text-start">{t("email")}</th>
                <th className="py-2 text-start">{t("role")}</th>
                <th className="py-2 text-start">{t("plan")}</th>
                <th className="py-2 text-start">{t("status")}</th>
                <th className="py-2 text-start">{t("actions")}</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-b border-slate-100 dark:border-slate-800">
                  <td className="py-2" dir="ltr">{u.email}</td>
                  <td className="py-2">
                    <select value={u.role} className="bg-transparent"
                      onChange={(e) => patchUser(u.id, { role: e.target.value })}>
                      <option value="user">user</option>
                      <option value="admin">admin</option>
                    </select>
                  </td>
                  <td className="py-2">
                    <select value={u.plan} className="bg-transparent capitalize"
                      onChange={(e) => patchUser(u.id, { plan: e.target.value })}>
                      {PLANS.map((p) => <option key={p} value={p}>{p}</option>)}
                    </select>
                  </td>
                  <td className="py-2">{u.is_active ? "✓" : "✗"}</td>
                  <td className="py-2">
                    <button className={btnGhost}
                      onClick={() => patchUser(u.id, { is_active: !u.is_active })}>
                      {u.is_active ? t("suspend") : t("activate")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className={card}>
        <h2 className="font-bold">{t("feature_flags")}</h2>
        <ul className="mt-3 space-y-2 text-sm">
          {flags.map((f) => (
            <li key={f.key} className="flex items-center gap-3">
              <code dir="ltr">{f.key}</code>
              <span className="text-slate-500">{f.description}</span>
              <button className={btnGhost + " ms-auto"} onClick={() => toggleFlag(f)}>
                {f.enabled ? "ON" : "OFF"}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className={card}>
        <h2 className="font-bold">{t("audit_logs")}</h2>
        {logs.length === 0 ? <Empty /> : (
          <ul className="mt-3 space-y-1 text-sm">
            {logs.map((l) => (
              <li key={l.id} className="flex flex-wrap gap-2">
                <span className="text-slate-500">
                  {l.created_at ? new Date(l.created_at).toLocaleString() : ""}
                </span>
                <span className="font-medium">{l.action}</span>
                <span className="text-slate-500">{l.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
