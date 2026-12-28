import base64
import hashlib
from datetime import UTC, date, datetime, timedelta, timezone

import httpx2
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from memory import Memory

from usage_pages import store as module
from usage_pages.models import History
from usage_pages.oci import Registry
from usage_pages.store import Output, SavedLogin, Store, StoreError, new_key

LOGIN = SavedLogin(issued_at=datetime(2026, 12, 26, tzinfo=UTC), credentials="token")


class FakeRegistry:
    """The parts of the OCI distribution API that GHCR and the client share."""

    def __init__(self):
        self.blobs = {}
        self.manifests = {}

    def __call__(self, request):
        path = request.url.path
        if path == "/token":
            assert request.url.params["scope"] == "repository:kent/page:pull,push"
            return httpx2.Response(200, json={"token": "registry-token"})
        assert request.headers["Authorization"] == "Bearer registry-token"
        name = path.rsplit("/", 1)[-1]
        if request.method == "POST":
            return httpx2.Response(202, headers={"Location": "/upload/1?state=x"})
        if path == "/upload/1":
            assert request.url.params["state"] == "x"
            digest = request.url.params["digest"]
            assert digest == "sha256:" + hashlib.sha256(request.content).hexdigest()
            self.blobs[digest] = request.content
            return httpx2.Response(201)
        content = self.blobs if "/blobs/" in path else self.manifests
        if request.method == "PUT":
            content[name] = request.content
            return httpx2.Response(201)
        if name not in content:
            return httpx2.Response(404)
        return httpx2.Response(200, content=content[name])


@pytest.fixture
def server():
    return FakeRegistry()


@pytest.fixture
def registry(server):
    http = httpx2.Client(
        base_url="https://ghcr.io", transport=httpx2.MockTransport(server)
    )
    registry = Registry(
        http,
        "kent/page",
        source="https://github.com/kent/page",
        artifact_type="application/x",
    )
    registry.log_in("kent", "password")
    return registry


def test_round_trip_through_a_registry(registry, server):
    store = Store(registry, new_key())
    assert store.load_login("codex") is None
    assert store.load_history() == History()
    store.save_login("codex", LOGIN)
    store.save_login("codex", LOGIN.model_copy(update={"credentials": "newer"}))
    store.save_history(History())
    login = store.load_login("codex")
    assert login and login.credentials == "newer"
    assert store.load_history() == History()
    assert not any(b"newer" in content for content in server.blobs.values())


def test_corrupted_blob_is_refused(registry, server):
    registry.push("tag", b"content")
    for digest in server.blobs:
        server.blobs[digest] = b"changed"
    with pytest.raises(ValueError, match="digest"):
        registry.pull("tag")


def test_wrong_key_and_swapped_entries_are_refused():
    blobs = Memory()
    key = new_key()
    Store(blobs, key).save_login("codex", LOGIN)
    with pytest.raises(StoreError, match="USAGE_PAGES_KEY"):
        Store(blobs, new_key()).load_login("codex")
    blobs.push("login-claude", blobs.content["login-codex"])
    with pytest.raises(StoreError):
        Store(blobs, key).load_login("claude")


def test_push_is_retried(monkeypatch):
    monkeypatch.setattr(module.time, "sleep", lambda _: None)

    class Flaky(Memory):
        failures = 2

        def push(self, tag, content):
            if self.failures:
                self.failures -= 1
                raise httpx2.ConnectError("down")
            super().push(tag, content)

    blobs = Flaky()
    Store(blobs, new_key()).save_login("codex", LOGIN)
    assert "login-codex" in blobs.content
    blobs.failures = 10
    with pytest.raises(httpx2.ConnectError):
        Store(blobs, new_key()).save_login("codex", LOGIN)


def test_output_is_kept_by_day_in_utc():
    blobs = Memory()
    store = Store(blobs, new_key())
    tokyo = timezone(timedelta(hours=9))
    times = [datetime(2026, 12, 28, hour, tzinfo=tokyo) for hour in (8, 9, 10)]
    for at in times:
        store.add_output("claude", Output(at=at, output="{}\n"))
    assert set(blobs.content) == {
        "output-claude-2026-12-27",
        "output-claude-2026-12-28",
    }
    assert [o.at for o in store.load_outputs("claude", date(2026, 12, 28))] == times[1:]
    assert store.load_outputs("codex", date(2026, 12, 28)) == []


def test_uncompressed_entry_from_an_earlier_version():
    blobs = Memory()
    key = new_key()
    nonce = b"0" * 12
    content = b'{"schema_version": 1, "latest": {}, "samples": []}'
    cipher = AESGCM(base64.b64decode(key))
    blobs.push("history", nonce + cipher.encrypt(nonce, content, b"history"))
    assert Store(blobs, key).load_history() == History()
