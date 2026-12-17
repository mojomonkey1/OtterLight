"""Cloud adapters. The core talks to these, never to a cloud SDK directly."""

from .base import CloudAdapter, Fact, Scope

__all__ = ["CloudAdapter", "Fact", "Scope"]
