# Kitsu Git Importer

Standalone service that imports attachment files from Kitsu comments into Git repositories.

## What it does

- runs independently from Kitsu
- reads per-project configuration from `project.data.git_import`
- resolves the target repository from `git_import.repo_url`
- listens to `comment:new`, `comment:reply`, and `comment:update` events through `gazu`
- polls project attachment files as backfill and recovery
- downloads attachment files, writes them into the target repository, commits, and pushes
- validates the local clone after Git operations and reclones from scratch if the checkout becomes inconsistent
- keeps a local state file with imported attachment IDs and per-project sync markers

## Project configuration in Kitsu

Minimal project metadata:

```json
{
  "git_import": {
    "enabled": true,
    "repo_url": "https://git.example.com/studio/demo-assets.git"
  }
}
```

Each project can point to a different Git repository through its own `repo_url`.
The importer accepts only full `http://` or `https://` repository URLs.

## Path layout

Imported files are currently written to:

```text
assets/<entity-name>/<attachment-file-name>
```

Example:

```text
assets/sh010/main.png
```

Entity names are slugified, and file names are sanitized to stay safe on the filesystem.

## Configuration

Environment variables are defined in `.env.example`.

Important ones:

```env
KITSU_BASE_URL=http://host.docker.internal:8012
KITSU_EVENT_URL=http://host.docker.internal:9000
KITSU_API_TOKEN=replace-me
GIT_ACCESS_TOKEN=replace-me
DEFAULT_GIT_BRANCH=main
STATE_PATH=/var/lib/git-importer/state.json
REPOS_ROOT=/var/lib/git-importer/repos
TMP_ROOT=/tmp/git-importer
```

The importer uses one shared Git access token from the environment for all synchronized repositories.
The token is passed to Git over `GIT_ASKPASS`; repository URLs stored in Kitsu do not contain credentials.

## Running

With Docker Compose:

```bash
docker compose up --build
```

Local development:

```bash
python -m pip install -e .
python -m git_importer
```

