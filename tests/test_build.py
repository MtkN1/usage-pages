import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from usage_pages.build import build
from usage_pages.models import SCHEMAS, Sample, Usage

USAGE = Usage(generated_at=datetime(2026, 12, 26, tzinfo=UTC), providers=[])


def test_build(tmp_path):
    dashboard = tmp_path / "dashboard"
    dashboard.mkdir()
    (dashboard / "index.html").write_text("page")
    output = tmp_path / "out"
    samples = [
        Sample(
            provider="codex", at=USAGE.generated_at - timedelta(days=days), windows=[]
        )
        for days in (40, 30, 0)
    ]
    build(USAGE, samples, output, dashboard=dashboard)
    assert (output / "index.html").read_text() == "page"
    assert json.loads((output / "data/usage.json").read_text())["schema_version"] == 1
    history = json.loads((output / "data/history.json").read_text())
    assert [sample["at"][:10] for sample in history["samples"]] == [
        "2026-11-26",
        "2026-12-26",
    ]


def test_schemas_are_up_to_date():
    directory = Path(__file__).parent.parent / "schema"
    for name, model in SCHEMAS.items():
        schema = json.loads((directory / name).read_text())
        assert schema == model.model_json_schema(mode="serialization")
