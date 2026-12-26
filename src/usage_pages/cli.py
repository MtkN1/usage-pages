from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx2

from . import github
from .build import build
from .collect import collect, record
from .models import Usage
from .oci import Registry
from .providers import PROVIDERS, FetchError
from .store import SavedLogin, Store, StoreError

ARTIFACT_TYPE = "application/vnd.usage-pages.encrypted.v1"
MINIMUM_INTERVAL = 5


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        match arguments.command:
            case "init":
                providers = [PROVIDERS[name] for name in arguments.services]
                url = github.set_up(
                    arguments.repository, providers, arguments.interval, arguments.ref
                )
                print(f"Done. Your page will appear at {url} in a few minutes.")
            case "login":
                github.register_login(
                    arguments.repository, PROVIDERS[arguments.service]
                )
                github.start(arguments.repository)
                print("Done. The next update will use the new sign-in.")
            case "update":
                update(arguments.output, arguments.dashboard, arguments.publish_history)
    except KeyboardInterrupt:
        print("usage-pages: cancelled", file=sys.stderr)
        return 130
    except subprocess.CalledProcessError as error:
        print(f"usage-pages: {Path(error.cmd[0]).name} did not finish", file=sys.stderr)
        return 1
    except (github.SetupError, FetchError, StoreError, httpx2.HTTPError) as error:
        print(f"usage-pages: {error}", file=sys.stderr)
        return 1
    return 0


def update(output: Path, dashboard: Path | None, publish_history: bool) -> None:
    """Refresh usage and write the site. Runs inside GitHub Actions."""
    repository = os.environ["GITHUB_REPOSITORY"]
    now = datetime.now(UTC).replace(microsecond=0)
    with httpx2.Client(base_url="https://ghcr.io", timeout=30) as http:
        registry = Registry(
            http,
            f"{repository}-usage-pages".lower(),
            source=f"https://github.com/{repository}",
            artifact_type=ARTIFACT_TYPE,
        )
        registry.log_in(os.environ["GITHUB_ACTOR"], os.environ["GITHUB_TOKEN"])
        store = Store(registry, os.environ[github.KEY_SECRET])
        history = store.load_history()
        usages = [
            usage
            for provider in PROVIDERS.values()
            if (
                usage := collect(
                    provider,
                    store,
                    _registered_login(provider.id),
                    history.latest.get(provider.id),
                    now,
                )
            )
        ]
        history = record(history, usages, now)
        store.save_history(history)
    build(
        Usage(generated_at=now, providers=usages),
        output,
        dashboard=dashboard,
        history=history if publish_history else None,
    )


def _registered_login(provider: str) -> SavedLogin | None:
    # A secret that is not set arrives as an empty string.
    secret = os.environ.get(github.login_secret(provider))
    return SavedLogin.model_validate_json(secret) if secret else None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usage-pages",
        description="Show usage status for your AI subscriptions on GitHub Pages.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="set up a repository and start updating")
    init.add_argument(
        "repository", metavar="OWNER/REPO", help="created if it does not exist"
    )
    init.add_argument(
        "--services",
        nargs="+",
        choices=PROVIDERS,
        default=list(PROVIDERS),
        metavar="SERVICE",
    )
    init.add_argument(
        "--interval", type=_interval, default=15, metavar="MINUTES", help="default: 15"
    )
    init.add_argument("--ref", default="main", help="version of usage-pages to run")

    login = commands.add_parser("login", help="sign in to a service again")
    login.add_argument("service", choices=PROVIDERS)
    login.add_argument("repository", metavar="OWNER/REPO")

    refresh = commands.add_parser(
        "update", help="refresh the page (used by the workflow)"
    )
    refresh.add_argument("--output", type=Path, required=True)
    refresh.add_argument(
        "--dashboard", type=Path, help="use this directory as the dashboard"
    )
    refresh.add_argument("--publish-history", action="store_true")
    return parser


def _interval(text: str) -> int:
    minutes = int(text)
    if minutes < MINIMUM_INTERVAL:
        raise argparse.ArgumentTypeError(f"must be at least {MINIMUM_INTERVAL}")
    return minutes
