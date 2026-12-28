"""Assemble the static site: a dashboard plus the data it reads."""

from __future__ import annotations

import shutil
from datetime import timedelta
from importlib.resources import as_file, files
from pathlib import Path

from .models import Sample, Usage, UsageHistory

# Enough for a month in every time zone, and small enough for a phone.
PUBLISHED_HISTORY = timedelta(days=32)


def build(
    usage: Usage, samples: list[Sample], output: Path, *, dashboard: Path | None = None
) -> None:
    if dashboard is None:
        with as_file(files("usage_pages") / "dashboard") as standard:
            shutil.copytree(standard, output, dirs_exist_ok=True)
    else:
        shutil.copytree(dashboard, output, dirs_exist_ok=True)
    data = output / "data"
    data.mkdir(exist_ok=True)
    (data / "usage.json").write_text(usage.model_dump_json(indent=2), encoding="utf-8")
    oldest = usage.generated_at - PUBLISHED_HISTORY
    history = UsageHistory(samples=[s for s in samples if s.at >= oldest])
    (data / "history.json").write_text(history.model_dump_json(), encoding="utf-8")
