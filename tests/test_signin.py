import base64
import os
import signal
import subprocess
import sys
import tempfile
import time

import pytest

from usage_pages import github, signin
from usage_pages.providers.codex import Codex
from usage_pages.signin import sign_in_directory


class RecordingProvider(Codex):
    def __init__(self):
        self.forgotten = []

    def forget(self, home):
        self.forgotten.append(home)


@pytest.fixture(autouse=True)
def temporary(tmp_path, monkeypatch):
    directory = tmp_path / "temporary"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    monkeypatch.setattr(signin.time, "sleep", lambda _: None)
    return directory


def test_everything_is_removed_after_an_error(temporary):
    provider = RecordingProvider()
    with pytest.raises(RuntimeError), sign_in_directory(provider) as home:
        (home / "auth.json").write_text("token")
        raise RuntimeError
    assert provider.forgotten == [home]
    assert list(temporary.iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals")
@pytest.mark.parametrize("number", ["SIGINT", "SIGTERM", "SIGHUP"])
def test_everything_is_removed_when_stopped(temporary, install_cli, number):
    install_cli(
        "codex",
        "import time\n"
        "pathlib.Path(os.environ['CODEX_HOME'], 'auth.json').write_text('token')\n"
        "print('ready', flush=True)\n"
        "time.sleep(30)",
    )
    content = base64.b64encode(github.WORKFLOW.encode()).decode()
    install_cli("gh", f"print(json.dumps({{'content': {content!r}, 'sha': 'abc'}}))")
    process = subprocess.Popen(
        [sys.executable, "-m", "usage_pages", "login", "codex", "kent/page"],
        env=os.environ | {"TMPDIR": str(temporary)},
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    assert process.stdout
    while process.stdout.readline() != "ready\n":
        assert process.poll() is None
    assert len(list(temporary.glob("*/auth.json"))) == 1
    os.killpg(process.pid, getattr(signal, number))
    assert process.wait(timeout=10) == 130
    assert list(temporary.iterdir()) == []


def test_locked_files_are_retried_then_reported(temporary, monkeypatch, capsys):
    remove = signin.shutil.rmtree
    failures = iter([True, True, False])
    monkeypatch.setattr(
        signin.shutil, "rmtree", lambda *a, **k: next(failures) or remove(*a, **k)
    )
    with sign_in_directory(Codex()):
        pass
    assert list(temporary.iterdir()) == []

    monkeypatch.setattr(signin.shutil, "rmtree", lambda *_, **__: None)
    with sign_in_directory(Codex()) as home:
        pass
    assert str(home) in capsys.readouterr().err


def test_abandoned_directories_are_removed(temporary):
    old, recent, other = (
        temporary / name
        for name in ("usage-pages-codex-1", "usage-pages-codex-2", "other")
    )
    for directory in (old, recent, other):
        directory.mkdir()
    two_hours_ago = time.time() - 2 * 60 * 60
    for directory in (old, other):
        os.utime(directory, (two_hours_ago, two_hours_ago))
    with sign_in_directory(Codex()):
        assert set(temporary.iterdir()) > {recent, other}
        assert not old.exists()
