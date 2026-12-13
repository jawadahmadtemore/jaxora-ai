"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { LANGUAGES, type Language } from "@/lib/types";

function ThemeToggle() {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const saved = localStorage.getItem("jaxora_theme");
    const isDark = saved ? saved === "dark"
      : window.matchMedia("(prefers-color-scheme: dark)").matches;
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);
  return (
    <button aria-label="Toggle theme" className="rounded-lg border border-slate-300 dark:border-slate-600 px-2 py-1 text-sm"
      onClick={() => {
        const next = !dark;
        setDark(next);
        document.documentElement.classList.toggle("dark", next);
        try { localStorage.setItem("jaxora_theme", next ? "dark" : "light"); } catch { /* ignore */ }
      }}>
      {dark ? "☀" : "☾"}
    </button>
  );
}

export function Header() {
  const { t, lang, setLang } = useI18n();
  const { user, logout } = useAuth();
  const router = useRouter();
  const links: [string, string][] = [
    ["/features", t("nav_features")], ["/pricing", t("nav_pricing")],
    ["/docs", t("nav_docs")], ["/contact", t("nav_contact")],
  ];
  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
        <Link href="/" className="text-lg font-extrabold tracking-tight">
          JAXORA <span className="text-brand-600">AI</span>
        </Link>
        <nav className="flex flex-wrap items-center gap-3 text-sm">
          {links.map(([href, label]) => (
            <Link key={href} href={href} className="hover:text-brand-600">{label}</Link>
          ))}
          {user && (
            <Link href="/dashboard" className="font-medium hover:text-brand-600">
              {t("dashboard")}
            </Link>
          )}
        </nav>
        <div className="ms-auto flex items-center gap-2">
          <select aria-label={t("language")} value={lang}
            onChange={(e) => setLang(e.target.value as Language)}
            className="rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent px-2 py-1 text-sm">
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>{l.label}</option>
            ))}
          </select>
          <ThemeToggle />
          {user ? (
            <button className="text-sm hover:text-brand-600"
              onClick={async () => { await logout(); router.push("/"); }}>
              {t("logout")}
            </button>
          ) : (
            <>
              <Link href="/login" className="text-sm hover:text-brand-600">{t("login")}</Link>
              <Link href="/register"
                className="rounded-lg bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">
                {t("register")}
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

export function Footer() {
  const { t } = useI18n();
  return (
    <footer className="border-t border-slate-200 dark:border-slate-700 py-8">
      <div className="mx-auto flex max-w-6xl flex-wrap gap-4 px-4 text-sm text-slate-500">
        <span>{t("footer_note")}</span>
        <nav className="ms-auto flex gap-4">
          <Link href="/privacy" className="hover:text-brand-600">{t("privacy")}</Link>
          <Link href="/terms" className="hover:text-brand-600">{t("terms")}</Link>
          <Link href="/contact" className="hover:text-brand-600">{t("nav_contact")}</Link>
        </nav>
      </div>
    </footer>
  );
}

export function DashboardNav() {
  const { t } = useI18n();
  const { user } = useAuth();
  const pathname = usePathname();
  const items: [string, string][] = [
    ["/dashboard", t("chat")],
    ["/dashboard/documents", t("documents")],
    ["/dashboard/agents", t("agents")],
    ["/dashboard/memory", t("memory")],
    ["/dashboard/tasks", t("tasks")],
    ["/dashboard/integrations", t("integrations")],
    ["/dashboard/billing", t("billing")],
    ["/dashboard/developer", t("developer")],
    ["/dashboard/settings", t("settings")],
  ];
  if (user?.role === "admin") items.push(["/dashboard/admin", t("admin")]);
  return (
    <nav className="flex gap-1 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible">
      {items.map(([href, label]) => {
        const active = href === "/dashboard"
          ? pathname === "/dashboard" : pathname.startsWith(href);
        return (
          <Link key={href} href={href}
            className={`whitespace-nowrap rounded-lg px-3 py-2 text-sm ${
              active ? "bg-brand-600 text-white"
                     : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
