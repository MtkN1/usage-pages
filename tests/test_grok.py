import json
from datetime import UTC, datetime, timedelta

import pytest

from usage_pages.providers import FetchError, LoginRequired
from usage_pages.providers import grok as module
from usage_pages.providers.grok import Grok

BILLING = {
    "config": {
        "creditUsagePercent": 37.5,
        "currentPeriod": {
            "type": "USAGE_PERIOD_TYPE_WEEKLY",
            "start": "2026-12-25T00:00:00Z",
            "end": "2027-01-01T00:00:00Z",
        },
    }
}
USAGE = {
    "status": "ok",
    "plan": "Super",
    "period": "weekly",
    "usedPercent": 12,
    "resetsAt": "2027-01-01T00:00:00Z",
    "partialFailure": False,
}
REFUSED = {"error": {"code": -32603, "data": "Billing service error: unauthorized"}}


def login(scope="https://auth.x.ai::client", hours=6.0, refresh_token="old-token"):
    expires_at = datetime.now(UTC) + timedelta(hours=hours)
    return json.dumps(
        {
            scope: {
                "key": "access-token",
                "refresh_token": refresh_token,
                "expires_at": expires_at.isoformat(),
                "create_time": "2026-12-28T03:00:00Z",
            }
        }
    )


UNIFIED = login("cursor::session")


def read(home):
    grok = Grok()
    return grok.parse(grok.fetch(home), (home / "auth.json").read_text())


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "REFRESH_TIMEOUT_SECONDS", 3)
    directory = tmp_path / "home"
    directory.mkdir()
    (directory / "auth.json").write_text(login())
    return directory


@pytest.fixture
def install_agent(install_cli):
    """An agent that refreshes like Grok Build 1.0.116: in the background, unsaved
    if it is stopped, and without making the requests wait."""

    def install(replies, refreshed=None):
        install_cli(
            "grok",
            "import threading, time\n"
            "assert sys.argv[1:] == ['agent', '--no-leader', 'stdio']\n"
            "file = pathlib.Path(os.environ['GROK_HOME'], 'auth.json')\n"
            f"replies, refreshed = {replies!r}, {refreshed!r}\n"
            "def refresh():\n"
            "    time.sleep(0.3)\n"
            "    if refreshed is not None: file.write_text(refreshed)\n"
            "def start():\n"
            "    threading.Thread(target=refresh, daemon=True).start()\n"
            "if int(os.environ['GROK_AUTH_EARLY_INVALIDATION_SECS']): start()\n"
            "for line in sys.stdin:\n"
            "    message = json.loads(line)\n"
            "    reply = {'result': {}}\n"
            "    if message['method'] == '_x.ai/billing':\n"
            "        print(json.dumps({'method': '_x.ai/notice'}), flush=True)\n"
            "        reply = replies.pop(0)\n"
            "        if 'unauthorized' in str(reply): start()\n"
            "    print(json.dumps({'id': message['id'], **reply}), flush=True)\n",
        )

    return install


def test_reads_the_limit(install_agent, home):
    install_agent([{"result": BILLING}])
    reading = read(home)
    (window,) = reading.windows
    assert (window.id, window.duration_minutes, window.used_percent) == (
        "weekly",
        10080,
        37.5,
    )
    assert window.resets_at == datetime(2027, 1, 1, tzinfo=UTC)
    assert reading.refreshed_at == datetime(2026, 12, 28, 3, tzinfo=UTC)
    assert reading.renew_by is None


def test_nothing_used_yet(install_agent, home):
    period = BILLING["config"]["currentPeriod"]
    install_agent([{"result": {"config": {"currentPeriod": period}}}])
    assert read(home).windows[0].used_percent == 0


@pytest.mark.parametrize("hours", [0.5, -1])
def test_waits_until_a_refreshed_login_is_saved(install_agent, home, hours):
    (home / "auth.json").write_text(login(hours=hours))
    new = login(refresh_token="new-token")
    install_agent([{"result": BILLING}], refreshed=new)
    assert read(home).windows
    assert (home / "auth.json").read_text() == new


