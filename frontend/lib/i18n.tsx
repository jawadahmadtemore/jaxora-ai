"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { Language } from "./types";
import { LANGUAGES } from "./types";

// Full UI strings: en / ps / fa. ar / ur / es / fr / de are partial and
// fall back to English for missing keys (documented in docs/FRONTEND.md).
type Dict = Record<string, string>;

const en: Dict = {
  nav_home: "Home", nav_features: "Features", nav_pricing: "Pricing",
  nav_docs: "Docs", nav_contact: "Contact", login: "Log in",
  register: "Register", logout: "Log out", dashboard: "Dashboard",
  chat: "Chat", documents: "Documents", agents: "Agents",
  memory: "Memory", tasks: "Tasks", settings: "Settings", admin: "Admin",
  hero_title: "JAXORA AI — your intelligent assistant, in your language",
  hero_sub: "Chat, documents, memory, tasks and specialized AI agents — in Pashto, Dari, English and more, on web and Telegram.",
  get_started: "Get started free", view_features: "See features",
  feat_chat_t: "Streaming AI chat", feat_chat_d: "Fast answers with conversation history, models and markdown.",
  feat_docs_t: "Document knowledge (RAG)", feat_docs_d: "Upload PDF, DOCX, TXT or MD and ask questions with cited sources.",
  feat_agents_t: "8 specialized agents", feat_agents_d: "Research, coding, writing, data, documents, business, automation and general help — with your approval for sensitive actions.",
  feat_memory_t: "Long-term memory", feat_memory_d: "JAXORA remembers what matters to you, searchable by meaning.",
  feat_telegram_t: "Telegram + Web", feat_telegram_d: "The same assistant in Telegram and in this web dashboard.",
  feat_languages_t: "8 languages, RTL ready", feat_languages_d: "Pashto, Dari, Arabic and Urdu with full right-to-left layout.",
  pricing_title: "Simple plans", pricing_sub: "Quotas are enforced by the backend. Online billing is not available yet — plans are assigned by the administrator.",
  tokens_month: "tokens / month", messages_month: "messages / month",
  documents_word: "documents", unlimited: "Unlimited",
  billing_soon: "Billing coming soon", current_plan: "Current plan",
  email: "Email", password: "Password", display_name: "Display name",
  password_hint: "At least 10 characters, with letters and digits.",
  login_title: "Welcome back", register_title: "Create your account",
  no_account: "No account yet?", have_account: "Already have an account?",
  auth_not_configured: "Web login is not configured on the server yet (JWT_SECRET). Please contact the administrator.",
  new_chat: "New chat", search_conversations: "Search conversations…",
  send: "Send", type_message: "Type your message…", copy: "Copy",
  copied: "Copied", regenerate: "Regenerate", export_chat: "Export",
  attach: "Attach document", voice: "Voice input",
  voice_unsupported: "Voice input is not supported in this browser.",
  delete: "Delete", model: "Model", thinking: "Thinking…",
  empty_chat: "Start a conversation — ask anything.",
  upload: "Upload", upload_hint: "PDF, DOCX, TXT or MD (max 10 MB).",
  search_docs: "Search in documents", ask_docs: "Ask your documents",
  ask: "Ask", citations: "Sources", no_documents: "No documents yet. Upload your first document.",
  not_found_docs: "Not found in your documents.",
  run_agent: "Run agent", task_placeholder: "Describe the task…",
  auto_route: "Auto (choose for me)", approvals: "Approvals",
  approve: "Approve", reject: "Reject", history: "History",
  no_approvals: "No pending approvals.", tools: "Tools",
  add_memory: "Add memory", search_memory: "Search memory…",
  add_task: "Add task", no_memory: "No memories yet.",
  no_tasks: "No tasks yet.", done_word: "Done",
  profile: "Profile", language: "Language", usage: "Usage this month",
  api_keys: "API keys", create_key: "Create key",
  key_once: "Copy this key now — it is shown only once.",
  revoke: "Revoke", export_data: "Export my data",
  delete_account: "Delete account",
  delete_confirm: "Enter your password to permanently delete your account and data.",
  plan: "Plan", save: "Save", saved: "Saved",
  admin_stats: "Statistics", users: "Users", suspend: "Suspend",
  activate: "Activate", role: "Role", feature_flags: "Feature flags",
  audit_logs: "Audit logs", loading: "Loading…", error: "Something went wrong",
  retry: "Retry", empty: "Nothing here yet.",
  contact_title: "Contact", contact_note: "There is no contact form backend yet — write to us by email:",
  privacy: "Privacy Policy", terms: "Terms of Service",
  footer_note: "JAXORA AI — modular autonomous AI agent platform.",
  theme: "Theme", features_title: "Everything JAXORA can do",
  docs_title: "Documentation", search: "Search", results: "Results",
  status: "Status", actions: "Actions", name: "Name",
};

