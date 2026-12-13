export type Language = "en" | "ps" | "fa" | "ar" | "es" | "fr" | "de" | "ur";
export const LANGUAGES: { code: Language; label: string; rtl: boolean }[] = [
  { code: "en", label: "English", rtl: false },
  { code: "ps", label: "پښتو", rtl: true },
  { code: "fa", label: "دری", rtl: true },
  { code: "ar", label: "العربية", rtl: true },
  { code: "ur", label: "اردو", rtl: true },
  { code: "es", label: "Español", rtl: false },
  { code: "fr", label: "Français", rtl: false },
  { code: "de", label: "Deutsch", rtl: false },
];

export interface User {
  id: number; email: string; display_name: string | null;
  role: "admin" | "user"; plan: string; language: Language;
  is_active: boolean; created_at: string | null;
  email_verified?: boolean; mfa_enabled?: boolean;
}
export interface Tokens {
  access_token: string; refresh_token: string; token_type: string;
  expires_in: number; user: User;
}
export interface Conversation {
  id: number; title: string; model: string | null;
  created_at: string | null; updated_at: string | null;
}
export interface ChatMessage {
  id?: number; role: "user" | "assistant" | string;
  content: string; model?: string | null;
}
export interface ConversationDetail extends Conversation { messages: ChatMessage[] }
export interface MemoryItem { id: number; content: string }
export interface TaskItem { id: number; title: string; is_done: boolean }
export interface ApiKeyItem {
  id: number; name: string; prefix: string; scopes: string[];
  revoked: boolean;
  last_used_at: string | null;
}
export interface Usage {
  plan: string;
  month: { input_tokens: number; output_tokens: number; total_tokens: number;
           cost_usd: number; messages: number; period_start: string };
  quota: { tokens: number | null; messages: number | null };
  models: string[];
}
export interface DocumentItem {
  id: number; filename: string; content_type: string | null;
  size_bytes: number; status: string; chunk_count: number;
  created_at: string | null;
}
export interface SearchResult {
  document_id: number; filename: string; chunk_index: number;
  text: string; score: number;
}
export interface Citation {
  document_id: number; filename: string; chunk_index: number; score: number;
}
export interface AgentInfo {
  key: string;
  name: Record<string, string>;
  description: Record<string, string>;
  tools: string[];
}
export interface AgentRun {
  id: number; agent: string; task: string; status: string;
  model: string | null; output: string | null;
  input_tokens: number; output_tokens: number;
  created_at: string | null; finished_at: string | null;
}
export interface AgentStep {
  step_index: number; kind: string; name: string; status: string;
  input: string | null; output: string | null;
}
export interface AgentRunDetail extends AgentRun { steps: AgentStep[] }
export interface AgentRunResult {
  run_id: number; agent: string; routed_by: string; status: string;
  output: string | null; tools_used: string[]; approval_id: number | null;
  input_tokens?: number; output_tokens?: number;
}
export interface Approval {
  id: number; run_id: number | null; action: string;
  arguments: Record<string, unknown>; status: string;
  result: string | null; created_at: string | null; decided_at: string | null;
}
export interface AdminStats {
  web_users: number; conversations: number; messages: number;
  documents: number; agent_runs: number; input_tokens: number;
  output_tokens: number; total_tokens: number; cost_usd: number;
  models: string[]; ai_configured: boolean; jwt_configured: boolean;
}
export interface AuditLogItem {
  id: number; web_user_id: number | null; action: string;
  detail: string | null; created_at: string | null;
}
export interface FeatureFlag { key: string; enabled: boolean; description: string | null }
export interface IntegrationStatus {
  google: { configured: boolean; connected: boolean;
            account_email: string | null; scopes: string[]; services: string[] };
  whatsapp: { configured: boolean; connected: boolean;
              phone_number_id_hint: string | null; auto_reply: boolean;
              webhook_configured: boolean };
  web_search: { configured: boolean; connected: boolean; provider: string };
  billing: { configured: boolean; provider: string; plans_configured: string[] };
}
export interface GmailMessage {
  id: string; thread_id: string; from: string; to: string;
  subject: string; date: string; snippet: string; body?: string;
}
export interface CalendarEvent {
  id: string; summary: string; description: string; location: string;
  start: string | null; end: string | null; html_link: string | null;
}
export interface WhatsAppMessageItem {
  id: number; from_number: string; contact_name: string | null;
  type: string; body: string | null; replied: boolean;
  created_at: string | null;
}
export interface BillingPlan {
  plan: string;
  quota: { tokens: number | null; messages: number | null;
           documents: number | null };
  price_configured: boolean; current: boolean;
}
export interface BillingPlans {
  billing_configured: boolean; provider: string;
  current_plan: string; plans: BillingPlan[];
}
export interface SubscriptionInfo {
  plan: string; billing_configured: boolean; status: string;
  current_period_end: string | null; has_customer: boolean;
}
export interface InvoiceItem {
  id: number; provider_invoice_id: string; amount_cents: number;
  currency: string; status: string; hosted_url: string | null;
  created_at: string | null;
}
export interface WebhookItem {
  id: number; url: string; events: string[]; is_active: boolean;
  created_at: string | null; secret?: string; note?: string;
}
export interface WebhookDeliveryItem {
  id: number; event: string; status: string; attempts: number;
  response_code: number | null; error: string | null;
  created_at: string | null;
}
export const WEBHOOK_EVENTS = [
  "chat.completed", "document.uploaded", "agent.completed",
  "subscription.changed",
] as const;
export const API_KEY_SCOPES = ["chat", "documents", "agents", "read"] as const;

export interface AuthProviders {
  password: boolean; google: boolean;
  email_verification: boolean; email_verification_required: boolean;
  password_reset: boolean; mfa: boolean;
}
export interface MfaStatus {
  enabled: boolean; configured: boolean; recovery_codes_remaining: number;
}
