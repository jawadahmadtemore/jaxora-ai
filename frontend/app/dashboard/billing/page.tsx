"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { BillingPlans, InvoiceItem, SubscriptionInfo } from "@/lib/types";
import { btn, btnGhost, card, Empty, ErrorBox, Spinner } from "@/components/ui";

export default function BillingPage() {
  const { t } = useI18n();
  const [plans, setPlans] = useState<BillingPlans | null>(null);
  const [sub, setSub] = useState<SubscriptionInfo | null>(null);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const [p, s, i] = await Promise.all([
        api<BillingPlans>("/billing/plans"),
        api<SubscriptionInfo>("/billing/subscription"),
        api<InvoiceItem[]>("/billing/invoices"),
      ]);
      setPlans(p); setSub(s); setInvoices(i);
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const q = new URLSearchParams(window.location.search).get("checkout");
    if (q === "success") setNotice(t("checkout_success"));
    if (q === "canceled") setNotice(t("checkout_canceled"));
  }, [t]);

  async function checkout(plan: string) {
    setError("");
    try {
      const res = await api<{ checkout_url: string }>("/billing/checkout", {
        method: "POST", body: { plan },
      });
      window.location.href = res.checkout_url;
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  async function portal() {
    setError("");
    try {
      const res = await api<{ portal_url: string }>("/billing/portal", {
        method: "POST",
      });
      window.location.href = res.portal_url;
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }

  if (loading || !plans || !sub) return <Spinner />;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("billing")}</h1>
      {error && <ErrorBox message={error} onRetry={load} />}
      {notice && <p className="text-sm text-green-600">{notice}</p>}
      {!plans.billing_configured && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/40 px-4 py-3 text-sm">
          {t("billing_not_configured")}
        </p>
      )}
      <section className={card + " space-y-2"}>
        <p>{t("current_plan")}:{" "}
          <strong className="capitalize">{sub.plan}</strong>{" "}
          <span className="text-slate-500">({sub.status})</span>
        </p>
        {sub.current_period_end && (
          <p className="text-sm text-slate-500" dir="ltr">
            {sub.current_period_end}
          </p>
        )}
        {sub.has_customer && (
          <button className={btnGhost} onClick={portal}>
            {t("manage_billing")}
          </button>
        )}
      </section>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {plans.plans.map((p) => (
          <div key={p.plan}
            className={card + (p.current ? " ring-2 ring-brand-600" : "")}>
            <h2 className="text-lg font-bold capitalize">{p.plan}</h2>
            {p.current && (
              <p className="text-sm font-medium text-brand-600">
                {t("current_plan")}
              </p>
            )}
            <ul className="mt-3 space-y-1 text-sm text-slate-600 dark:text-slate-300">
              <li>{p.quota.tokens?.toLocaleString() ?? t("unlimited")} {t("tokens_month")}</li>
              <li>{p.quota.messages?.toLocaleString() ?? t("unlimited")} {t("messages_month")}</li>
              <li>{p.quota.documents?.toLocaleString() ?? t("unlimited")} {t("documents_word")}</li>
            </ul>
            {p.plan !== "free" && !p.current && (
              <button className={btn + " mt-4"}
                disabled={!plans.billing_configured || !p.price_configured}
                onClick={() => checkout(p.plan)}>
                {t("upgrade")}
              </button>
            )}
            {p.plan !== "free" && !p.price_configured && (
              <p className="mt-2 text-xs text-slate-500">{t("not_configured")}</p>
            )}
          </div>
        ))}
      </div>
      <section className={card + " space-y-3"}>
        <h2 className="font-bold">{t("invoices")}</h2>
        {invoices.length === 0 ? <Empty /> : (
          <ul className="space-y-1 text-sm">
            {invoices.map((i) => (
              <li key={i.id} className="flex flex-wrap gap-2">
                <span dir="ltr">
                  {(i.amount_cents / 100).toFixed(2)} {i.currency.toUpperCase()}
                </span>
                <span className="text-slate-500">{i.status}</span>
                {i.hosted_url && (
                  <a className="text-brand-600 underline" href={i.hosted_url}
                    target="_blank" rel="noreferrer">Stripe</a>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