const ps: Dict = {
  nav_home: "کور", nav_features: "ځانګړتیاوې", nav_pricing: "بیې",
  nav_docs: "لارښود", nav_contact: "اړیکه", login: "ننوتل",
  register: "ثبت‌نام", logout: "وتل", dashboard: "ډشبورډ",
  chat: "خبرې", documents: "اسناد", agents: "ایجنټان",
  memory: "حافظه", tasks: "دندې", settings: "تنظیمات", admin: "مدیر",
  hero_title: "JAXORA AI — ستا هوښیار مرستیال، ستا په ژبه",
  hero_sub: "خبرې، اسناد، حافظه، دندې او متخصص AI ایجنټان — په پښتو، دري، انګلیسي او نورو ژبو، په وېب او Telegram کې.",
  get_started: "وړیا پیل کړه", view_features: "ځانګړتیاوې وګوره",
  feat_chat_t: "ژوندۍ AI خبرې", feat_chat_d: "چټک ځوابونه له تاریخ، ماډلونو او markdown سره.",
  feat_docs_t: "د اسنادو پوهه (RAG)", feat_docs_d: "PDF، DOCX، TXT یا MD پورته کړه او له سرچینو سره ځواب واخله.",
  feat_agents_t: "۸ متخصص ایجنټان", feat_agents_d: "څېړنه، کوډ، لیکنه، ډېټا، اسناد، سوداګري، اتومات او عمومي مرسته — حساس کارونه ستا له تایید سره.",
  feat_memory_t: "اوږدمهاله حافظه", feat_memory_d: "JAXORA مهم شیان یاد ساتي او د مانا له مخې لټول کېږي.",
  feat_telegram_t: "Telegram + وېب", feat_telegram_d: "هماغه مرستیال په Telegram او په دې وېب ډشبورډ کې.",
  feat_languages_t: "۸ ژبې، RTL چمتو", feat_languages_d: "پښتو، دري، عربي او اردو له بشپړ ښي-څخه-کیڼ بڼې سره.",
  pricing_title: "ساده پلانونه", pricing_sub: "حدود په سرور کې عملي کېږي. آنلاین تادیه لا نشته — پلان مدیر ټاکي.",
  tokens_month: "ټوکنه / میاشت", messages_month: "پیغامونه / میاشت",
  documents_word: "اسناد", unlimited: "بې حده",
  billing_soon: "تادیه ژر راځي", current_plan: "اوسنی پلان",
  email: "ایمیل", password: "پاسورډ", display_name: "ښودل کېدونکی نوم",
  password_hint: "لږ تر لږه ۱۰ توري، له حرفونو او شمېرو سره.",
  login_title: "بیا ښه راغلې", register_title: "خپل حساب جوړ کړه",
  no_account: "حساب نه لرې؟", have_account: "حساب لرې؟",
  auth_not_configured: "په سرور کې وېب ننوتل لا نه دي تنظیم شوي (JWT_SECRET). له مدیر سره اړیکه ونیسه.",
  new_chat: "نوې خبرې", search_conversations: "خبرې ولټوه…",
  send: "ولېږه", type_message: "خپل پیغام ولیکه…", copy: "کاپي",
  copied: "کاپي شو", regenerate: "بیا جوړ کړه", export_chat: "ډاونلوډ",
  attach: "سند ونښلوه", voice: "غږیز ننوتل",
  voice_unsupported: "په دې براوزر کې غږیز ننوتل نه ملاتړ کېږي.",
  delete: "حذف", model: "ماډل", thinking: "فکر کوي…",
  empty_chat: "خبرې پیل کړه — هر څه وپوښته.",
  upload: "پورته کړه", upload_hint: "PDF، DOCX، TXT یا MD (تر ۱۰ MB).",
  search_docs: "په اسنادو کې ولټوه", ask_docs: "له اسنادو وپوښته",
  ask: "وپوښته", citations: "سرچینې", no_documents: "لا اسناد نشته. لومړی سند دې پورته کړه.",
  not_found_docs: "ستا په اسنادو کې ونه موندل شو.",
  run_agent: "ایجنټ وچلوه", task_placeholder: "دنده تشریح کړه…",
  auto_route: "اتومات (پخپله وټاکه)", approvals: "تاییدونه",
  approve: "تایید کړه", reject: "رد کړه", history: "تاریخ",
  no_approvals: "د تایید په تمه څه نشته.", tools: "وسایل",
  add_memory: "حافظه اضافه کړه", search_memory: "حافظه ولټوه…",
  add_task: "دنده اضافه کړه", no_memory: "لا حافظه نشته.",
  no_tasks: "لا دندې نشته.", done_word: "بشپړه",
  profile: "پروفایل", language: "ژبه", usage: "د دې میاشتې کارونه",
  api_keys: "API کیليانې", create_key: "کیلي جوړه کړه",
  key_once: "دا کیلي اوس کاپي کړه — یوازې یو ځل ښکاري.",
  revoke: "لغوه کړه", export_data: "زما ډېټا ډاونلوډ کړه",
  delete_account: "حساب حذف کړه",
  delete_confirm: "د حساب او ډېټا د تل لپاره حذفولو لپاره خپل پاسورډ ولیکه.",
  plan: "پلان", save: "وساته", saved: "وساتل شو",
  admin_stats: "احصایه", users: "کارن", suspend: "بند کړه",
  activate: "خلاص کړه", role: "رول", feature_flags: "ځانګړتیا سویچونه",
  audit_logs: "د پلټنې ثبتونه", loading: "بارېږي…", error: "څه غلط شول",
  retry: "بیا هڅه وکړه", empty: "لا دلته څه نشته.",
  contact_title: "اړیکه", contact_note: "د اړیکې فورم سرور لا نشته — په ایمیل راته ولیکه:",
  privacy: "د محرمیت تګلاره", terms: "د خدمت شرطونه",
  footer_note: "JAXORA AI — ماډولر خودمختار AI ایجنټ پلیټفارم.",
  theme: "بڼه", features_title: "JAXORA څه کولی شي",
  docs_title: "لارښود", search: "ولټوه", results: "پایلې",
  status: "حالت", actions: "کارونه", name: "نوم",
};

