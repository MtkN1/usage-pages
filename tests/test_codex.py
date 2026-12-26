import pytest

from usage_pages.providers import FetchError, LoginRequired
from usage_pages.providers.codex import Codex

BUCKET = {
    "limitId": "codex",
    "limitName": None,
    "primary": {
        "usedPercent": 12,
        "windowDurationMins": 300,
        "resetsAt": 1_798_300_000,
    },
    "secondary": {"usedPercent": 34, "windowDurationMins": 10080, "resetsAt": None},
    "planType": "plus",
}


@pytest.fixture
def home(tmp_path, codex_login):
    directory = tmp_path / "home"
    directory.mkdir()
    (directory / "auth.json").write_text(codex_login())
    return directory


@pytest.fixture
def install_server(install_cli):
    def install(reply):
        install_cli(
            "codex",
            "assert sys.argv[1:] == ['app-server']\n"
            "for line in sys.stdin:\n"
            "    message = json.loads(line)\n"
            "    if message['method'] == 'initialize':\n"
            "        print(json.dumps({'id': 0, 'result': {}}), flush=True)\n"
            "        print(json.dumps({'method': 'configWarning'}), flush=True)\n"
            "    if message['method'] == 'account/rateLimits/read':\n"
            f"        print(json.dumps({{'id': message['id'], **{reply!r}}}), flush=True)\n",
        )

    return install


def test_reads_limits(install_server, home):
    install_server({"result": {"rateLimits": BUCKET, "rateLimitsByLimitId": None}})
    reading = Codex().read(home)
    assert [(w.id, w.used_percent, w.duration_minutes) for w in reading.windows] == [
        ("primary", 12, 300),
        ("secondary", 34, 10080),
    ]
    assert reading.renew_by is None
    assert reading.refreshed_at is not None


def test_names_additional_limits(install_server, home):
    extra = {**BUCKET, "limitName": "Spark", "secondary": None}
    limits = {
        "rateLimits": BUCKET,
        "rateLimitsByLimitId": {"codex": BUCKET, "spark": extra},
    }
    install_server({"result": limits})
    last = Codex().read(home).windows[-1]
    assert (last.id, last.scope) == ("spark_primary", "Spark")


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("codex account authentication required to read rate limits", LoginRequired),
        (
            "Your refresh token has expired. Please log out and sign in again.",
            LoginRequired,
        ),
        ("failed to fetch codex rate limits: 503", FetchError),
    ],
)
def test_errors(install_server, home, message, error):
    install_server({"error": {"code": -32600, "message": message}})
    with pytest.raises(FetchError) as caught:
        Codex().read(home)
    assert type(caught.value) is error
    assert message not in str(caught.value)


def test_unknown_limits(install_server, home):
    install_server({"result": {"rateLimits": {"primary": {"used": 1}}}})
    with pytest.raises(FetchError, match="unknown format"):
        Codex().read(home)


def test_server_that_stops(install_cli, home):
    install_cli("codex", "sys.stdin.readline()")
    with pytest.raises(FetchError):
        Codex().read(home)


def test_not_installed(monkeypatch, tmp_path, home):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(FetchError, match="not found"):
        Codex().read(home)


def test_login_keeps_credentials_in_a_file(install_cli, tmp_path):
    install_cli(
        "codex",
        "home = pathlib.Path(os.environ['CODEX_HOME'])\n"
        "assert 'file' in (home / 'config.toml').read_text()\n"
        "(home / 'auth.json').write_text('new')",
    )
    assert Codex().login(tmp_path) == "new"
