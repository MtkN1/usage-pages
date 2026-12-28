"""The commands from end to end, with fake versions of the CLIs they call."""

import base64
import json

import pytest
from memory import Memory

from usage_pages import cli, github
from usage_pages.providers import PROVIDERS
from usage_pages.store import SavedLogin, new_key


class FakeRegistry(Memory):
    def log_in(self, username, password):
        assert (username, password) == ("kent", "github-token")


@pytest.fixture
def gh(install_cli, tmp_path, monkeypatch):
    """A GitHub CLI that logs its calls and knows which paths exist."""
    log = tmp_path / "gh.jsonl"
    monkeypatch.setattr(github.time, "sleep", lambda _: None)

    def install(existing):
        install_cli(
            "gh",
            f"existing = {existing!r}\n"
            "arguments = sys.argv[1:]\n"
            "body = sys.stdin.read() if '--input' in arguments or 'set' in arguments else None\n"
            f"with open({str(log)!r}, 'a') as file:\n"
            "    file.write(json.dumps([arguments, body]) + '\\n')\n"
            "if arguments[0] == 'api' and '--method' not in arguments:\n"
            "    if arguments[1] not in existing:\n"
            "        sys.exit('gh: Not Found (HTTP 404)')\n"
            "    print(json.dumps(existing[arguments[1]]))\n",
        )
        return lambda: [json.loads(line) for line in log.read_text().splitlines()]

    return install


@pytest.fixture
def signed_in_codex(install_cli, codex_login):
    install_cli(
        "codex",
        "home = pathlib.Path(os.environ['CODEX_HOME'])\n"
        f"(home / 'auth.json').write_text({codex_login()!r})",
    )


REPOSITORY = {
    "repos/kent/page": {"visibility": "public", "default_branch": "main"},
    "repos/kent/page/actions/secrets?per_page=100": {"secrets": []},
    "repos/kent/page/actions/workflows/usage-pages.yml": {},
    "repos/kent/page/pages": {"html_url": "https://kent.github.io/page/"},
}


def test_init(gh, signed_in_codex, codex_login, capsys):
    calls = gh(REPOSITORY)
    assert cli.main(["init", "kent/page", "--services", "codex", "--ref", "v1"]) == 0
    output = capsys.readouterr().out
    assert "https://kent.github.io/page/" in output
    assert codex_login() not in output

    secrets = {call[2]: body for call, body in calls() if call[:2] == ["secret", "set"]}
    assert set(secrets) == {"USAGE_PAGES_KEY", "USAGE_PAGES_CODEX"}
    login = SavedLogin.model_validate_json(secrets["USAGE_PAGES_CODEX"])
    assert login.credentials == codex_login()
    bodies = {call[3]: json.loads(body) for call, body in calls() if "--input" in call}
    assert bodies["repos/kent/page/environments/usage-pages-interval"] == {
        "wait_timer": 5
    }
    assert bodies["repos/kent/page/pages"] == {"build_type": "workflow"}
    assert (
        "content"
        in bodies["repos/kent/page/contents/.github/workflows/usage-pages.yml"]
    )
    assert "repos/kent/page/actions/workflows/usage-pages.yml/dispatches" in bodies


def test_init_again_keeps_the_key(gh, signed_in_codex):
    secrets = {"secrets": [{"name": "USAGE_PAGES_KEY"}]}
    calls = gh(REPOSITORY | {"repos/kent/page/actions/secrets?per_page=100": secrets})
    assert cli.main(["init", "kent/page", "--services", "codex"]) == 0
    assert not any("USAGE_PAGES_KEY" in call for call, _ in calls())


WORKFLOW_FILE = "repos/kent/page/contents/.github/workflows/usage-pages.yml"


def workflow_file(text):
    content = base64.encodebytes(text.encode()).decode()
    return {WORKFLOW_FILE: {"content": content, "sha": "abc"}}


def test_adding_a_service_updates_an_older_workflow(gh, signed_in_codex):
    new = github.WORKFLOW.format(ref="v1")
    line = "      USAGE_PAGES_CODEX: ${{ secrets.USAGE_PAGES_CODEX }}\n"
    old = new.replace(line, "") + "# my comment\n"
    calls = gh(REPOSITORY | workflow_file(old))
    assert cli.main(["login", "codex", "kent/page"]) == 0
    order = [call for call, _ in calls()]
    (put,) = [json.loads(body) for call, body in calls() if WORKFLOW_FILE in call[3:]]
    assert put["sha"] == "abc"
    assert base64.b64decode(put["content"]).decode() == new + "# my comment\n"
    assert [call[2] for call in order if call[:2] == ["secret", "set"]] == [
        "USAGE_PAGES_CODEX"
    ]