const fa: Dict = {
  nav_home: "خانه", nav_features: "ویژگی‌ها", nav_pricing: "قیمت‌ها",
  nav_docs: "راهنما", nav_contact: "تماس", login: "ورود",
  register: "ثبت‌نام", logout: "خروج", dashboard: "داشبورد",
  chat: "گفتگو", documents: "اسناد", agents: "ایجنت‌ها",
  memory: "حافظه", tasks: "کارها", settings: "تنظیمات", admin: "مدیر",
  hero_title: "JAXORA AI — دستیار هوشمند شما، به زبان شما",
  hero_sub: "گفتگو، اسناد، حافظه، کارها و ایجنت‌های متخصص AI — به پشتو، دری، انگلیسی و زبان‌های دیگر، در وب و تلگرام.",
  get_started: "رایگان شروع کنید", view_features: "دیدن ویژگی‌ها",
  feat_chat_t: "گفتگوی زنده AI", feat_chat_d: "پاسخ‌های سریع با تاریخچه، مدل‌ها و markdown.",
  feat_docs_t: "دانش اسناد (RAG)", feat_docs_d: "PDF، DOCX، TXT یا MD بارگذاری کنید و با منبع پاسخ بگیرید.",
  feat_agents_t: "۸ ایجنت متخصص", feat_agents_d: "پژوهش، کدنویسی، نوشتن، داده، اسناد، تجارت، خودکارسازی و کمک عمومی — کارهای حساس با تأیید شما.",
  feat_memory_t: "حافظه بلندمدت", feat_memory_d: "JAXORA چیزهای مهم را به یاد می‌سپارد و بر اساس معنا جستجو می‌شود.",
  feat_telegram_t: "تلگرام + وب", feat_telegram_d: "همان دستیار در تلگرام و در این داشبورد وب.",
  feat_languages_t: "۸ زبان، آماده RTL", feat_languages_d: "پشتو، دری، عربی و اردو با چیدمان کامل راست‌به‌چپ.",
  pricing_title: "پلان‌های ساده", pricing_sub: "محدودیت‌ها در سرور اعمال می‌شود. پرداخت آنلاین هنوز نیست — پلان را مدیر تعیین می‌کند.",
  tokens_month: "توکن / ماه", messages_month: "پیام / ماه",
  documents_word: "سند", unlimited: "نامحدود",
  billing_soon: "پرداخت به‌زودی", current_plan: "پلان فعلی",
  email: "ایمیل", password: "رمز عبور", display_name: "نام نمایشی",
  password_hint: "حداقل ۱۰ نویسه، با حروف و ارقام.",
  login_title: "خوش آمدید", register_title: "حساب خود را بسازید",
  no_account: "حساب ندارید؟", have_account: "حساب دارید؟",
  auth_not_configured: "ورود وب در سرور هنوز تنظیم نشده است (JWT_SECRET). با مدیر تماس بگیرید.",
  new_chat: "گفتگوی تازه", search_conversations: "جستجوی گفتگوها…",
  send: "بفرست", type_message: "پیام خود را بنویسید…", copy: "کاپی",
  copied: "کاپی شد", regenerate: "دوباره بساز", export_chat: "دانلود",
  attach: "سند ضمیمه کنید", voice: "ورودی صوتی",
  voice_unsupported: "ورودی صوتی در این مرورگر پشتیبانی نمی‌شود.",
  delete: "حذف", model: "مدل", thinking: "در حال فکر…",
  empty_chat: "گفتگو را شروع کنید — هر چه می‌خواهید بپرسید.",
  upload: "بارگذاری", upload_hint: "PDF، DOCX، TXT یا MD (حداکثر ۱۰ MB).",
  search_docs: "جستجو در اسناد", ask_docs: "از اسناد بپرسید",
  ask: "بپرس", citations: "منابع", no_documents: "هنوز سندی نیست. نخستین سند را بارگذاری کنید.",
  not_found_docs: "در اسناد شما یافت نشد.",
  run_agent: "ایجنت را اجرا کن", task_placeholder: "کار را شرح دهید…",
  auto_route: "خودکار (خودت انتخاب کن)", approvals: "تأییدها",
  approve: "تأیید کن", reject: "رد کن", history: "تاریخچه",
  no_approvals: "تأیید در انتظاری نیست.", tools: "ابزارها",
  add_memory: "حافظه اضافه کن", search_memory: "جستجوی حافظه…",
  add_task: "کار اضافه کن", no_memory: "هنوز حافظه‌ای نیست.",
  no_tasks: "هنوز کاری نیست.", done_word: "انجام شد",
  profile: "پروفایل", language: "زبان", usage: "مصرف این ماه",
  api_keys: "کلیدهای API", create_key: "کلید بساز",
  key_once: "این کلید را حالا کاپی کنید — فقط یک بار نشان داده می‌شود.",
  revoke: "لغو کن", export_data: "داده‌هایم را دانلود کن",
  delete_account: "حذف حساب",
  delete_confirm: "برای حذف همیشگی حساب و داده‌ها رمز عبور را بنویسید.",
  plan: "پلان", save: "ذخیره", saved: "ذخیره شد",
  admin_stats: "آمار", users: "کاربران", suspend: "ببند",
  activate: "فعال کن", role: "نقش", feature_flags: "سویچ‌های ویژگی",
  audit_logs: "ثبت‌های بازرسی", loading: "بارگذاری…", error: "چیزی اشتباه شد",
  retry: "دوباره تلاش کن", empty: "هنوز چیزی اینجا نیست.",
  contact_title: "تماس", contact_note: "فرم تماس سرور هنوز نیست — با ایمیل بنویسید:",
  privacy: "سیاست حریم خصوصی", terms: "شرایط خدمت",
  footer_note: "JAXORA AI — پلتفرم ایجنت خودمختار ماژولر.",
  theme: "ظاهر", features_title: "JAXORA چه می‌تواند",
  docs_title: "راهنما", search: "جستجو", results: "نتایج",
  status: "وضعیت", actions: "کارها", name: "نام",
};

