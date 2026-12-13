"use client";
import { useI18n } from "@/lib/i18n";

export default function Privacy() {
  const { t } = useI18n();
  return (
    <article className="mx-auto max-w-3xl space-y-4 text-slate-700 dark:text-slate-300">
      <h1 className="text-3xl font-extrabold text-slate-900 dark:text-slate-100">{t("privacy")}</h1>
      <p>JAXORA AI stores the data you give it — account email, conversations,
        memories, tasks, uploaded documents and usage records — only to run
        the assistant for you. Your data is isolated per account and is never
        shown to other users.</p>
      <p>Messages and document text are sent to the configured AI provider
        (OpenAI) to generate answers and embeddings. API keys and passwords
        are stored only as hashes; secrets live in server environment
        variables, never in source code.</p>
      <p>You can export all of your data or permanently delete your account
        at any time from Settings. Deleting the account removes your
        conversations, memories, tasks, documents, keys and usage records.</p>
      <p>This is a pre-release (alpha) product; this policy will be reviewed
        by the operator before public launch.</p>
    </article>
  );
}