def test_refused_access_token_is_refreshed(install_agent, home):
    new = login(refresh_token="new-token")
    install_agent([REFUSED, {"result": BILLING}], refreshed=new)
    assert read(home).windows
    assert (home / "auth.json").read_text() == new


def test_refused_refresh_requires_a_new_login(install_agent, home):
    (home / "auth.json").write_text(login(hours=-1))
    error = {"error": {"message": "Authentication required"}}
    install_agent([error], refreshed="{}")
    with pytest.raises(LoginRequired):
        read(home)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        ({"error": {"message": "secret detail: 503"}}, "could not fetch"),
        ({"result": {"config": None}}, "unknown format"),
    ],
)
def test_temporary_errors(install_agent, home, reply, message):
    install_agent([reply])
    with pytest.raises(FetchError, match=message) as caught:
        read(home)
    assert not isinstance(caught.value, LoginRequired)
    assert "secret" not in str(caught.value)


def test_agent_that_stops(install_cli, home):
    install_cli("grok", "print('Not JSON')")
    with pytest.raises(FetchError, match="stopped"):
        read(home)


def test_agent_that_hangs(install_cli, home, monkeypatch):
    monkeypatch.setattr(module, "COMMAND_TIMEOUT_SECONDS", 1)
    install_cli("grok", "import time\nprint('{}', flush=True)\ntime.sleep(30)")
    assert Grok().fetch(home) == "{}\n"


@pytest.fixture
def unified_home(home):
    (home / "auth.json").write_text(UNIFIED)
    return home


def test_unified_login_uses_the_unified_cli(install_cli, unified_home):
    install_cli(
        "grok-unified",
        f"assert sys.argv[1:] == ['usage', '--json']\nprint({json.dumps(USAGE)!r})",
    )
    reading = read(unified_home)
    (window,) = reading.windows
    assert (window.id, window.duration_minutes, window.used_percent) == (
        "weekly",
        10080,
        12,
    )
    assert window.resets_at == datetime(2027, 1, 1, tzinfo=UTC)
    assert reading.refreshed_at is not None


@pytest.mark.parametrize(
    ("source", "error", "message"),
    [
        ("sys.exit('Error: Not signed in.')", LoginRequired, "refused"),
        ("sys.exit('Error: timed out')", FetchError, "could not fetch"),
        ('print(\'{"status": "new"}\')', FetchError, "unknown format"),
        ("", FetchError, "stopped"),
    ],
)
def test_unified_errors(install_cli, unified_home, source, error, message):
    install_cli("grok-unified", source)
    with pytest.raises(FetchError, match=message) as caught:
        read(unified_home)
    assert type(caught.value) is error


def test_unified_plan_without_a_limit(install_cli, unified_home):
    install_cli("grok-unified", 'print(\'{"status": "noBillingData"}\')')
    assert read(unified_home).windows == []


def test_unified_timeout(install_cli, unified_home, monkeypatch):
    monkeypatch.setattr(module, "COMMAND_TIMEOUT_SECONDS", 1)
    install_cli("grok-unified", "import time\ntime.sleep(30)")
    with pytest.raises(FetchError, match="timed out"):
        read(unified_home)


def test_login(install_cli, tmp_path, monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "secret")
    monkeypatch.setenv("GROK_AUTH_PATH", "/elsewhere")
    install_cli(
        "grok",
        "assert sys.argv[1:] == ['login']\n"
        "assert not {'XAI_API_KEY', 'GROK_AUTH_PATH'} & set(os.environ)\n"
        "pathlib.Path(os.environ['GROK_HOME'], 'auth.json').write_text('new')",
    )
    assert Grok().login(tmp_path) == "new"
    install_cli("grok", "")
    (tmp_path / "auth.json").unlink()
    with pytest.raises(LoginRequired):
        Grok().login(tmp_path)


@pytest.mark.parametrize(
    ("credentials", "expected"),
    [
        (login(), True),
        (UNIFIED, True),
        (login(refresh_token=""), False),
        ('{"xai::api_key": {"key": "x", "refresh_token": "x"}}', False),
        ("", False),
    ],
)
def test_has_login(credentials, expected):
    assert Grok().has_login(credentials) is expected
