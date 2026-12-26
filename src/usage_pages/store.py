"""Encrypted state, kept between runs.

Packages pushed from a public repository are public, so everything is encrypted
before it is pushed.
"""

from __future__ import annotations

import base64
import os
import time
from typing import Protocol

import httpx2
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from .models import History

NONCE_BYTES = 12
PUSH_ATTEMPTS = 4


class SavedLogin(BaseModel):
    """A CLI's credentials file and when the person signed in to create it."""

    model_config = ConfigDict(hide_input_in_errors=True)

    issued_at: AwareDatetime
    credentials: str


class Blobs(Protocol):
    def pull(self, tag: str) -> bytes | None: ...

    def push(self, tag: str, content: bytes) -> None: ...


class StoreError(Exception):
    pass


def new_key() -> str:
    return base64.b64encode(AESGCM.generate_key(256)).decode()


class Store:
    def __init__(self, blobs: Blobs, key: str) -> None:
        self._blobs = blobs
        self._cipher = AESGCM(base64.b64decode(key))

    def load_login(self, provider: str) -> SavedLogin | None:
        content = self._load(f"login-{provider}")
        return SavedLogin.model_validate_json(content) if content else None

    def save_login(self, provider: str, login: SavedLogin) -> None:
        self._save(f"login-{provider}", login.model_dump_json().encode())

    def load_history(self) -> History:
        content = self._load("history")
        if content is None:
            return History()
        try:
            return History.model_validate_json(content)
        except ValidationError as error:
            raise StoreError("the stored history has an unknown format") from error

    def save_history(self, history: History) -> None:
        self._save("history", history.model_dump_json().encode())

    def _load(self, tag: str) -> bytes | None:
        content = self._blobs.pull(tag)
        if content is None:
            return None
        nonce, ciphertext = content[:NONCE_BYTES], content[NONCE_BYTES:]
        try:
            # Binding the tag stops one entry from being swapped for another.
            return self._cipher.decrypt(nonce, ciphertext, tag.encode())
        except InvalidTag as error:
            raise StoreError(
                f"cannot decrypt {tag}: the USAGE_PAGES_KEY secret does not match. "
                "Delete the package to start over"
            ) from error

    def _save(self, tag: str, content: bytes) -> None:
        nonce = os.urandom(NONCE_BYTES)
        encrypted = nonce + self._cipher.encrypt(nonce, content, tag.encode())
        # Losing a refreshed sign-in means signing in again, so try hard to keep it.
        for attempt in range(1, PUSH_ATTEMPTS + 1):
            try:
                return self._blobs.push(tag, encrypted)
            except httpx2.HTTPError:
                if attempt == PUSH_ATTEMPTS:
                    raise
                time.sleep(2**attempt)
