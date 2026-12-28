"""Set up a repository through the GitHub CLI and the person's own sign-in."""

from __future__ import annotations

import base64
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from .providers import Provider
from .signin import sign_in_directory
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
      USAGE_PAGES_GROK: ${{{{ secrets.USAGE_PAGES_GROK }}}}
"""


class SetupError(Exception):
    pass


def login_secret(provider: str) -> str:
    return f"USAGE_PAGES_{provider.upper()}"


def set_up(repository: str, providers: list[Provider], interval: int, ref: str) -> str:
    """Prepare the repository, start the first run and return the page's address."""
    _ensure_repository(repository)
    _ensure_workflow(repository, ref, providers)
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


def sign_in_again(repository: str, provider: Provider) -> None:
    """Replace the sign-in to a service, or add a service."""
    if not _exists(_workflow_path(repository)):
        raise SetupError(f"set up {repository} with `usage-pages init` first")
    _update_workflow(repository, [provider])
    register_login(repository, provider)
    start(repository)


def register_login(repository: str, provider: Provider) -> None:
    """Sign in separately from the person's everyday sign-in and hand it over.

    Two places refreshing the same sign-in would lock each other out, so no copy
    is left on this machine.
    """
    print(f"Sign in to {provider.name}. Your everyday sign-in is not affected.")
    with sign_in_directory(provider) as home:
        credentials = provider.login(home)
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


def _workflow_path(repository: str) -> str:
    return f"repos/{repository}/contents/{WORKFLOW_PATH}"


def _ensure_workflow(repository: str, ref: str, providers: list[Provider]) -> None:
    if _exists(_workflow_path(repository)):
        _update_workflow(repository, providers)
    else:
        message = "Add usage-pages workflow"
        _put_workflow(repository, WORKFLOW.format(ref=ref), {"message": message})


def _update_workflow(repository: str, providers: list[Provider]) -> None:
    """Have a workflow from an earlier version pass on the sign-ins it leaves out."""
    current = json.loads(_gh("api", _workflow_path(repository)))
    workflow = base64.b64decode(current["content"]).decode()
    updated = _pass_secrets(workflow, [login_secret(p.id) for p in providers])
    if updated != workflow:
        message = "Update usage-pages workflow"
        _put_workflow(repository, updated, {"message": message, "sha": current["sha"]})


def _put_workflow(repository: str, workflow: str, commit: dict[str, object]) -> None:
    content = base64.b64encode(workflow.encode()).decode()
    try:
        _api("PUT", _workflow_path(repository), commit | {"content": content})
    except SetupError as error:
        raise SetupError(
            f"{error}\nIf your GitHub CLI may not edit workflows, run "
            "`gh auth refresh -s workflow` and try again"
        ) from error


def _pass_secrets(workflow: str, names: list[str]) -> str:
    """Add the secrets after the key, and leave the rest of the person's file alone."""
    lines = workflow.splitlines(keepends=True)
    key = next(
        (
            i
            for i, line in enumerate(lines)
            if line.strip().startswith(f"{KEY_SECRET}:")
        ),
        None,
    )
    for name in names:
        if name in workflow:
            continue
        if key is None:
            raise SetupError(f"{WORKFLOW_PATH} must pass on the {name} secret. Add it")
        indent = lines[key][: lines[key].index(KEY_SECRET)]
        lines.insert(key + 1, f"{indent}{name}: ${{{{ secrets.{name} }}}}\n")
    return "".join(lines)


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
