"""Abstract base for per-app configuration."""

from __future__ import annotations

from abc import ABC, abstractmethod


class AppConfig(ABC):
    """One class per supported app.  Subclass and register with ``register_app``."""

    # ---- Identity ----
    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable app name, e.g. 'WhatsApp'."""

    @property
    @abstractmethod
    def package(self) -> str:
        """Android package name, e.g. 'com.whatsapp'."""

    # ---- UI knowledge ----
    @property
    @abstractmethod
    def ui_description(self) -> str:
        """Detailed description of the app's UI structure for the model prompt."""

    @property
    @abstractmethod
    def navigation_principles(self) -> str:
        """App-specific navigation tips (tab bar location, gestures, etc.)."""

    @property
    @abstractmethod
    def safety_rules(self) -> str:
        """App-specific safety rules (untrusted content, auth screens, etc.)."""

    @property
    def known_workflows(self) -> str:
        """Optional: common task patterns to help the model."""
        return ""

    # ---- Detection heuristics ----
    @property
    def foreground_package_variants(self) -> list[str]:
        """Package names that count as 'this app is foreground'.
        Some apps have multiple activity packages."""
        return [self.package]
