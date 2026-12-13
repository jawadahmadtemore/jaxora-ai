import type { Tokens } from "./types";

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");
const BASE = `${API_URL}/api/v1`;
const REFRESH_KEY = "jaxora_refresh_token";

// Access token lives only in memory; the refresh token is in localStorage
// (documented tradeoff in docs/SECURITY_V2.md — httpOnly cookies are the
// future hardening step and need a backend change).
let accessToken: string | null = null;
let onSessionLost: (() => void) | null = null;

export function setAccessToken(token: string | null) { accessToken = token; }
export function setSessionLostHandler(fn: () => void) { onSessionLost = fn; }
export function getRefreshToken(): string | null {
  try { return localStorage.getItem(REFRESH_KEY); } catch { return null; }
}
export function storeTokens(tokens: Tokens) {
  accessToken = tokens.access_token;
  try { localStorage.setItem(REFRESH_KEY, tokens.refresh_token); } catch { /* ignore */ }
}
export function clearTokens() {
  accessToken = null;
  try { localStorage.removeItem(REFRESH_KEY); } catch { /* ignore */ }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail))
      return data.detail.map((d: { msg?: string }) => d.msg || "error").join("; ");
  } catch { /* non-JSON */ }
  return `Request failed (${res.status})`;
}

let refreshing: Promise<boolean> | null = null;
async function tryRefresh(): Promise<boolean> {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    const refresh = getRefreshToken();
    if (!refresh) return false;
    try {
      const res = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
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
  return fetch(`${BASE}${path}`, { method: opts.method || "GET", headers, body });
}

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  let res: Response;
  try {
    res = await rawFetch(path, opts);
  } catch {
    throw new ApiError(0, "Cannot reach the JAXORA server. Check your connection or try again shortly (the free server may be waking up).");
  }
  if (res.status === 401 && opts.auth !== false && getRefreshToken()) {
    if (await tryRefresh()) {
      res = await rawFetch(path, opts);
    } else {
      clearTokens();
      onSessionLost?.();
    }
  }
  if (!res.ok) throw new ApiError(res.status, await parseError(res));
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
  if (res.status === 401 && getRefreshToken()) {
    if (await tryRefresh()) res = await doFetch();
    else { clearTokens(); onSessionLost?.(); }
  }
  if (!res.ok || !res.body) throw new ApiError(res.status, await parseError(res));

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
