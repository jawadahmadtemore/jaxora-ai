import type { Tokens } from "./types";

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");
const BASE = `${API_URL}/api/v1`;

// Stage 5: access token lives only in memory; the refresh token is an
// httpOnly cookie set by the backend (never readable from JS, never in
// localStorage). All requests send credentials so the cookie flows.
let accessToken: string | null = null;
let onSessionLost: (() => void) | null = null;

export function setAccessToken(token: string | null) { accessToken = token; }
export function setSessionLostHandler(fn: () => void) { onSessionLost = fn; }
export function storeTokens(tokens: Tokens) {
  accessToken = tokens.access_token;
}
export function clearTokens() {
  accessToken = null;
  // Remove any pre-2.0.0 localStorage refresh token from older builds.
  try { localStorage.removeItem("jaxora_refresh_token"); } catch { /* ignore */ }
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
  get mfaRequired(): boolean {
    return Boolean(
      this.detail && typeof this.detail === "object" &&
      (this.detail as { mfa_required?: boolean }).mfa_required);
  }
}

async function parseError(res: Response): Promise<ApiError> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string")
      return new ApiError(res.status, data.detail, data.detail);
    if (data?.detail && typeof data.detail === "object" &&
        !Array.isArray(data.detail))
      return new ApiError(
        res.status,
        String(data.detail.message || `Request failed (${res.status})`),
        data.detail);
    if (Array.isArray(data?.detail))
      return new ApiError(res.status,
        data.detail.map((d: { msg?: string }) => d.msg || "error").join("; "),
        data.detail);
  } catch { /* non-JSON */ }
  return new ApiError(res.status, `Request failed (${res.status})`);
}

let refreshing: Promise<boolean> | null = null;
async function tryRefresh(): Promise<boolean> {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    try {
      const res = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({}),
      });
      if (!res.ok) return false;
      storeTokens((await res.json()) as Tokens);
      return true;
    } catch { return false; }
  })();
  try { return await refreshing; } finally { refreshing = null; }
}

interface Options {
  method?: string;
  body?: unknown;
  formData?: FormData;
  auth?: boolean; // default true
}

async function rawFetch(path: string, opts: Options): Promise<Response> {
  const headers: Record<string, string> = {};
  if (opts.auth !== false && accessToken)
    headers.Authorization = `Bearer ${accessToken}`;
  let body: BodyInit | undefined;
  if (opts.formData) {
    body = opts.formData;
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  return fetch(`${BASE}${path}`, { method: opts.method || "GET", headers, body, credentials: "include" });
}

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  let res: Response;
  try {
    res = await rawFetch(path, opts);
  } catch {
    throw new ApiError(0, "Cannot reach the JAXORA server. Check your connection or try again shortly (the free server may be waking up).");
  }
  if (res.status === 401 && opts.auth !== false) {
    if (await tryRefresh()) {
      res = await rawFetch(path, opts);
    } else {
      clearTokens();
      onSessionLost?.();
    }
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** POST /chat/stream — parses Server-Sent Events (delta / done / error). */
export async function streamChat(
  body: { message: string; conversation_id?: number | null; model?: string | null },
  onDelta: (text: string) => void,
): Promise<{ conversation_id: number; model: string; input_tokens: number;
             output_tokens: number; cost_usd: number }> {
  const doFetch = () => fetch(`${BASE}/chat/stream`, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify(body),
  });
  let res: Response;
  try { res = await doFetch(); } catch {
    throw new ApiError(0, "Cannot reach the JAXORA server.");
  }
  if (res.status === 401) {
    if (await tryRefresh()) res = await doFetch();
    else { clearTokens(); onSessionLost?.(); }
  }
  if (!res.ok || !res.body) throw await parseError(res);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let done: { conversation_id: number; model: string; input_tokens: number;
              output_tokens: number; cost_usd: number } | null = null;
  for (;;) {
    const { value, done: finished } = await reader.read();
    if (finished) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      const payload = JSON.parse(data);
      if (event === "delta") onDelta(String(payload.text || ""));
      else if (event === "done") done = payload;
      else if (event === "error") throw new ApiError(502, String(payload.error || "AI error"));
    }
  }
  if (!done) throw new ApiError(502, "Stream ended without a final response.");
  return done;
}
