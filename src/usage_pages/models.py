"""The data contract between the collector and a dashboard (`data/usage.json`).

`schema/usage.schema.json` is generated from `Usage`; run
`python -m usage_pages.models > schema/usage.schema.json` after changing it.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", json_schema_serialization_defaults_required=True
    )


class Window(Model):
    """One usage limit. Services add and remove limits, so never assume a fixed set."""

    id: str
    scope: str | None = None
    """What the limit applies to, such as a model name. None for the whole plan."""
    duration_minutes: int | None
    used_percent: float
    resets_at: datetime | None


class Login(Model):
    status: Literal["ok", "required"]
    """`required` means the sign-in no longer works and must be done again."""
    renew_by: datetime | None = None
    """Sign in again before this time. None if the service does not say."""
    refreshed_at: datetime | None = None
    """When the sign-in was last refreshed, if the service records it."""


class ProviderUsage(Model):
    id: str
    name: str
    status: Literal["ok", "error"]
    """`error` means the latest attempt failed and `windows` holds older values."""
    fetched_at: datetime | None
    login: Login
    windows: list[Window]


class Usage(Model):
    schema_version: Literal[1] = 1
    generated_at: datetime
    providers: list[ProviderUsage]


class Sample(Model):
    provider: str
    at: datetime
    windows: list[Window]


class History(Model):
    """Everything remembered between runs, other than sign-ins."""

    schema_version: Literal[1] = 1
    latest: dict[str, ProviderUsage] = {}
    samples: list[Sample] = []
    outputs_since: datetime | None = None
    """When storing CLI output began. Samples from before cannot be made again."""


if __name__ == "__main__":
    print(json.dumps(Usage.model_json_schema(mode="serialization"), indent=2))
