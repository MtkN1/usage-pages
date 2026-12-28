"""Grok, through its official CLI, Grok Build.

There are two editions with separate sign-ins, and each reads only its own:

- 1.x, for a SuperGrok plan. It answers the `x.ai/billing` call of `grok agent stdio`.
- 2.x, "unified" with Cursor, for an X subscription. It has `grok usage --json`.
"""

from __future__ import annotations

import contextlib
import json
import re
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

from ..models import Window
from .base import (
    COMMAND_TIMEOUT_SECONDS,
    FetchError,
    LoginRequired,
    Provider,
    Reading,
)

UNIFIED_COMMAND = "grok-unified"
UNIFIED_LOGIN = "cursor::session"
LOGIN = "https://auth.x.ai::"
# An access token lasts about six hours.
REFRESH_BEFORE_SECONDS = 60 * 60
REFRESH_TIMEOUT_SECONDS = 20
WEEK_MINUTES = 7 * 24 * 60
REFUSED = re.compile(r"unauthori[sz]ed|authentication required", re.IGNORECASE)
SIGNED_OUT = re.compile(r"not signed in|sign in again|grok login", re.IGNORECASE)


class _Period(BaseModel):
    type: str
    start: AwareDatetime
    end: AwareDatetime


class _Config(BaseModel):
    period: _Period = Field(alias="currentPeriod")
    # The service leaves out a zero.
    used_percent: float = Field(default=0, alias="creditUsagePercent")


class _Billing(BaseModel):
    config: _Config


class _Usage(BaseModel):
    """What `grok usage --json` prints for a plan with a limit."""

    status: Literal["ok"]
    period: str
    used_percent: float = Field(alias="usedPercent")
    resets_at: AwareDatetime | None = Field(default=None, alias="resetsAt")


