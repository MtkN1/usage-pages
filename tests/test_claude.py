import subprocess
from datetime import UTC, datetime

import pytest

from usage_pages.providers import FetchError, LoginRequired
from usage_pages.providers import claude as module
from usage_pages.providers.claude import Claude

LIMITS = [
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


def read(home):
    claude = Claude()
    return claude.parse(claude.fetch(home), (home / ".credentials.json").read_text())


def print_messages(rate_limits):
    """Source for a CLI that answers the way Claude Code 2.1.358 does."""
    messages = [
        {"type": "control_response", "response": {"subtype": "success"}},
        {"type": "system", "subtype": "init"},
        {
            "type": "assistant",
            "usage_report": {"session": {}, "rate_limits": rate_limits},
        },
        {"type": "result", "credential_expires_at": "2027-01-25T15:00:00.000Z"},
    ]
    return f"for message in {messages!r}:\n    print(json.dumps(message))\n"


@pytest.fixture
def home(tmp_path, claude_login):
    directory = tmp_path / "home"
    directory.mkdir()
    (directory / ".credentials.json").write_text(claude_login())
    return directory


def test_reads_every_limit(install_cli, home):
    install_cli(
        "claude",
        "assert sys.argv[1:] == "
        "['-p', '--input-format', 'stream-json', "
        "'--output-format', 'stream-json', '--verbose']\n"
        "usage, prompt = map(json.loads, sys.stdin)\n"
        "assert usage['request']['subtype'] == 'get_usage'\n"
        "assert prompt['message']['content'] == '/usage'\n"
        + print_messages({"limits": LIMITS}),
    )
    reading = read(home)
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
    install_cli("claude", print_messages(None))
    with pytest.raises(FetchError) as caught:
        read(home)
    assert not isinstance(caught.value, LoginRequired)


@pytest.mark.parametrize("login", [{"expires_at": 1000}, {"refresh_token": ""}])
def test_refused_refresh_requires_a_new_login(install_cli, home, claude_login, login):
    (home / ".credentials.json").write_text(claude_login(**login))
    install_cli("claude", print_messages(None))
    with pytest.raises(LoginRequired):
        read(home)


def test_timeout_does_not_ask_for_a_new_login(
    install_cli, home, claude_login, monkeypatch
):
    monkeypatch.setattr(module, "COMMAND_TIMEOUT_SECONDS", 1)
    (home / ".credentials.json").write_text(claude_login(expires_at=1000))
    line = '{"type": "system"}'
    install_cli("claude", f"import time\nprint({line!r}, flush=True)\ntime.sleep(30)")
    assert Claude().fetch(home) == line + "\n"
    with pytest.raises(FetchError, match="timed out") as caught:
        read(home)
    assert not isinstance(caught.value, LoginRequired)


def test_output_is_returned_as_printed(install_cli, home):
    install_cli("claude", "sys.stdout.buffer.write('é \\u2028'.encode() + b'\\xff\\n')")
    assert Claude().fetch(home) == "é \u2028\\xff\n"


def test_unknown_output(install_cli, home):
    install_cli("claude", "print('Something new')")
    with pytest.raises(FetchError, match="unknown format"):
        read(home)


def test_cli_does_not_see_our_secrets_or_other_logins(install_cli, home, monkeypatch):
    monkeypatch.setenv("USAGE_PAGES_KEY", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    install_cli(
        "claude",
        "assert 'secret' not in os.environ.values()\n"
        f"assert os.environ['CLAUDE_CONFIG_DIR'] == {str(home)!r}\n"
        + print_messages({"limits": LIMITS}),
    )
    assert read(home).windows


def test_login_returns_the_new_credentials(install_cli, tmp_path):
    install_cli(
        "claude",
        "assert sys.argv[1:] == ['auth', 'login', '--claudeai']\n"
        "pathlib.Path(os.environ['CLAUDE_CONFIG_DIR'], '.credentials.json').write_text('new')",
    )
    assert Claude().login(tmp_path) == "new"


@pytest.fixture
def keychain(monkeypatch):
    """A macOS keychain that answers with the given exit codes."""
    calls = []
    codes = {"find-generic-password": 0, "delete-generic-password": 0}
    run = subprocess.run

    def fake_run(command, **options):
        if command[0] != "/usr/bin/security":
            return run(command, **options)
        calls.append(command)
        return subprocess.CompletedProcess(
            command, codes[command[1]], stdout="from keychain\n"
        )

    monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(module.subprocess, "run", fake_run)
    return calls, codes


def test_login_on_macos_uses_the_keychain(install_cli, tmp_path, keychain):
    install_cli("claude", "")
    calls, codes = keychain
    assert Claude().login(tmp_path) == "from keychain"
    Claude().forget(tmp_path)
    find, delete = calls
    assert find[2:6] == delete[2:6]
    codes["find-generic-password"] = 44
    with pytest.raises(LoginRequired):
        Claude().login(tmp_path)


@pytest.mark.parametrize(("code", "warns"), [(0, False), (44, False), (1, True)])
def test_keychain_entry_that_cannot_be_removed(tmp_path, keychain, capsys, code, warns):
    keychain[1]["delete-generic-password"] = code
    Claude().forget(tmp_path)
    assert ("Keychain Access" in capsys.readouterr().err) == warns
