"use client";
import Link from "next/link";
import { useI18n } from "@/lib/i18n";
import { btn, card } from "@/components/ui";

const FEATURES = ["chat", "docs", "agents", "memory", "telegram", "languages"];

export default function Features() {
  const { t } = useI18n();
  return (
    <div>
      <h1 className="text-3xl font-extrabold">{t("features_title")}</h1>
      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        {FEATURES.map((f) => (
          <div key={f} className={card}>
            <h2 className="font-bold">{t(`feat_${f}_t`)}</h2>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
              {t(`feat_${f}_d`)}
            </p>
          </div>
        ))}
      </div>
      <p className="mt-8"><Link href="/register" className={btn}>{t("get_started")}</Link></p>
    </div>
  );
}
