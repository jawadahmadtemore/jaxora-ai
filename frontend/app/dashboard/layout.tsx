"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";
import { DashboardNav } from "@/components/shell";
import { Spinner } from "@/components/ui";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);
  if (loading || !user) return <Spinner />;
  return (
    <div className="grid gap-6 lg:grid-cols-[200px_1fr]">
      <aside><DashboardNav /></aside>
      <section className="min-w-0">{children}</section>
    </div>
  );
}
