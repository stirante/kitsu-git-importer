from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class RepoTarget:
    key: str
    remote_url: str
    branch: str


@dataclass(frozen=True)
class Settings:
    kitsu_base_url: str
    kitsu_event_url: str
    kitsu_api_token: str
    git_access_token: str
    poll_interval_seconds: int
    request_timeout_seconds: int
    git_user_name: str
    git_user_email: str
    default_git_branch: str
    state_path: Path
    repos_root: Path
    tmp_root: Path
    log_level: str


def _get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SettingsError(f"Missing required environment variable: {name}")
    return value


def build_repo_target(settings: Settings, repo_url: str) -> RepoTarget:
    repo_key = str(repo_url or "").strip()
    if not repo_key:
        raise SettingsError("git_import.repo_url must be a non-empty string")

    remote_parsed = urlparse(repo_key)
    if remote_parsed.scheme not in {"http", "https"}:
        raise SettingsError(
            "git_import.repo_url must be a full HTTP(S) repository URL"
        )

    return RepoTarget(
        key=repo_key,
        remote_url=repo_key,
        branch=settings.default_git_branch,
    )


def load_settings() -> Settings:
    default_branch = os.getenv("DEFAULT_GIT_BRANCH", "main").strip() or "main"
    return Settings(
        kitsu_base_url=_get_required_env("KITSU_BASE_URL").rstrip("/"),
        kitsu_event_url=os.getenv("KITSU_EVENT_URL", "").strip().rstrip("/")
        or _get_required_env("KITSU_BASE_URL").rstrip("/"),
        kitsu_api_token=_get_required_env("KITSU_API_TOKEN"),
        git_access_token=_get_required_env("GIT_ACCESS_TOKEN"),
        poll_interval_seconds=int(os.getenv("POLL_INTERVAL_SECONDS", "60")),
        request_timeout_seconds=int(os.getenv("REQUEST_TIMEOUT_SECONDS", "60")),
        git_user_name=os.getenv("GIT_USER_NAME", "Kitsu Git Importer"),
        git_user_email=os.getenv("GIT_USER_EMAIL", "git-importer@example.com"),
        default_git_branch=default_branch,
        state_path=Path(os.getenv("STATE_PATH", "/var/lib/git-importer/state.json")),
        repos_root=Path(os.getenv("REPOS_ROOT", "/var/lib/git-importer/repos")),
        tmp_root=Path(os.getenv("TMP_ROOT", "/tmp/git-importer")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
