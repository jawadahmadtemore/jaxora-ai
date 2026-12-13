"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { card, ErrorBox } from "@/components/ui";

function Verify() {
  const { t } = useI18n();
  const token = useSearchParams().get("token") || "";
  const [state, setState] = useState<"busy" | "ok" | "fail">("busy");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!token) { setState("fail"); setError(t("verify_failed")); return; }
    api("/auth/verify-email", { method: "POST", auth: false, body: { token } })
      .then(() => setState("ok"))
      .catch((e) => {
        setState("fail");
        setError(e instanceof Error ? e.message : t("verify_failed"));
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-extrabold">{t("verify_email")}</h1>
      <div className={card + " mt-6 space-y-3"}>
        {state === "busy" && <p className="text-sm">{t("verifying")}</p>}
        {state === "ok" && <p className="text-sm text-green-600">{t("email_verified")} ✓</p>}
        {state === "fail" && <ErrorBox message={error} />}
        <Link href="/login" className="text-sm text-brand-600 underline">
          {t("back_to_login")}
        </Link>
      </div>
    </div>
  );
}

export default function VerifyEmail() {
  return <Suspense fallback={null}><Verify /></Suspense>;
}
