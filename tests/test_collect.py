import json
from datetime import UTC, datetime, timedelta

import pytest
from memory import Memory

from usage_pages.collect import collect, record
from usage_pages.models import History, Login, ProviderUsage, Sample, Window
from usage_pages.providers import FetchError, LoginRequired, Reading
from usage_pages.providers.codex import Codex
from usage_pages.store import SavedLogin, Store, new_key

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
WINDOW = Window(id="primary", duration_minutes=300, used_percent=10, resets_at=None)
OK = ProviderUsage(
    id="codex",
    name="ChatGPT (Codex)",
    status="ok",
    fetched_at=NOW,
    login=Login(status="ok"),
    windows=[WINDOW],
)


class FakeProvider(Codex):
    """Codex, with the CLI replaced by a function that gets the credentials file."""

    def __init__(self, run):
        self.run = run

    def fetch(self, home):
        self.run(home / self.credentials_file)
        return "printed"

    def parse(self, output, credentials):
        assert output == "printed"
        return Reading(windows=[WINDOW])


@pytest.fixture
def store():
    return Store(Memory(), new_key())


def saved(credentials, age=0):
    return SavedLogin(issued_at=NOW - timedelta(days=age), credentials=credentials)


def test_not_set_up(store):
    assert collect(Codex(), store, None, None, NOW) is None


def test_refreshed_login_is_saved_and_used_next_time(store, codex_login):
    first, second = codex_login("first"), codex_login("second")
    seen = []

    def run(file):
        seen.append(file.read_text())
        file.write_text(second)

    for _ in range(2):
        assert collect(FakeProvider(run), store, saved(first), None, NOW) == OK
    assert seen == [first, second]


def test_new_registration_replaces_the_stored_login(store, codex_login):
    store.save_login("codex", saved(codex_login("old"), age=30))
    seen = []
    provider = FakeProvider(lambda file: seen.append(file.read_text()))
    collect(provider, store, saved(codex_login("new")), None, NOW)
    assert seen == [codex_login("new")]


def test_login_refreshed_before_a_failure_is_saved(store, codex_login):
    def run(file):
        file.write_text(codex_login("second"))
        raise FetchError("limits unavailable")

    usage = collect(FakeProvider(run), store, saved(codex_login("first")), OK, NOW)
    assert usage and (usage.status, usage.login.status) == ("error", "ok")
    assert usage.windows == [WINDOW]
    assert store.load_login("codex").credentials == codex_login("second")


def test_cleared_login_does_not_replace_the_last_good_one(store, codex_login):
    def run(file):
        file.write_text("{}")
        raise LoginRequired("ended")

    store.save_login("codex", saved(codex_login("good")))
    usage = collect(FakeProvider(run), store, None, None, NOW)
    assert usage and usage.login.status == "required"
    assert (usage.fetched_at, usage.windows) == (None, [])
    assert store.load_login("codex").credentials == codex_login("good")


def test_tokens_are_masked_in_actions(store, codex_login, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    refreshed = "second-token-0123456789"
    provider = FakeProvider(lambda file: file.write_text(codex_login(refreshed)))
    collect(provider, store, saved(codex_login()), None, NOW)
    lines = capsys.readouterr().out.splitlines()
    assert "::add-mask::refresh-token-0123456789" in lines
    assert f"::add-mask::{refreshed}" in lines


def test_output_is_kept_even_if_it_is_not_understood(store, codex_login):
    class Changed(FakeProvider):
        def parse(self, output, credentials):
            raise FetchError("unknown format")

    provider = Changed(lambda _: None)
    for minutes in (0, 15):
        usage = collect(
            provider,
            store,
            saved(codex_login()),
            None,
            NOW + timedelta(minutes=minutes),
        )
        assert usage and usage.status == "error"
    outputs = store.load_outputs("codex", NOW.date())
    assert [(o.at.minute, o.output) for o in outputs] == [
        (0, "printed"),
        (15, "printed"),
    ]


def test_history_from_before_stored_output_is_never_thinned():
    windows = [WINDOW]
    old = [
        Sample(provider="codex", at=NOW + timedelta(minutes=m), windows=windows)
        for m in (0, 15, 30)
    ]
    # What earlier versions saved has no `outputs_since`.
    history = History.model_validate_json(
        History(samples=old).model_dump_json(exclude={"outputs_since"})
    )
    for days in (1, 500, 1000):
        history = record(history, [OK], NOW + timedelta(days=days))
    assert history.samples[:3] == old
    assert len(history.samples) == 4
    assert history.outputs_since == NOW + timedelta(days=1)


def test_history_is_thinned_with_age():
    history = History()
    start = NOW - timedelta(days=500)
    for days in (0, 200, 499):
        for minutes in (0, 15, 30):
            at = start + timedelta(days=days, minutes=minutes)
            history = record(history, [OK], at)
    history = record(history, [OK.model_copy(update={"status": "error"})], NOW)
    ages = [(NOW - sample.at).days for sample in history.samples]
    assert ages == [300, 1, 0, 0]
    assert history.latest["codex"].status == "error"


def test_mask_ignores_short_values(store, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    login = json.dumps({"list": ["short"], "tokens": {"refresh_token": "short"}})
    collect(FakeProvider(lambda _: None), store, saved(login), None, NOW)
    assert "add-mask" not in capsys.readouterr().out