// Partial dictionaries (fallback to English) — see docs/FRONTEND.md.
const ar: Dict = { nav_home: "الرئيسية", nav_features: "الميزات", nav_pricing: "الأسعار", login: "تسجيل الدخول", register: "إنشاء حساب", logout: "تسجيل الخروج", dashboard: "لوحة التحكم", chat: "المحادثة", documents: "المستندات", agents: "الوكلاء", memory: "الذاكرة", tasks: "المهام", settings: "الإعدادات", send: "إرسال", type_message: "اكتب رسالتك…", email: "البريد الإلكتروني", password: "كلمة المرور", search: "بحث", delete: "حذف", save: "حفظ", loading: "جارٍ التحميل…", language: "اللغة", upload: "رفع", ask: "اسأل" };
const ur: Dict = { nav_home: "ہوم", nav_features: "خصوصیات", nav_pricing: "قیمتیں", login: "لاگ ان", register: "رجسٹر", logout: "لاگ آؤٹ", dashboard: "ڈیش بورڈ", chat: "چیٹ", documents: "دستاویزات", agents: "ایجنٹس", memory: "یادداشت", tasks: "کام", settings: "ترتیبات", send: "بھیجیں", type_message: "اپنا پیغام لکھیں…", email: "ای میل", password: "پاس ورڈ", search: "تلاش", delete: "حذف", save: "محفوظ کریں", loading: "لوڈ ہو رہا ہے…", language: "زبان", upload: "اپ لوڈ", ask: "پوچھیں" };
const es: Dict = { nav_home: "Inicio", nav_features: "Funciones", nav_pricing: "Precios", login: "Iniciar sesión", register: "Registrarse", logout: "Cerrar sesión", dashboard: "Panel", chat: "Chat", documents: "Documentos", agents: "Agentes", memory: "Memoria", tasks: "Tareas", settings: "Ajustes", send: "Enviar", type_message: "Escribe tu mensaje…", email: "Correo", password: "Contraseña", search: "Buscar", delete: "Eliminar", save: "Guardar", loading: "Cargando…", language: "Idioma", upload: "Subir", ask: "Preguntar" };
const fr: Dict = { nav_home: "Accueil", nav_features: "Fonctionnalités", nav_pricing: "Tarifs", login: "Se connecter", register: "S'inscrire", logout: "Se déconnecter", dashboard: "Tableau de bord", chat: "Chat", documents: "Documents", agents: "Agents", memory: "Mémoire", tasks: "Tâches", settings: "Réglages", send: "Envoyer", type_message: "Écrivez votre message…", email: "E-mail", password: "Mot de passe", search: "Rechercher", delete: "Supprimer", save: "Enregistrer", loading: "Chargement…", language: "Langue", upload: "Téléverser", ask: "Demander" };
const de: Dict = { nav_home: "Start", nav_features: "Funktionen", nav_pricing: "Preise", login: "Anmelden", register: "Registrieren", logout: "Abmelden", dashboard: "Dashboard", chat: "Chat", documents: "Dokumente", agents: "Agenten", memory: "Gedächtnis", tasks: "Aufgaben", settings: "Einstellungen", send: "Senden", type_message: "Nachricht schreiben…", email: "E-Mail", password: "Passwort", search: "Suchen", delete: "Löschen", save: "Speichern", loading: "Laden…", language: "Sprache", upload: "Hochladen", ask: "Fragen" };

const DICTS: Record<Language, Dict> = { en, ps, fa, ar, ur, es, fr, de };

interface I18nCtx {
  lang: Language;
  setLang: (l: Language) => void;
  t: (key: string) => string;
  rtl: boolean;
}
const Ctx = createContext<I18nCtx>({
  lang: "ps", setLang: () => {}, t: (k) => en[k] || k, rtl: true,
});
export const useI18n = () => useContext(Ctx);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Language>("ps");
  useEffect(() => {
    const saved = localStorage.getItem("jaxora_lang") as Language | null;
    if (saved && DICTS[saved]) setLangState(saved);
  }, []);
  const rtl = LANGUAGES.find((l) => l.code === lang)?.rtl ?? false;
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = rtl ? "rtl" : "ltr";
  }, [lang, rtl]);
  const setLang = useCallback((l: Language) => {
    setLangState(l);
    try { localStorage.setItem("jaxora_lang", l); } catch { /* ignore */ }
  }, []);
  const t = useCallback(
    (key: string) => DICTS[lang][key] || en[key] || key, [lang]);
  return <Ctx.Provider value={{ lang, setLang, t, rtl }}>{children}</Ctx.Provider>;
}
