"use client";
import { API_URL } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { card } from "@/components/ui";

const ENDPOINTS: [string, string][] = [
  ["POST /api/v1/auth/register", "Create account (email + password)"],
  ["POST /api/v1/auth/login", "Log in, get access + refresh tokens"],
  ["POST /api/v1/auth/refresh", "Rotate refresh token"],
  ["POST /api/v1/chat", "AI chat (JSON)"],
  ["POST /api/v1/chat/stream", "AI chat (Server-Sent Events)"],
  ["GET /api/v1/conversations", "Your conversations"],
  ["POST /api/v1/documents/upload", "Upload PDF/DOCX/TXT/MD for RAG"],
  ["POST /api/v1/documents/ask", "Ask documents, cited answer"],
  ["POST /api/v1/agents/run", "Run a specialized agent"],
  ["GET /api/v1/usage", "Plan, quota and token usage"],
  ["POST /api/v1/api-keys", "Create a developer API key with scopes (shown once)"],
  ["GET /api/v1/integrations", "Google / WhatsApp / search / billing status"],
  ["GET /api/v1/integrations/google/connect", "Start Google OAuth (Gmail + Calendar)"],
  ["POST /api/v1/billing/checkout", "Stripe checkout for a plan upgrade"],
  ["POST /api/v1/webhooks", "Register a developer webhook (signed deliveries)"],
];

export default function Docs() {
  const { t } = useI18n();
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-extrabold">{t("docs_title")}</h1>
      <section className={card}>
        <h2 className="font-bold">Using JAXORA</h2>
        <ol className="mt-2 list-decimal space-y-1 ps-6 text-sm text-slate-600 dark:text-slate-300">
          <li>Register, then open the dashboard chat.</li>
          <li>Upload documents and ask questions — answers cite sources.</li>
          <li>Run specialized agents; sensitive actions ask your approval.</li>
          <li>Save memories and tasks; JAXORA uses them in chat.</li>
          <li>The same assistant is available in Telegram.</li>
        </ol>
      </section>
      <section className={card}>
        <h2 className="font-bold">Developer API</h2>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
          Base URL: <code dir="ltr">{API_URL}/api/v1</code>. Authenticate with
          <code dir="ltr"> Authorization: Bearer &lt;token&gt;</code> or an
          <code dir="ltr"> X-API-Key</code> from Settings. Interactive OpenAPI
          docs: <a className="text-brand-600 underline" href={`${API_URL}/docs`}
          target="_blank" rel="noreferrer">{API_URL}/docs</a>
        </p>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-sm">
            <tbody>
              {ENDPOINTS.map(([ep, desc]) => (
                <tr key={ep} className="border-b border-slate-200 dark:border-slate-700">
                  <td className="py-2 pe-4 font-mono text-[13px]" dir="ltr">{ep}</td>
                  <td className="py-2 text-slate-600 dark:text-slate-300">{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
