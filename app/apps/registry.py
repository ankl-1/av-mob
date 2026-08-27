"""App registry — maps package names to AppConfig instances."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .base import AppConfig

log = logging.getLogger(__name__)

_registry: dict[str, AppConfig] = {}
_name_index: dict[str, AppConfig] = {}


def register_app(config: AppConfig) -> None:
    """Register an app config.  Called automatically when app modules are imported."""
    _registry[config.package] = config
    _name_index[config.name.lower()] = config
    # Also register variant packages (e.g., WhatsApp Business).
    for variant in config.foreground_package_variants:
        if variant not in _registry:
            _registry[variant] = config
    log.info("Registered app: %s (%s)", config.name, config.package)


def get_app(package: str | None = None, name: str | None = None) -> AppConfig | None:
    """Look up an app config by package name or human name."""
    if package:
        cfg = _registry.get(package)
        if cfg:
            return cfg
    if name:
        return _name_index.get(name.lower())
    return None


def list_apps() -> list[AppConfig]:
    """Return all registered app configs (deduplicated by name)."""
    seen: set[str] = set()
    apps: list[AppConfig] = []
    for cfg in _registry.values():
        if cfg.name not in seen:
            seen.add(cfg.name)
            apps.append(cfg)
    return apps


def match_foreground_package(foreground_pkg: str | None) -> AppConfig | None:
    """Given a foreground package string, return the matching AppConfig (if any)."""
    if not foreground_pkg:
        return None
    return _registry.get(foreground_pkg)
