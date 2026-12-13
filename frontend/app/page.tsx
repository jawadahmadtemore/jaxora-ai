"use client";
import Link from "next/link";
import { useI18n } from "@/lib/i18n";
import { btn, btnGhost, card } from "@/components/ui";

const FEATURES = ["chat", "docs", "agents", "memory", "telegram", "languages"];
const AGENTS = ["Research", "Coding", "Writing", "Data Analysis",
                "Document", "Business", "Automation", "General"];

export default function Home() {
  const { t } = useI18n();
  return (
    <div>
      <section className="py-10 text-center">
        <h1 className="mx-auto max-w-3xl text-3xl font-extrabold leading-tight sm:text-5xl">
          {t("hero_title")}
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-lg text-slate-600 dark:text-slate-300">
          {t("hero_sub")}
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/register" className={btn}>{t("get_started")}</Link>
          <Link href="/features" className={btnGhost}>{t("view_features")}</Link>
        </div>
      </section>

      <section className="grid gap-4 py-8 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((f) => (
          <div key={f} className={card}>
            <h2 className="font-bold">{t(`feat_${f}_t`)}</h2>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
              {t(`feat_${f}_d`)}
            </p>
          </div>
        ))}
      </section>

      <section className="py-8 text-center">
        <h2 className="text-2xl font-bold">{t("agents")}</h2>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {AGENTS.map((a) => (
            <span key={a} className="rounded-full border border-brand-300 dark:border-brand-700 px-3 py-1 text-sm">
              {a}
            </span>
          ))}
        </div>
        <p className="mt-6">
          <Link href="/pricing" className="text-brand-600 underline">
            {t("nav_pricing")}
          </Link>
        </p>
      </section>
    </div>
  );
}
