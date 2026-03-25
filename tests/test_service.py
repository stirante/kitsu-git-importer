from pathlib import Path

from git_importer.config import Settings
from git_importer.service import ImportService


def build_settings(tmp_path: Path) -> Settings:
    return Settings(
        kitsu_base_url="http://example.test",
        kitsu_event_url="http://example.test",
        kitsu_api_token="token",
        git_access_token="git-token",
        poll_interval_seconds=60,
        request_timeout_seconds=60,
        git_user_name="Test User",
        git_user_email="test@example.com",
        default_git_branch="main",
        state_path=tmp_path / "state.json",
        repos_root=tmp_path / "repos",
        tmp_root=tmp_path / "tmp",
        log_level="INFO",
    )


def test_attachment_window_only_accepts_newer_files(tmp_path: Path):
    service = ImportService(build_settings(tmp_path))

    assert (
        service._attachment_is_in_sync_window(
            {"created_at": "2026-03-16T10:00:01+00:00"},
            "2026-03-16T10:00:00+00:00",
            "2026-03-16T10:05:00+00:00",
        )
        is True
    )
    assert (
        service._attachment_is_in_sync_window(
            {"created_at": "2026-03-16T10:00:00+00:00"},
            "2026-03-16T10:00:00+00:00",
            "2026-03-16T10:05:00+00:00",
        )
        is False
    )
    assert (
        service._attachment_is_in_sync_window(
            {"created_at": "2026-03-16T10:05:01+00:00"},
            "2026-03-16T10:00:00+00:00",
            "2026-03-16T10:05:00+00:00",
        )
        is False
    )
    assert (
        service._attachment_is_in_sync_window(
            {"created_at": "2026-03-16T10:00:01"},
            "2026-03-16T10:00:00+00:00",
            "2026-03-16T10:05:00+00:00",
        )
        is True
    )


def test_begin_attachment_import_rejects_duplicates(tmp_path: Path):
    service = ImportService(build_settings(tmp_path))

    assert service._begin_attachment_import("attachment-1") is True
    assert service._begin_attachment_import("attachment-1") is False
    service._finish_attachment_import("attachment-1")
    assert service._begin_attachment_import("attachment-1") is True


def test_service_init_creates_storage_directories(tmp_path: Path):
    settings = build_settings(tmp_path / "nested")

    assert settings.state_path.parent.exists() is False
    assert settings.repos_root.exists() is False
    assert settings.tmp_root.exists() is False

    ImportService(settings)

    assert settings.state_path.parent.is_dir() is True
    assert settings.repos_root.is_dir() is True
    assert settings.tmp_root.is_dir() is True
