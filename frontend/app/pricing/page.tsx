"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { BillingPlans } from "@/lib/types";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { btn, card } from "@/components/ui";

// Quotas mirror backend defaults (app/core/config.py QUOTA_* env vars).
const PLANS = [
  { key: "free", name: "Free", tokens: "100,000", messages: "200", docs: "20" },
  { key: "pro", name: "Pro", tokens: "1,000,000", messages: "2,000", docs: "200" },
  { key: "business", name: "Business", tokens: "5,000,000", messages: "10,000", docs: "1,000" },
  { key: "enterprise", name: "Enterprise", tokens: null, messages: null, docs: null },
];

export default function Pricing() {
  const { t } = useI18n();
  const { user } = useAuth();
  const [billing, setBilling] = useState<BillingPlans | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (user) {
      api<BillingPlans>("/billing/plans").then(setBilling).catch(() => {});
    }
  }, [user]);
  async function checkout(plan: string) {
    setError("");
    try {
      const res = await api<{ checkout_url: string }>("/billing/checkout", {
        method: "POST", body: { plan },
      });
      window.location.href = res.checkout_url;
    } catch (e) { setError(e instanceof Error ? e.message : t("error")); }
  }
  return (
    <div>
      <h1 className="text-3xl font-extrabold">{t("pricing_title")}</h1>
      <p className="mt-2 max-w-2xl text-slate-600 dark:text-slate-300">
        {t("pricing_sub")}
      </p>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      {user && billing && !billing.billing_configured && (
        <p className="mt-2 text-sm text-amber-600">
          {t("billing_not_configured")}
        </p>
      )}
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {PLANS.map((p) => (
          <div key={p.key} className={card + (user?.plan === p.key
            ? " ring-2 ring-brand-600" : "")}>
            <h2 className="text-lg font-bold">{p.name}</h2>
            {user?.plan === p.key && (
              <p className="text-sm font-medium text-brand-600">{t("current_plan")}</p>
            )}
            <ul className="mt-3 space-y-1 text-sm text-slate-600 dark:text-slate-300">
              <li>{p.tokens ?? t("unlimited")} {t("tokens_month")}</li>
              <li>{p.messages ?? t("unlimited")} {t("messages_month")}</li>
              <li>{p.docs ?? t("unlimited")} {t("documents_word")}</li>
            </ul>
            {p.key !== "free" && user && user.plan !== p.key ? (
              <button className={btn + " mt-4"}
                disabled={!billing?.billing_configured ||
                  !billing.plans.find((x) => x.plan === p.key)?.price_configured}
                onClick={() => checkout(p.key)}>
                {t("upgrade")}
              </button>
            ) : (
              <p className="mt-4 text-sm text-slate-500">
                {user ? t("current_plan") : t("billing_soon")}
              </p>
            )}
          </div>
        ))}
      </div>
      {!user && (
        <p className="mt-8"><Link href="/register" className={btn}>{t("get_started")}</Link></p>
      )}
    </div>
  );
}
