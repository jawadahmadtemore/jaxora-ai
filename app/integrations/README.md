# Integrations

External integrations live behind the plugin registry (`app/plugins/`).
V1 status: Web Search is real when `TAVILY_API_KEY` is set. Gmail, WhatsApp
Business, Google Calendar and File Management are structured placeholders
(config keys, permissions, status reporting) and report `not_configured` —
they never simulate success. See `docs/ARCHITECTURE.md` for the roadmap.
