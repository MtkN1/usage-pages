import json
import sys

import pytest


@pytest.fixture
def install_cli(tmp_path, monkeypatch):
    """Put a fake CLI, written in Python, first on PATH."""
    directory = tmp_path / "bin"
    directory.mkdir()
    monkeypatch.setenv("PATH", str(directory), prepend=":")

    def install(name, source):
        file = directory / name
        file.write_text(f"#!{sys.executable}\nimport json, os, pathlib, sys\n{source}")
        file.chmod(0o755)

    return install


@pytest.fixture
def codex_login():
    def make(refresh_token="refresh-token-0123456789"):
        return json.dumps(
            {
                "tokens": {"refresh_token": refresh_token},
                "last_refresh": "2026-12-20T03:00:00Z",
            }
        )

    return make


@pytest.fixture
def claude_login():
    def make(refresh_token="refresh-token-0123456789", expires_at=4_000_000_000_000):
        return json.dumps(
            {"claudeAiOauth": {"refreshToken": refresh_token, "expiresAt": expires_at}}
        )

    return make
