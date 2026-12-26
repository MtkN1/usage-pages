"""Assemble the static site: a dashboard plus the data it reads."""

from __future__ import annotations

import shutil
from importlib.resources import as_file, files
from pathlib import Path

from .models import History, Usage


def build(
    usage: Usage,
    output: Path,
    *,
    dashboard: Path | None = None,
    history: History | None = None,
) -> None:
    """Write the site. `history` is published only when given."""
    if dashboard is None:
        with as_file(files("usage_pages") / "dashboard") as standard:
            shutil.copytree(standard, output, dirs_exist_ok=True)
    else:
        shutil.copytree(dashboard, output, dirs_exist_ok=True)
    data = output / "data"
    data.mkdir(exist_ok=True)
    (data / "usage.json").write_text(usage.model_dump_json(indent=2), encoding="utf-8")
    if history is not None:
        content = history.model_dump_json(include={"schema_version", "samples"})
        (data / "history.json").write_text(content, encoding="utf-8")
