"use client";
import { useState } from "react";
import { useI18n } from "@/lib/i18n";
import { btn, card, input } from "@/components/ui";

// No contact-form backend exists yet: the form opens the visitor's mail
// app (mailto) and says so honestly instead of faking a submission.
export default function Contact() {
  const { t } = useI18n();
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  return (
    <div className="mx-auto max-w-xl">
      <h1 className="text-3xl font-extrabold">{t("contact_title")}</h1>
      <div className={card + " mt-6 space-y-3"}>
        <p className="text-sm text-slate-600 dark:text-slate-300">{t("contact_note")}</p>
        <input className={input} placeholder="Subject" value={subject}
          onChange={(e) => setSubject(e.target.value)} />
        <textarea className={input} rows={5} placeholder="Message" value={body}
          onChange={(e) => setBody(e.target.value)} />
        <a className={btn}
          href={`mailto:support@example.com?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`}>
          {t("send")}
        </a>
      </div>
    </div>
  );
}
