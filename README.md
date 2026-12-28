# usage-pages

Show usage status for your AI subscriptions on GitHub Pages.

![The dashboard, with a list of what is left of each limit and of its time, above charts of the last 24 hours](docs/dashboard.png)

- Supports ChatGPT (Codex), Claude and Grok subscriptions.
- Runs in GitHub Actions in your own repository. No server and no personal access token.
- Reads usage through the official CLIs, without running a model.
- The dashboard is a static site that you can replace with your own.

## Set up

You need [uv](https://docs.astral.sh/uv/), the [GitHub CLI](https://cli.github.com/) signed in to
your account, and the CLI of each service you use (`codex`, `claude`, `grok`).

```console
uvx --from https://github.com/MtkN1/usage-pages/archive/main.zip usage-pages init OWNER/REPO
```

This installs from a ZIP file because uv cannot fetch SHA-256 Git repositories like this one.

`OWNER/REPO` is the repository that will publish your page. It is created as a public repository if
it does not exist. Every service whose CLI you have is set up. To choose them yourself, add for example
`--services codex grok`.

The command opens a browser to sign in to each service. This sign-in is separate from the one you
use every day, and no copy of it stays on your computer. The page is updated about every 5 minutes;
for longer gaps, use `--interval MINUTES`.

If GitHub refuses to add the workflow file, run `gh auth refresh -s workflow` and try again.

## Read the dashboard

The list at the top helps you use up each limit before its next reset. Each limit has two bars that get
shorter from the right. The thick one is what is left of the limit, and the thin gray one is the time
left until the reset.

- **The thick bar is longer:** you have more left than an even use needs.
- **The thin bar is longer:** you are using the limit faster than time passes.

"At this pace" is what happens if you go on as you have since the window started. It appears once a
seventh of the time or of the limit is gone.

The charts below show how much was left over time, and at each reset.

## Sign in again

The dashboard shows when a sign-in needs to be renewed. A Claude sign-in lasts about 30 days. Codex
and Grok do not report an end date, so the dashboard shows when the sign-in was last refreshed.

```console
uvx --from https://github.com/MtkN1/usage-pages/archive/main.zip usage-pages login claude OWNER/REPO
```

The new sign-in is used from the next update.

## Add a service

The same command adds a service to a page that you already have. The other sign-ins stay as they are.

```console
uvx --refresh --from https://github.com/MtkN1/usage-pages/archive/main.zip usage-pages login grok OWNER/REPO
```

`--refresh` makes uv get the latest version. The command also updates the workflow in your repository
if it is from before the service was supported.

For Grok, both a SuperGrok plan and an X subscription work. Sign in with the edition of Grok Build that
shows your plan's usage: `grok --version` starts with 1 for SuperGrok, and with 2 for an X subscription.

## Use your own dashboard

Put static files in a `site/` directory in your repository and they are published instead of the
standard dashboard. They can read:

- `./data/usage.json`: the latest reading ([schema](schema/usage.schema.json)).
- `./data/history.json`: the readings of the last 32 days ([schema](schema/history.schema.json)). It
  has one reading per update, and one an hour after 14 days.

## Before you use this

- **Your usage is public.** Anyone can open the page.
- **Your sign-ins are stored encrypted, in public.** They are kept as a package in GitHub's container
  registry, which is public for a public repository. They are encrypted with AES-256-GCM, and the
  key is only in your repository's `USAGE_PAGES_KEY` secret. Anyone who can change workflows in the
  repository can use the key.
- **The services may not allow this.** OpenAI's
  [guidance](https://learn.chatgpt.com/docs/auth/ci-cd-auth) says not to use a Codex sign-in in
  public repositories, and Anthropic's
  [terms](https://code.claude.com/docs/en/legal-and-compliance) restrict storing Claude credentials. Grok's
  [terms](https://spacexsi.com/legal/terms-of-service) forbid sharing account credentials.
  Decide for yourself whether to accept that.
- **Everything the CLIs print about your usage is kept, encrypted in the same way.** It includes
  details that are not on the page, such as your plan and account ID, and it is never published.

## How it works

Each run reads usage, saves refreshed sign-ins, CLI output and history to the registry, deploys the
page, waits, and starts the next run. The output is stored as printed and never deleted, one package
tag for each service and day, so that a later version can use details that this one ignores. A
schedule restarts the chain if it breaks. To stop, disable the `usage-pages` workflow in the Actions
tab.

## Development

```console
uv sync
uv run ruff format && uv run ruff check && uv run ty check
uv run coverage run -m pytest && uv run coverage report
```

The dashboard is a React app in `dashboard/`. `npm run dev` shows it with sample data. After changing
it, run `npm run build` and commit the result in `src/usage_pages/dashboard/`, so that users do not
need Node.js. After changing `models.py`, update the schema first:

```console
uv run python -m usage_pages.models
```
