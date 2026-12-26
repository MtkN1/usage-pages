"""Claude, through `claude -p "/usage"`, which reports usage without using any."""

from __future__ import annotations

import getpass
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, ValidationError

from ..models import Window
from .base import (
    COMMAND_TIMEOUT_SECONDS,
    FetchError,
    LoginRequired,
    Provider,
    Reading,
)

# The CLI says a sign-in can end up to three days before the date it reports.
RENEWAL_MARGIN = timedelta(days=3)
KEYCHAIN_ITEM_NOT_FOUND = 44
DURATION_MINUTES = {"session": 5 * 60, "weekly": 7 * 24 * 60}


class _Named(BaseModel):
    display_name: str


class _Scope(BaseModel):
    model: _Named | None = None
    surface: _Named | None = None


class _Limit(BaseModel):
    kind: str
    group: str
    percent: float
    resets_at: AwareDatetime | None
    scope: _Scope | None = None


class _RateLimits(BaseModel):
    limits: list[_Limit] | None


class _Report(BaseModel):
    rate_limits: _RateLimits | None


class _Message(BaseModel):
    """The parts we use of the messages the CLI prints, one per line.

    The report comes with the answer and the date with the final result. Both are
    described in the types of `@anthropic-ai/claude-agent-sdk`.
    """

    usage_report: _Report | None = None
    credential_expires_at: AwareDatetime | None = None


class Claude(Provider):
    id = "claude"
    name = "Claude"
    command = "claude"
    home_variable = "CLAUDE_CONFIG_DIR"
    credentials_file = ".credentials.json"

    def read(self, home: Path) -> Reading:
        try:
            process = subprocess.run(
                [
                    self.executable(),
                    "-p",
                    "/usage",
                    "--output-format",
                    "stream-json",
                    "--verbose",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=COMMAND_TIMEOUT_SECONDS,
                cwd=home,
                env=self.environment(home) | {"DISABLE_AUTOUPDATER": "1"},
                check=False,
            )
            messages = [
                _Message.model_validate_json(line)
                for line in process.stdout.splitlines()
            ]
        except subprocess.TimeoutExpired as error:
            raise FetchError("claude did not answer in time") from error
        except ValidationError as error:
            raise FetchError("claude returned output in an unknown format") from error

        report = next((m.usage_report for m in messages if m.usage_report), None)
        if (
            report is None
            or report.rate_limits is None
            or report.rate_limits.limits is None
        ):
            if self._login_ended(home):
                raise LoginRequired("the Claude sign-in has ended")
            raise FetchError("claude could not fetch the usage limits")
        expires_at = next(
            (m.credential_expires_at for m in messages if m.credential_expires_at), None
        )
        return Reading(
            windows=[_window(limit) for limit in report.rate_limits.limits],
            renew_by=expires_at - RENEWAL_MARGIN if expires_at else None,
        )

    def login(self, home: Path) -> str:
        subprocess.run(
            [self.executable(), "auth", "login", "--claudeai"],
            env=self.environment(home),
            check=True,
        )
        file = home / self.credentials_file
        if file.exists():
            return file.read_text(encoding="utf-8")
        if sys.platform == "darwin":
            return _read_keychain(home)
        raise LoginRequired("claude did not save a sign-in")

    def forget(self, home: Path) -> None:
        if sys.platform != "darwin":
            return
        deleted = _security("delete-generic-password", home)
        if deleted.returncode not in (0, KEYCHAIN_ITEM_NOT_FOUND):
            print(
                "Could not remove the temporary Claude sign-in from the keychain. "
                f'Delete "{_keychain_service(home)}" in Keychain Access.',
                file=sys.stderr,
            )

    def has_login(self, credentials: str) -> bool:
        return bool(_oauth(credentials).get("refreshToken"))

    def _login_ended(self, home: Path) -> bool:
        """Whether the CLI was left without a usable access token.

        It refreshes an expired token before reading usage, so a token that is
        still expired afterwards means the refresh was refused.
        """
        try:
            oauth = _oauth((home / self.credentials_file).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return True
        if not oauth.get("refreshToken"):
            return True
        return oauth.get("expiresAt", 0) / 1000 <= datetime.now(UTC).timestamp()


def _window(limit: _Limit) -> Window:
    scope = (limit.scope.model or limit.scope.surface) if limit.scope else None
    return Window(
        id=limit.kind,
        scope=scope.display_name if scope else None,
        duration_minutes=DURATION_MINUTES.get(limit.group),
        used_percent=limit.percent,
        resets_at=limit.resets_at,
    )


def _oauth(credentials: str) -> dict[str, Any]:
    try:
        return json.loads(credentials).get("claudeAiOauth") or {}
    except (ValueError, AttributeError):
        return {}


def _read_keychain(home: Path) -> str:
    found = _security("find-generic-password", home, "-w")
    if found.returncode != 0:
        raise LoginRequired("the Claude sign-in was not found in the keychain")
    return found.stdout.strip()


def _security(
    command: str, home: Path, *options: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "/usr/bin/security",
            command,
            *("-a", getpass.getuser(), "-s", _keychain_service(home)),
            *options,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _keychain_service(home: Path) -> str:
    """Claude Code names its entry after a hash of its configuration directory."""
    digest = hashlib.sha256(str(home).encode()).hexdigest()[:8]
    return f"Claude Code-credentials-{digest}"