class Grok(Provider):
    id = "grok"
    name = "Grok"
    command = "grok"
    home_variable = "GROK_HOME"
    credentials_file = "auth.json"

    def fetch(self, home: Path) -> str:
        credentials = (home / self.credentials_file).read_text(encoding="utf-8")
        if UNIFIED_LOGIN in _logins(credentials):
            return self._fetch_unified(home)
        return self._fetch_billing(home, _expires_at(credentials))

    def _fetch_unified(self, home: Path) -> str:
        try:
            result = subprocess.run(
                [self.executable(UNIFIED_COMMAND), "usage", "--json"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=COMMAND_TIMEOUT_SECONDS,
                cwd=home,
                env=self.environment(home),
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            output = error.stdout or b""
        else:
            # It explains a failure on stderr only.
            output = result.stdout or result.stderr
        return output.decode(errors="backslashreplace")

    def _fetch_billing(self, home: Path, expires_at: datetime | None) -> str:
        """Ask for usage, and never stop the CLI while it refreshes the sign-in.

        It refreshes in the background and answers without waiting. Each refresh
        token works once, so stopping the CLI before it has saved the new one would
        end the sign-in. Hence we decide whether it refreshes at the start.
        """
        lifetime = (
            (expires_at - datetime.now(UTC)).total_seconds() if expires_at else None
        )
        refresh = lifetime is not None and lifetime < REFRESH_BEFORE_SECONDS
        early = max(int(lifetime or 0), 0) + 60 if refresh else 0
        file = home / self.credentials_file
        original = _read(file)
        output = ""
        with subprocess.Popen(
            [self.executable(), "agent", "--no-leader", "stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="backslashreplace",
            cwd=home,
            env=self.environment(home)
            | {"GROK_AUTH_EARLY_INVALIDATION_SECS": str(early)},
        ) as process:
            assert process.stdin and process.stdout
            timer = threading.Timer(COMMAND_TIMEOUT_SECONDS, process.kill)
            timer.start()

            def ask(request_id: int, method: str, params: dict[str, Any]) -> str:
                nonlocal output
                assert process.stdin and process.stdout
                request = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": params,
                }
                with contextlib.suppress(BrokenPipeError):
                    process.stdin.write(json.dumps(request) + "\n")
                    process.stdin.flush()
                for line in process.stdout:
                    output += line
                    if _parse(line).get("id") == request_id:
                        return line
                return ""

            def wait_for_refresh() -> bool:
                return _wait(
                    lambda: _read(file) != original,
                    until=lambda: process.poll() is not None,
                )

            try:
                ask(0, "initialize", {"protocolVersion": 1, "clientCapabilities": {}})
                if refresh:
                    wait_for_refresh()
                reply = ask(1, "_x.ai/billing", {})
                # A refused access token also makes the CLI refresh the sign-in.
                if (
                    "error" in _parse(reply)
                    and REFUSED.search(reply)
                    and _read(file) == original
                    and wait_for_refresh()
                ):
                    ask(2, "_x.ai/billing", {})
            finally:
                # The CLI exits by itself when stdin closes.
                with contextlib.suppress(BrokenPipeError):
                    process.stdin.close()
                output += process.stdout.read()
                process.wait()
                timer.cancel()
        return output

    def parse(self, output: str, credentials: str) -> Reading:
        logins = _logins(credentials)
        if not logins:
            raise LoginRequired("the Grok sign-in has ended")
        window = (
            _unified_window(output)
            if UNIFIED_LOGIN in logins
            else _billing_window(output)
        )
        return Reading(
            windows=[window] if window else [], refreshed_at=_refreshed_at(logins)
        )

    def login(self, home: Path) -> str:
        subprocess.run(
            [self.executable(), "login"], env=self.environment(home), check=True
        )
        file = home / self.credentials_file
        if not file.exists():
            raise LoginRequired("grok did not save a sign-in")
        return file.read_text(encoding="utf-8")

    def has_login(self, credentials: str) -> bool:
        return bool(_logins(credentials))

    def environment(self, home: Path) -> dict[str, str]:
        return super().environment(home) | {"GROK_DISABLE_AUTOUPDATER": "1"}


def _billing_window(output: str) -> Window:
    replies = [_parse(line) for line in output.split("\n")]
    reply = next((r for r in reversed(replies) if r.get("id") in (1, 2)), None)
    if reply is None:
        raise FetchError("grok stopped or timed out before reporting usage")
    if "error" in reply:
        # The message can quote the service, so it is not repeated in public logs.
        raise FetchError("grok could not fetch the usage limit")
    try:
        config = _Billing.model_validate(reply.get("result")).config
    except ValidationError as error:
        raise FetchError("grok returned the limit in an unknown format") from error
    period = config.period
    return Window(
        id=period.type.removeprefix("USAGE_PERIOD_TYPE_").lower(),
        duration_minutes=round((period.end - period.start).total_seconds() / 60),
        used_percent=config.used_percent,
        resets_at=period.end,
    )


def _unified_window(output: str) -> Window | None:
    if not output.strip():
        raise FetchError("grok stopped or timed out before reporting usage")
    report = _parse(output)
    if not report:
        if SIGNED_OUT.search(output):
            raise LoginRequired("the Grok sign-in was refused")
        raise FetchError("grok could not fetch the usage limit")
    if report.get("status") == "noBillingData":
        return None
    try:
        usage = _Usage.model_validate(report)
    except ValidationError as error:
        raise FetchError("grok returned the limit in an unknown format") from error
    return Window(
        id=usage.period,
        duration_minutes=WEEK_MINUTES if usage.period == "weekly" else None,
        used_percent=usage.used_percent,
        resets_at=usage.resets_at,
    )


def _read(file: Path) -> bytes:
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return b""


def _wait(done: Callable[[], bool], until: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + REFRESH_TIMEOUT_SECONDS
    while time.monotonic() < deadline and not until():
        if done():
            return True
        time.sleep(0.05)
    return done()


def _logins(credentials: str) -> dict[str, dict[str, Any]]:
    """The sign-ins with a subscription that can still be refreshed."""
    return {
        name: login
        for name, login in _parse(credentials).items()
        if (name == UNIFIED_LOGIN or name.startswith(LOGIN))
        and isinstance(login, dict)
        and login.get("refresh_token")
    }


def _expires_at(credentials: str) -> datetime | None:
    return next(
        (_time(login.get("expires_at")) for login in _logins(credentials).values()),
        None,
    )


def _refreshed_at(logins: dict[str, dict[str, Any]]) -> datetime | None:
    # The CLI replaces this date with every refresh.
    login = logins.get(UNIFIED_LOGIN) or next(iter(logins.values()))
    return _time(login.get("create_time"))


def _time(value: object) -> datetime | None:
    try:
        return TypeAdapter(AwareDatetime).validate_python(value)
    except ValidationError:
        return None


def _parse(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
