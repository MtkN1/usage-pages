"""A temporary home for a CLI's sign-in that leaves nothing behind."""

from __future__ import annotations

import shutil
import signal
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from .providers import Provider

# Sent when the terminal closes or the process is asked to stop. Not every system
# has all of them.
STOP_SIGNALS = [
    getattr(signal, name)
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK")
    if hasattr(signal, name)
]
DELETE_ATTEMPTS = 6
ABANDONED_AFTER_SECONDS = 60 * 60


@contextmanager
def sign_in_directory(provider: Provider) -> Generator[Path]:
    prefix = f"usage-pages-{provider.id}-"
    _discard_abandoned(provider, prefix)
    home = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    previous = {number: signal.signal(number, _stop) for number in STOP_SIGNALS}
    try:
        yield home
    finally:
        for number in STOP_SIGNALS:
            signal.signal(number, signal.SIG_IGN)
        _discard(provider, home)
        for number, handler in previous.items():
            signal.signal(number, handler)


def _stop(*_: object) -> None:
    raise KeyboardInterrupt


def _discard(provider: Provider, home: Path) -> None:
    provider.forget(home)
    # Windows refuses to delete files that a process of the CLI still has open.
    for attempt in range(DELETE_ATTEMPTS):
        if attempt:
            time.sleep(0.5)
        shutil.rmtree(home, ignore_errors=True)
        if not home.exists():
            return
    print(
        f"Could not delete a temporary sign-in. Delete this folder: {home}",
        file=sys.stderr,
    )


def _discard_abandoned(provider: Provider, prefix: str) -> None:
    """Clean up after an earlier run that was killed before it could."""
    for home in Path(tempfile.gettempdir()).resolve().glob(f"{prefix}*"):
        try:
            age = time.time() - home.stat().st_mtime
        except OSError:
            continue
        if age > ABANDONED_AFTER_SECONDS:
            _discard(provider, home)
