"""Plugin architecture.

Every plugin declares: name, description, required config keys, permissions.
A plugin reports status 'ready' only when its real credentials are present;
otherwise 'not_configured'. Plugins must never simulate success.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("jaxora.plugins")


@dataclass
class Plugin:
    name: str
    description: str
    required_config: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    implemented: bool = False  # True only when real API code exists

    def status(self, settings) -> str:
        if not self.implemented:
            return "not_configured"
        for key in self.required_config:
            if not getattr(settings, key, ""):
                return "not_configured"
        return "ready"

    def status_detail(self, settings) -> dict:
        return {"name": self.name, "description": self.description,
                "status": self.status(settings),
                "required_config": self.required_config,
                "permissions": self.permissions}
