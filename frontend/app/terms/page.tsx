"use client";
import { useI18n } from "@/lib/i18n";

export default function Terms() {
  const { t } = useI18n();
  return (
    <article className="mx-auto max-w-3xl space-y-4 text-slate-700 dark:text-slate-300">
      <h1 className="text-3xl font-extrabold text-slate-900 dark:text-slate-100">{t("terms")}</h1>
      <p>By using JAXORA AI you agree to use it lawfully and only with data
        you have the right to upload. AI answers can be wrong — verify
        important information before acting on it.</p>
      <p>Accounts have monthly usage quotas by plan. The administrator may
        suspend accounts that abuse the service. Sensitive agent actions
        (such as deletions) require your explicit approval.</p>
      <p>The service is provided “as is” during the alpha phase, without
        warranty. Online billing is not available yet; plan changes are made
        by the administrator.</p>
    </article>
  );
}
