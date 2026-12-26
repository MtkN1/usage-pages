"""ChatGPT (Codex), through the `account/rateLimits/read` call of `codex app-server`."""

from __future__ import annotations

import json
import re
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

from ..models import Window
from .base import (
    COMMAND_TIMEOUT_SECONDS,
    FetchError,
    LoginRequired,
    Provider,
    Reading,
)

REQUEST_ID = 1
MAIN_LIMIT = "codex"
LOGIN_ENDED = re.compile(
    r"authentication required|sign in again|refresh token|unauthorized|\b401\b",
    re.IGNORECASE,
)


class _Window(BaseModel):
    used_percent: float = Field(alias="usedPercent")
    duration_minutes: int | None = Field(alias="windowDurationMins")
    resets_at: int | None = Field(alias="resetsAt")


class _Bucket(BaseModel):
    limit_name: str | None = Field(default=None, alias="limitName")
    primary: _Window | None = None
    secondary: _Window | None = None


class _RateLimits(BaseModel):
    main: _Bucket = Field(alias="rateLimits")
    by_id: dict[str, _Bucket] | None = Field(default=None, alias="rateLimitsByLimitId")


class Codex(Provider):
    id = "codex"
    name = "ChatGPT (Codex)"
    command = "codex"
    home_variable = "CODEX_HOME"
    credentials_file = "auth.json"

    def read(self, home: Path) -> Reading:
        try:
            limits = _RateLimits.model_validate(self._request_rate_limits(home))
        except ValidationError as error:
            raise FetchError("codex returned limits in an unknown format") from error
        windows = [
            Window(
                id=slot if limit_id == MAIN_LIMIT else f"{limit_id}_{slot}",
                scope=None if limit_id == MAIN_LIMIT else bucket.limit_name or limit_id,
                duration_minutes=window.duration_minutes,
                used_percent=window.used_percent,
                resets_at=(
                    datetime.fromtimestamp(window.resets_at, UTC)
                    if window.resets_at is not None
                    else None
                ),
            )
            for limit_id, bucket in (limits.by_id or {MAIN_LIMIT: limits.main}).items()
            for slot, window in (
                ("primary", bucket.primary),
                ("secondary", bucket.secondary),
            )
            if window is not None
        ]
        credentials = (home / self.credentials_file).read_text(encoding="utf-8")
        return Reading(windows=windows, refreshed_at=_last_refresh(credentials))

    def login(self, home: Path) -> str:
        # Keep the sign-in in a file even where Codex would prefer a keychain.
        (home / "config.toml").write_text(
            'cli_auth_credentials_store = "file"\n', encoding="utf-8"
        )
        subprocess.run(
            [self.executable(), "login"], env=self.environment(home), check=True
        )
        return (home / self.credentials_file).read_text(encoding="utf-8")

    def has_login(self, credentials: str) -> bool:
        return bool((_parse(credentials).get("tokens") or {}).get("refresh_token"))

    def _request_rate_limits(self, home: Path) -> dict[str, Any]:
        messages = [
            {
                "method": "initialize",
                "id": 0,
                "params": {"clientInfo": {"name": "usage_pages", "version": "0.1.0"}},
            },
            {"method": "initialized", "params": {}},
            {"method": "account/rateLimits/read", "id": REQUEST_ID},
        ]
        with subprocess.Popen(
            [self.executable(), "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            cwd=home,
            env=self.environment(home),
        ) as process:
            assert process.stdin and process.stdout
            timer = threading.Timer(COMMAND_TIMEOUT_SECONDS, process.kill)
            timer.start()
            try:
                # The server exits when stdin closes, so keep it open for the reply.
                process.stdin.writelines(
                    json.dumps(message) + "\n" for message in messages
                )
                process.stdin.flush()
                for line in process.stdout:
                    reply = json.loads(line)
                    if reply.get("id") != REQUEST_ID:
                        continue
                    if "error" in reply:
                        raise _error(str(reply["error"].get("message")))
                    return reply["result"]
            except (OSError, ValueError) as error:
                raise FetchError(
                    "codex returned output in an unknown format"
                ) from error
            finally:
                timer.cancel()
                process.terminate()
        raise FetchError("codex stopped or timed out before reporting usage")


def _error(message: str) -> FetchError:
    # The message can quote a server response, so it is not repeated in public logs.
    if LOGIN_ENDED.search(message):
        return LoginRequired("the Codex sign-in was refused")
    return FetchError("codex could not fetch the usage limits")


def _parse(credentials: str) -> dict[str, Any]:
    try:
        data = json.loads(credentials)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _last_refresh(credentials: str) -> datetime | None:
    try:
        return TypeAdapter(AwareDatetime).validate_python(
            _parse(credentials).get("last_refresh")
        )
    except ValidationError:
        return None