def test_login_leaves_a_current_workflow_alone(gh, signed_in_codex):
    calls = gh(REPOSITORY | workflow_file(github.WORKFLOW.format(ref="main")))
    assert cli.main(["login", "codex", "kent/page"]) == 0
    assert not any(WORKFLOW_FILE in call[3:] for call, _ in calls())


def test_workflow_that_cannot_be_updated(gh, capsys):
    gh(REPOSITORY | workflow_file("on: push\n"))
    assert cli.main(["login", "codex", "kent/page"]) == 1
    assert "USAGE_PAGES_CODEX" in capsys.readouterr().err


def test_login_needs_a_repository_that_is_set_up(gh, capsys):
    gh(REPOSITORY)
    assert cli.main(["login", "codex", "kent/page"]) == 1
    assert "init" in capsys.readouterr().err


def test_init_sets_up_the_installed_services(gh, signed_in_codex, monkeypatch, capsys):
    calls = gh(REPOSITORY)
    which = cli.shutil.which
    monkeypatch.setattr(
        cli.shutil, "which", lambda c: which(c) if c in ("codex", "gh") else None
    )
    assert cli.main(["init", "kent/page"]) == 0
    secrets = {call[2] for call, _ in calls() if call[:2] == ["secret", "set"]}
    assert secrets == {"USAGE_PAGES_KEY", "USAGE_PAGES_CODEX"}
    monkeypatch.setattr(cli.shutil, "which", lambda _: None)
    assert cli.main(["init", "kent/page"]) == 1
    assert "install the CLI" in capsys.readouterr().err


def test_init_refuses_a_private_repository(gh, capsys):
    gh({"repos/kent/page": {"visibility": "private"}})
    assert cli.main(["init", "kent/page", "--services", "codex"]) == 1
    assert "must be public" in capsys.readouterr().err


def test_login_refuses_an_api_key(gh, install_cli, capsys):
    install_cli(
        "codex",
        "pathlib.Path(os.environ['CODEX_HOME'], 'auth.json').write_text('{\"OPENAI_API_KEY\": \"x\"}')",
    )
    gh(REPOSITORY | workflow_file(github.WORKFLOW))
    assert cli.main(["login", "codex", "kent/page"]) == 1
    assert "subscription" in capsys.readouterr().err


def test_cancelled_login(gh, install_cli, capsys):
    install_cli("codex", "sys.exit(1)")
    gh(REPOSITORY | workflow_file(github.WORKFLOW))
    assert cli.main(["login", "codex", "kent/page"]) == 1
    assert "codex did not finish" in capsys.readouterr().err


def test_workflow_passes_every_secret():
    workflow = github.WORKFLOW.format(ref="main")
    for name in ("KEY", *(provider.upper() for provider in PROVIDERS)):
        name = f"USAGE_PAGES_{name}"
        assert f"{name}: ${{{{ secrets.{name} }}}}" in workflow


def test_update(install_cli, claude_login, tmp_path, monkeypatch):
    install_cli(
        "claude",
        "limit = {'kind': 'session', 'group': 'session', 'percent': 5, 'resets_at': None}\n"
        "print(json.dumps({'type': 'assistant', 'usage_report': {'rate_limits': {'limits': [limit]}}}))",
    )
    blobs = FakeRegistry()
    monkeypatch.setattr(cli, "Registry", lambda *_, **__: blobs)
    login = SavedLogin(issued_at="2026-12-26T00:00:00Z", credentials=claude_login())
    for name, value in {
        "GITHUB_REPOSITORY": "Kent/page",
        "GITHUB_ACTOR": "kent",
        "GITHUB_TOKEN": "github-token",
        "USAGE_PAGES_KEY": new_key(),
        "USAGE_PAGES_CLAUDE": login.model_dump_json(),
        "USAGE_PAGES_CODEX": "",
    }.items():
        monkeypatch.setenv(name, value)

    dashboard, output = tmp_path / "dashboard", tmp_path / "out"
    dashboard.mkdir()
    arguments = ["--output", str(output), "--dashboard", str(dashboard)]
    assert cli.main(["update", *arguments]) == 0
    usage = json.loads((output / "data/usage.json").read_text())
    assert [provider["id"] for provider in usage["providers"]] == ["claude"]
    assert usage["providers"][0]["windows"][0]["used_percent"] == 5
    assert "history" in blobs.content
    assert any(tag.startswith("output-claude-") for tag in blobs.content)


def test_interval_has_a_minimum():
    with pytest.raises(SystemExit):
        cli.main(["init", "kent/page", "--interval", "1"])
