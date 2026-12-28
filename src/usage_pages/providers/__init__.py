from .base import FetchError, LoginRequired, Provider, Reading
from .claude import Claude
from .codex import Codex
from .grok import Grok

PROVIDERS: dict[str, Provider] = {
    provider.id: provider for provider in (Codex(), Claude(), Grok())
}

__all__ = ["PROVIDERS", "FetchError", "LoginRequired", "Provider", "Reading"]
