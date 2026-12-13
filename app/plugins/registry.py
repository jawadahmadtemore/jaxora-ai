"""Plugin registry. Gmail/WhatsApp/Calendar/File are honest placeholders in V1
(structure + config + permissions documented; no fake API calls).
Web Search is real when TAVILY_API_KEY is set. See docs/ARCHITECTURE.md."""
from __future__ import annotations

import httpx

from app.plugins.base import Plugin

PLUGINS: dict[str, Plugin] = {
    "gmail": Plugin("gmail", "Gmail read/send (planned V1.2). Needs Google OAuth client + refresh token.",
                    ["gmail_client_id", "gmail_client_secret"], ["mail.read", "mail.send"]),
    "whatsapp": Plugin("whatsapp", "WhatsApp Business Cloud API (planned V1.3). Needs Meta app + phone number id + token.",
                       ["whatsapp_token", "whatsapp_phone_number_id"], ["whatsapp.send"]),
    "google_calendar": Plugin("google_calendar", "Google Calendar (planned). Needs Google OAuth.",
                              ["google_calendar_credentials"], ["calendar.read", "calendar.write"]),
    "web_search": Plugin("web_search", "Real web search via Tavily when TAVILY_API_KEY is set.",
                         ["tavily_api_key"], ["web.search"], implemented=True),
    "file_management": Plugin("file_management", "Managed file storage (planned). V1 handles Telegram documents directly.",
                              [], ["files.read", "files.write"]),
}


def plugin_statuses(settings) -> list[dict]:
    return [p.status_detail(settings) for p in PLUGINS.values()]


async def web_search(settings, query: str, max_results: int = 5) -> list[dict]:
    """Real Tavily search. Raises RuntimeError when not configured — never fakes results."""
    if not settings.tavily_api_key:
        raise RuntimeError("web search not configured: TAVILY_API_KEY missing")
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={"api_key": settings.tavily_api_key, "query": query,
                  "max_results": max_results, "include_answer": True})
        resp.raise_for_status()
        data = resp.json()
    results = [{"title": r.get("title", ""), "url": r.get("url", ""),
                "snippet": (r.get("content") or "")[:500]}
               for r in data.get("results", [])]
    if data.get("answer"):
        results.insert(0, {"title": "Answer", "url": "", "snippet": data["answer"][:1000]})
    return results
