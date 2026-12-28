import json
from datetime import UTC, datetime
from pathlib import Path

from usage_pages.build import build
from usage_pages.models import History, Usage

USAGE = Usage(generated_at=datetime(2026, 12, 26, tzinfo=UTC), providers=[])


def test_standard_dashboard(tmp_path):
    build(USAGE, tmp_path)
    assert "<title>AI usage</title>" in (tmp_path / "index.html").read_text()
    assert json.loads((tmp_path / "data/usage.json").read_text())["schema_version"] == 1
    assert not (tmp_path / "data/history.json").exists()


def test_custom_dashboard_and_history(tmp_path):
    custom = tmp_path / "site"
    custom.mkdir()
    (custom / "index.html").write_text("mine")
    build(
        USAGE,
        tmp_path / "out",
        dashboard=custom,
        history=History(outputs_since=USAGE.generated_at),
    )
    assert (tmp_path / "out/index.html").read_text() == "mine"
    history = json.loads((tmp_path / "out/data/history.json").read_text())
    assert history == {"schema_version": 1, "samples": []}


def test_schema_and_sample_are_up_to_date():
    root = Path(__file__).parent.parent
    schema = json.loads((root / "schema/usage.schema.json").read_text())
    assert schema == Usage.model_json_schema(mode="serialization")
    Usage.model_validate_json((root / "dashboard/dev/data/usage.json").read_text())
