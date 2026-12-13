import type { Metadata } from "next";
import "./globals.css";
import { I18nProvider } from "@/lib/i18n";
import { AuthProvider } from "@/lib/auth";
import { Footer, Header } from "@/components/shell";

export const metadata: Metadata = {
  title: "JAXORA AI",
  description: "Modular autonomous AI agent — chat, documents, memory, tasks and specialized agents in 8 languages.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ps" dir="rtl" suppressHydrationWarning>
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased dark:bg-slate-950 dark:text-slate-100">
        <I18nProvider>
          <AuthProvider>
            <Header />
            <main className="mx-auto w-full max-w-6xl px-4 py-8">{children}</main>
            <Footer />
          </AuthProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
