"use client";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useI18n } from "@/lib/i18n";

function CodeBlock({ children }: { children: React.ReactNode }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const text = String(children ?? "").replace(/\n$/, "");
  return (
    <div className="relative my-3">
      <button
        className="absolute end-2 top-2 rounded bg-slate-700 px-2 py-0.5 text-xs text-white hover:bg-slate-600"
        onClick={async () => {
          try { await navigator.clipboard.writeText(text); setCopied(true);
                setTimeout(() => setCopied(false), 1500); } catch { /* ignore */ }
        }}>
        {copied ? t("copied") : t("copy")}
      </button>
      <pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 text-sm text-slate-100" dir="ltr">
        <code>{text}</code>
      </pre>
    </div>
  );
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="prose-jaxora break-words text-[15px] leading-7">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          pre: ({ children }) => <>{children}</>,
          code: ({ className, children }) => {
            const isBlock = String(children).includes("\n") ||
              (className || "").includes("language-");
            if (isBlock) return <CodeBlock>{children}</CodeBlock>;
            return (
              <code className="rounded bg-slate-200 dark:bg-slate-700 px-1 py-0.5 text-[13px]" dir="ltr">
                {children}
              </code>
            );
          },
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer"
               className="text-brand-600 dark:text-brand-400 underline">{children}</a>
          ),
          table: ({ children }) => (
            <div className="overflow-x-auto"><table className="my-2 w-full text-sm">{children}</table></div>
          ),
          th: ({ children }) => <th className="border border-slate-300 dark:border-slate-600 px-2 py-1 text-start">{children}</th>,
          td: ({ children }) => <td className="border border-slate-300 dark:border-slate-600 px-2 py-1">{children}</td>,
          ul: ({ children }) => <ul className="my-2 list-disc ps-6">{children}</ul>,
          ol: ({ children }) => <ol className="my-2 list-decimal ps-6">{children}</ol>,
          h1: ({ children }) => <h1 className="my-3 text-xl font-bold">{children}</h1>,
          h2: ({ children }) => <h2 className="my-3 text-lg font-bold">{children}</h2>,
          h3: ({ children }) => <h3 className="my-2 font-bold">{children}</h3>,
          p: ({ children }) => <p className="my-2">{children}</p>,
          blockquote: ({ children }) => (
            <blockquote className="border-s-4 border-brand-400 ps-3 text-slate-600 dark:text-slate-300">{children}</blockquote>
          ),
        }}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
