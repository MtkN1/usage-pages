import json
import subprocess
from datetime import UTC, datetime

import pytest

from usage_pages.providers import FetchError, LoginRequired
from usage_pages.providers import claude as module
from usage_pages.providers.claude import Claude

REPORT = {
    "type": "result",
    "credential_expires_at": "2027-01-25T15:00:00.000Z",
    "usage_report": {
        "session": {},
        "rate_limits": {
            "limits": [
                {
                    "kind": "session",
                    "group": "session",
                    "percent": 10,
                    "resets_at": "2026-12-26T19:00:00Z",
                    "severity": "normal",
                    "is_active": True,
                },
                {
                    "kind": "weekly_scoped",
                    "group": "weekly",
                    "percent": 20.5,
                    "resets_at": None,
                    "scope": {"model": {"display_name": "Opus"}, "surface": None},
                    "severity": "normal",
                    "is_active": False,
                },
            ]
        },
    },
}


@pytest.fixture
def home(tmp_path, claude_login):
    directory = tmp_path / "home"
    directory.mkdir()
    (directory / ".credentials.json").write_text(claude_login())
    return directory


def test_reads_every_limit(install_cli, home):
    install_cli(
        "claude",
        f"assert sys.argv[1:3] == ['-p', '/usage']\nprint({json.dumps(REPORT)!r})",
    )
    reading = Claude().read(home)
    session, scoped = reading.windows
    assert (session.id, session.duration_minutes, session.used_percent) == (
        "session",
        300,
        10,
    )
    assert (scoped.scope, scoped.duration_minutes, scoped.resets_at) == (
        "Opus",
        10080,
        None,
    )
    assert reading.renew_by == datetime(2027, 1, 22, 15, tzinfo=UTC)


def test_missing_limits_are_a_temporary_failure_while_signed_in(install_cli, home):
    install_cli("claude", "print(json.dumps({'usage_report': {'rate_limits': None}}))")
    with pytest.raises(FetchError) as caught:
        Claude().read(home)
    assert not isinstance(caught.value, LoginRequired)


@pytest.mark.parametrize("login", [{"expires_at": 1000}, {"refresh_token": ""}])
def test_refused_refresh_requires_a_new_login(install_cli, home, claude_login, login):
    (home / ".credentials.json").write_text(claude_login(**login))
    install_cli("claude", "print('{}')")
    with pytest.raises(LoginRequired):
        Claude().read(home)


def test_unknown_output(install_cli, home):
    install_cli("claude", "print('Something new')")
    with pytest.raises(FetchError, match="unknown format"):
        Claude().read(home)


def test_cli_does_not_see_our_secrets_or_other_logins(install_cli, home, monkeypatch):
    monkeypatch.setenv("USAGE_PAGES_KEY", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    install_cli(
        "claude",
        "assert 'secret' not in os.environ.values()\n"
        f"assert os.environ['CLAUDE_CONFIG_DIR'] == {str(home)!r}\n"
        f"print({json.dumps(REPORT)!r})",
    )
    assert Claude().read(home).windows


def test_login_returns_the_new_credentials(install_cli, tmp_path):
    install_cli(
        "claude",
        "assert sys.argv[1:] == ['auth', 'login', '--claudeai']\n"
        "pathlib.Path(os.environ['CLAUDE_CONFIG_DIR'], '.credentials.json').write_text('new')",
    )
    assert Claude().login(tmp_path) == "new"


def test_login_on_macos_moves_credentials_out_of_the_keychain(
    install_cli, tmp_path, monkeypatch
):
    install_cli("claude", "")
    calls = []
    run = subprocess.run

    def fake_run(command, **options):
        if command[0] != "/usr/bin/security":
            return run(command, **options)
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="from keychain\n")

    monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(module.subprocess, "run", fake_run)
    assert Claude().login(tmp_path) == "from keychain"
    assert [call[1] for call in calls] == [
        "find-generic-password",
        "delete-generic-password",
    ]
