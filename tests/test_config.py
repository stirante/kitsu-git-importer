from pathlib import Path

from git_importer.config import Settings, build_repo_target
from git_importer.service import parse_git_import_config


def test_build_repo_target_uses_metadata_url_directly():
    settings = Settings(
        kitsu_base_url="http://kitsu",
        kitsu_event_url="http://events",
        kitsu_api_token="token",
        git_access_token="git-token",
        poll_interval_seconds=60,
        request_timeout_seconds=60,
        git_user_name="Tester",
        git_user_email="tester@example.com",
        default_git_branch="main",
        state_path=Path("/tmp/state.json"),
        repos_root=Path("/tmp/repos"),
        tmp_root=Path("/tmp/tmp"),
        log_level="INFO",
    )
    repo_target = build_repo_target(
        settings, "https://git.example.com/studio/demo-assets.git"
    )
    assert repo_target.remote_url == "https://git.example.com/studio/demo-assets.git"
    assert repo_target.branch == "main"


def test_parse_git_import_config_is_safe_for_missing_data():
    config = parse_git_import_config({"id": "project-1"})
    assert config.enabled is False
    assert config.repo_url == ""


def test_parse_git_import_config_reads_enabled_repo_url():
    config = parse_git_import_config(
        {"data": {"git_import": {"enabled": True, "repo_url": "studio/demo-assets"}}}
    )
    assert config.enabled is True
    assert config.repo_url == "studio/demo-assets"
