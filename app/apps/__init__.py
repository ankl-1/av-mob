"""App registry — register and look up per-app configs for multi-app support."""

from .base import AppConfig
from .registry import register_app, get_app, list_apps
from . import whatsapp  # noqa: F401 — triggers auto-registration
from . import instagram  # noqa: F401 — triggers auto-registration

__all__ = ["AppConfig", "register_app", "get_app", "list_apps"]
