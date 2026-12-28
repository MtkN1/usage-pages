"""What a service has to offer. Add a service by implementing `Provider`."""

from __future__ import annotations

import os
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..models import Window

COMMAND_TIMEOUT_SECONDS = 60


class FetchError(Exception):
    """Usage could not be read this time. A later attempt may succeed."""


class LoginRequired(FetchError):
    """The sign-in no longer works."""


@dataclass(frozen=True)
class Reading:
    windows: list[Window]
    renew_by: datetime | None = None
    refreshed_at: datetime | None = None


class Provider(ABC):
    """A service whose official CLI keeps its sign-in in a directory (`home`)."""

    id: str
    name: str
    command: str
    home_variable: str
    credentials_file: str

    @abstractmethod
    def fetch(self, home: Path) -> str:
        """Ask the CLI for usage, without running a model, and return what it prints.

        The output is stored as it is, so return it even if it is incomplete or
        not understood. The CLI may refresh the sign-in and rewrite its
        credentials file, even when this raises.
        """

    @abstractmethod
    def parse(self, output: str, credentials: str) -> Reading:
        """Find the usage in what `fetch` returned.

        `credentials` is what the CLI left in its credentials file.
        """

    @abstractmethod
    def login(self, home: Path) -> str:
        """Sign in interactively and return the content of the credentials file."""

    def forget(self, home: Path) -> None:
        """Remove what `login` may have saved outside `home`."""

    @abstractmethod
    def has_login(self, credentials: str) -> bool:
        """Whether the credentials can still be refreshed."""

    def executable(self, command: str | None = None) -> str:
        command = command or self.command
        path = shutil.which(command)
        if path is None:
            raise FetchError(f"the {command} command was not found")
        return path

    def environment(self, home: Path) -> dict[str, str]:
        """Our environment without our secrets or settings for another sign-in."""
        ours = (
            "USAGE_PAGES_",
            "ANTHROPIC_",
            "CLAUDE",
            "OPENAI_",
            "CODEX_",
            "GROK_",
            "XAI_",
            "CURSOR_",
            "GH_",
            "GITHUB_",
        )
        environment = {
            key: value for key, value in os.environ.items() if not key.startswith(ours)
        }
        environment[self.home_variable] = str(home)
        return environment
