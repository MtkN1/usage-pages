"""Read usage from each service and keep the sign-ins alive."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from .models import History, Login, ProviderUsage, Sample
from .providers import FetchError, LoginRequired, Provider
from .store import Output, SavedLogin, Store

FULL_DETAIL = timedelta(days=14)
LONGEST_KEPT = timedelta(days=400)


def collect(
    provider: Provider,
    store: Store,
    registered: SavedLogin | None,
    previous: ProviderUsage | None,
    now: datetime,
) -> ProviderUsage | None:
    """Return the usage of one service, or None if it was never set up.

    `registered` is the sign-in from the repository secret. The stored one is
    newer as long as both come from the same sign-in, because it was refreshed.
    """
    login = store.load_login(provider.id)
    if registered and (login is None or registered.issued_at > login.issued_at):
        login = registered
    if login is None:
        return None

    with tempfile.TemporaryDirectory() as temporary:
        home = Path(temporary).resolve()
        file = home / provider.credentials_file
        file.touch(mode=0o600)
        file.write_text(login.credentials, encoding="utf-8")
        _mask(login.credentials)
        try:
            try:
                output = provider.fetch(home)
            finally:
                _save_if_refreshed(provider, store, login, file)
            # Before parsing, so that output in a new format is not lost.
            store.add_output(provider.id, Output(at=now, output=output))
            reading = provider.parse(output, _read(file))
        except FetchError as error:
            print(f"{provider.name}: {error}", file=sys.stderr)
            return _failed(provider, previous, isinstance(error, LoginRequired))

    return ProviderUsage(
        id=provider.id,
        name=provider.name,
        status="ok",
        fetched_at=now,
        login=Login(
            status="ok", renew_by=reading.renew_by, refreshed_at=reading.refreshed_at
        ),
        windows=reading.windows,
    )


def record(history: History, providers: list[ProviderUsage], now: datetime) -> History:
    """Add the new readings, keeping one an hour once they are old.

    This is a summary for the page. The stored CLI output is never thinned.
    """
    outputs_since = history.outputs_since or now
    samples = history.samples + [
        Sample(provider=usage.id, at=now, windows=usage.windows)
        for usage in providers
        if usage.status == "ok"
    ]
    kept: list[Sample] = []
    hours: set[tuple[str, datetime]] = set()
    for sample in samples:
        if sample.at < outputs_since:
            kept.append(sample)
            continue
        age = now - sample.at
        if age > LONGEST_KEPT:
            continue
        if age > FULL_DETAIL:
            hour = (
                sample.provider,
                sample.at.replace(minute=0, second=0, microsecond=0),
            )
            if hour in hours:
                continue
            hours.add(hour)
        kept.append(sample)
    return History(
        latest={usage.id: usage for usage in providers},
        samples=kept,
        outputs_since=outputs_since,
    )


def _failed(
    provider: Provider, previous: ProviderUsage | None, login_required: bool
) -> ProviderUsage:
    if previous is None:
        previous = ProviderUsage(
            id=provider.id,
            name=provider.name,
            status="error",
            fetched_at=None,
            login=Login(status="ok"),
            windows=[],
        )
    login = previous.login.model_copy(
        update={"status": "required" if login_required else "ok"}
    )
    return previous.model_copy(update={"status": "error", "login": login})


def _save_if_refreshed(
    provider: Provider, store: Store, login: SavedLogin, file: Path
) -> None:
    current = _read(file)
    # A CLI may clear its file when a refresh is refused. Keep the last good one.
    if current != login.credentials and provider.has_login(current):
        _mask(current)
        store.save_login(provider.id, login.model_copy(update={"credentials": current}))


def _read(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _mask(credentials: str) -> None:
    """Have GitHub Actions hide every token, should one ever reach the log."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return

    def strings(value: object) -> list[str]:
        if isinstance(value, dict):
            return [text for item in value.values() for text in strings(item)]
        if isinstance(value, list):
            return [text for item in value for text in strings(item)]
        return [value] if isinstance(value, str) and len(value) >= 20 else []

    for text in strings(json.loads(credentials)):
        print(f"::add-mask::{text}", flush=True)
