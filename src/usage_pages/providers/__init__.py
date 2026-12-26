from .base import FetchError, LoginRequired, Provider, Reading
from .claude import Claude
from .codex import Codex

PROVIDERS: dict[str, Provider] = {
    provider.id: provider for provider in (Codex(), Claude())
}

__all__ = ["PROVIDERS", "FetchError", "LoginRequired", "Provider", "Reading"]
