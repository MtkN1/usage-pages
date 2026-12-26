"""Set up a repository through the GitHub CLI and the person's own sign-in."""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from .providers import Provider
from .store import SavedLogin, new_key

KEY_SECRET = "USAGE_PAGES_KEY"
TIMER_ENVIRONMENT = "usage-pages-interval"
WORKFLOW_PATH = ".github/workflows/usage-pages.yml"
WORKFLOW = """\
name: usage-pages

on:
  workflow_dispatch:
  # Each run starts the next one. This only restarts the chain if it breaks.
  schedule:
    - cron: "23 */6 * * *"

concurrency: usage-pages

permissions:
  actions: write
  contents: read
  id-token: write
  packages: write
  pages: write

jobs:
  usage-pages:
    uses: MtkN1/usage-pages/.github/workflows/update.yml@{ref}
    secrets:
      USAGE_PAGES_KEY: ${{{{ secrets.USAGE_PAGES_KEY }}}}
      USAGE_PAGES_CODEX: ${{{{ secrets.USAGE_PAGES_CODEX }}}}
      USAGE_PAGES_CLAUDE: ${{{{ secrets.USAGE_PAGES_CLAUDE }}}}
"""


class SetupError(Exception):
    pass


def login_secret(provider: str) -> str:
    return f"USAGE_PAGES_{provider.upper()}"


def set_up(repository: str, providers: list[Provider], interval: int, ref: str) -> str:
    """Prepare the repository, start the first run and return the page's address."""
    _ensure_repository(repository)
    _ensure_workflow(repository, ref)
    secrets = json.loads(_gh("api", f"repos/{repository}/actions/secrets?per_page=100"))
    if KEY_SECRET not in {secret["name"] for secret in secrets["secrets"]}:
        # Replacing the key would make the stored state unreadable.
        _set_secret(repository, KEY_SECRET, new_key())
    for provider in providers:
        register_login(repository, provider)
    _api(
        "PUT",
        f"repos/{repository}/environments/{TIMER_ENVIRONMENT}",
        {"wait_timer": interval},
    )
    pages = f"repos/{repository}/pages"
    _api("PUT" if _exists(pages) else "POST", pages, {"build_type": "workflow"})
    start(repository)
    return json.loads(_gh("api", pages))["html_url"]


def register_login(repository: str, provider: Provider) -> None:
    """Sign in separately from the person's everyday sign-in and hand it over.

    Two places refreshing the same sign-in would lock each other out, so no copy
    is left on this machine.
    """
    print(f"Sign in to {provider.name}. Your everyday sign-in is not affected.")
    with tempfile.TemporaryDirectory() as temporary:
        credentials = provider.login(Path(temporary).resolve())
    if not provider.has_login(credentials):
        raise SetupError(
            f"{provider.name}: sign in with a subscription, not an API key"
        )
    login = SavedLogin(issued_at=datetime.now(UTC), credentials=credentials)
    _set_secret(repository, login_secret(provider.id), login.model_dump_json())


def start(repository: str) -> None:
    workflow = f"repos/{repository}/actions/workflows/{Path(WORKFLOW_PATH).name}"
    branch = json.loads(_gh("api", f"repos/{repository}"))["default_branch"]
    # GitHub takes a moment to notice a workflow that was just added.
    for _ in range(10):
        if _exists(workflow):
            break
        time.sleep(3)
    _api("POST", f"{workflow}/dispatches", {"ref": branch})


def _ensure_repository(repository: str) -> None:
    if not _exists(f"repos/{repository}"):
        _gh("repo", "create", repository, "--public", "--add-readme")
    elif json.loads(_gh("api", f"repos/{repository}"))["visibility"] != "public":
        raise SetupError(f"{repository} must be public to use GitHub Pages for free")


def _ensure_workflow(repository: str, ref: str) -> None:
    path = f"repos/{repository}/contents/{WORKFLOW_PATH}"
    if _exists(path):
        return
    content = base64.b64encode(WORKFLOW.format(ref=ref).encode()).decode()
    try:
        _api("PUT", path, {"message": "Add usage-pages workflow", "content": content})
    except SetupError as error:
        raise SetupError(
            f"{error}\nIf your GitHub CLI may not edit workflows, run "
            "`gh auth refresh -s workflow` and try again"
        ) from error


def _exists(path: str) -> bool:
    result = _run("api", path)
    if result.returncode != 0 and "HTTP 404" not in result.stderr:
        raise SetupError(result.stderr.strip())
    return result.returncode == 0


def _api(method: str, path: str, body: dict[str, object]) -> None:
    _gh("api", "--method", method, path, "--input", "-", stdin=json.dumps(body))


def _set_secret(repository: str, name: str, value: str) -> None:
    _gh("secret", "set", name, "--repo", repository, stdin=value)


def _gh(*arguments: str, stdin: str | None = None) -> str:
    result = _run(*arguments, stdin=stdin)
    if result.returncode != 0:
        raise SetupError(
            f"gh {' '.join(arguments[:4])} failed: {result.stderr.strip()}"
        )
    return result.stdout


def _run(*arguments: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["gh", *arguments],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError as error:
        raise SetupError(
            "install the GitHub CLI (gh) and run `gh auth login`"
        ) from error
