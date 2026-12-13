"""Stage 5 observability: structured logging, in-process metrics, Sentry.

All optional: LOG_FORMAT=json switches log lines to JSON; SENTRY_DSN
enables Sentry if sentry-sdk is installed (requirements-prod). Metrics
are simple in-process counters exposed as Prometheus text at /metrics —
honest scope: per-process, reset on restart (use a real Prometheus
scrape + aggregation for multi-instance production).
"""
from __future__ import annotations

import contextvars
import json
import logging
import threading
import time

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-")


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(settings) -> None:
    level = getattr(logging, str(settings.log_level).upper(), logging.INFO)
    handler = logging.StreamHandler()
    if str(settings.log_format).lower() == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s"
            if False else
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    init_sentry(settings)


_sentry_ready = False


def init_sentry(settings) -> bool:
    """Enable Sentry when DSN set and SDK installed. Never raises."""
    global _sentry_ready
    if _sentry_ready:
        return True
    if not settings.sentry_dsn:
        return False
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=settings.sentry_dsn,
                        traces_sample_rate=settings.sentry_traces_sample_rate,
                        send_default_pii=False)
        _sentry_ready = True
        logging.getLogger("jaxora").info("Sentry enabled")
        return True
    except Exception as exc:  # SDK missing / bad DSN: honest log, continue
        logging.getLogger("jaxora").warning(
            "SENTRY_DSN set but Sentry not enabled: %s", exc)
        return False


class Metrics:
    """Thread-safe in-process counters (Prometheus text rendering)."""

    def __init__(self):
        self._lock = threading.Lock()
        self.requests_total = 0
        self.errors_total = 0
        self.request_seconds_total = 0.0
        self.by_status: dict[str, int] = {}

    def observe(self, status: int, seconds: float) -> None:
        with self._lock:
            self.requests_total += 1
            self.request_seconds_total += seconds
            key = f"{status // 100}xx"
            self.by_status[key] = self.by_status.get(key, 0) + 1
            if status >= 500:
                self.errors_total += 1

    def render(self, *, tokens_total: int = 0, cost_usd_total: float = 0.0,
               version: str = "") -> str:
        with self._lock:
            lines = [
                "# HELP jaxora_http_requests_total HTTP requests served (this process)",
                "# TYPE jaxora_http_requests_total counter",
                f"jaxora_http_requests_total {self.requests_total}",
            ]
            for key in sorted(self.by_status):
                lines.append(
                    f'jaxora_http_responses_total{{status_class="{key}"}} '
                    f"{self.by_status[key]}")
            lines += [
                "# HELP jaxora_http_errors_total HTTP 5xx responses (this process)",
                "# TYPE jaxora_http_errors_total counter",
                f"jaxora_http_errors_total {self.errors_total}",
                "# HELP jaxora_http_request_seconds_total Cumulative request time",
                "# TYPE jaxora_http_request_seconds_total counter",
                f"jaxora_http_request_seconds_total {self.request_seconds_total:.3f}",
                "# HELP jaxora_ai_tokens_total AI tokens recorded (database, all time)",
                "# TYPE jaxora_ai_tokens_total counter",
                f"jaxora_ai_tokens_total {int(tokens_total)}",
                "# HELP jaxora_ai_cost_usd_total Estimated AI cost USD (database, all time)",
                "# TYPE jaxora_ai_cost_usd_total counter",
                f"jaxora_ai_cost_usd_total {float(cost_usd_total):.6f}",
                f'jaxora_build_info{{version="{version}"}} 1',
                "",
            ]
            return "\n".join(lines)


metrics = Metrics()
