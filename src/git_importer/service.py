from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import gazu

from git_importer.config import RepoTarget, Settings, build_repo_target
from git_importer.git_backend import GitBackend
from git_importer.kitsu_client import KitsuClient
from git_importer.pathing import build_attachment_target_path
from git_importer.state import ImportState


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class GitImportConfig:
    enabled: bool
    repo_url: str


def parse_git_import_config(project: dict) -> GitImportConfig:
    project_data = project.get("data") or {}
    if not isinstance(project_data, dict):
        return GitImportConfig(enabled=False, repo_url="")

    raw_config = project_data.get("git_import") or {}
    if not isinstance(raw_config, dict):
        return GitImportConfig(enabled=False, repo_url="")

    enabled = bool(raw_config.get("enabled", False))
    repo_url = str(raw_config.get("repo_url", "")).strip()
    if not enabled or not repo_url:
        return GitImportConfig(enabled=False, repo_url="")
    return GitImportConfig(enabled=True, repo_url=repo_url)


class ImportService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = KitsuClient(
            settings.kitsu_base_url,
            settings.kitsu_api_token,
            settings.request_timeout_seconds,
        )
        self.state = ImportState.load(settings.state_path)
        self.git_backend = GitBackend(
            settings.repos_root,
            settings.git_user_name,
            settings.git_user_email,
            settings.git_access_token,
        )
        self._event_listener_started = False
        self._attachments_in_progress: set[str] = set()
        self._attachments_lock = threading.Lock()
        settings.state_path.parent.mkdir(parents=True, exist_ok=True)
        settings.repos_root.mkdir(parents=True, exist_ok=True)
        settings.tmp_root.mkdir(parents=True, exist_ok=True)

    def run_forever(self) -> None:
        self.start_event_listener()
        while True:
            self.run_once()
            time.sleep(self.settings.poll_interval_seconds)

    def start_event_listener(self) -> None:
        if self._event_listener_started:
            return
        event_thread = threading.Thread(
            target=self._run_event_listener,
            name="git-importer-events",
            daemon=True,
        )
        event_thread.start()
        self._event_listener_started = True

    def run_once(self) -> None:
        open_projects = self.client.list_open_projects()
        sync_now = self.client.get_server_time_marker()
        LOGGER.info("Loaded %s open projects", len(open_projects))
        for project_summary in open_projects:
            project_id = str(project_summary["id"])
            try:
                self._process_project(project_id, sync_now)
            except Exception:
                LOGGER.exception("Failed to process project %s", project_id)

    def _run_event_listener(self) -> None:
        while True:
            try:
                gazu.set_host(self.settings.kitsu_base_url)
                gazu.set_event_host(self.settings.kitsu_event_url)
                gazu.set_token(self.settings.kitsu_api_token)
                event_client = gazu.events.init(reconnection=True, logger=False)
                gazu.events.add_listener(
                    event_client,
                    "comment:new",
                    self._on_comment_changed,
                )
                gazu.events.add_listener(
                    event_client,
                    "comment:reply",
                    self._on_comment_changed,
                )
                gazu.events.add_listener(
                    event_client,
                    "comment:update",
                    self._on_comment_changed,
                )
                LOGGER.info(
                    "Listening to Kitsu events on %s",
                    self.settings.kitsu_event_url,
                )
                gazu.events.run_client(event_client)
            except Exception:
                LOGGER.exception("Event listener stopped, retrying in 5 seconds")
                time.sleep(5)

    def _process_project(self, project_id: str, sync_now: str) -> None:
        project = self.client.get_project(project_id)
        git_import_config = parse_git_import_config(project)
        if not git_import_config.enabled:
            return

        last_sync = self.state.get_project_last_sync(project_id)
        if not last_sync:
            self.state.set_project_last_sync(project_id, sync_now)
            LOGGER.info(
                "Initialized last_sync for project %s at %s",
                project.get("name", project_id),
                sync_now,
            )
            return

        repo_target = self._resolve_repo_target(project, git_import_config.repo_url)
        attachments = sorted(
            self.client.iter_project_attachment_files(project_id),
            key=lambda attachment: (
                attachment.get("created_at") or "",
                str(attachment.get("id")),
            ),
        )
        attachments_to_import = [
            attachment
            for attachment in attachments
            if self._attachment_is_in_sync_window(attachment, last_sync, sync_now)
        ]
        LOGGER.info(
            "Project %s has %s attachment files to inspect",
            project.get("name", project_id),
            len(attachments_to_import),
        )
        for attachment_summary in attachments_to_import:
            attachment_id = str(attachment_summary["id"])
            self._import_attachment(project, repo_target, attachment_id)
        self.state.set_project_last_sync(project_id, sync_now)

    def _on_comment_changed(self, data: dict) -> None:
        comment_id = str((data or {}).get("comment_id") or "")
        if not comment_id:
            return

        try:
            comment = self.client.get_comment(comment_id)
            task = self.client.get_task(str(comment["object_id"]))
            project = self.client.get_project(str(task["project_id"]))
            git_import_config = parse_git_import_config(project)
            if not git_import_config.enabled:
                return
            repo_target = self._resolve_repo_target(project, git_import_config.repo_url)
            for attachment_file in self._collect_comment_attachment_files(comment):
                attachment_id = str(attachment_file["id"])
                self._import_attachment(project, repo_target, attachment_id, task=task)
        except Exception:
            LOGGER.exception("Failed to import attachments from comment event: %s", comment_id)

    def _resolve_repo_target(self, project: dict, repo_url: str) -> RepoTarget:
        try:
            return build_repo_target(self.settings, repo_url)
        except Exception as exc:
            raise RuntimeError(
                f"Project {project.get('name', project.get('id'))} references "
                f"invalid repo_url {repo_url!r}: {exc}"
            ) from exc

    def _attachment_is_in_sync_window(
        self,
        attachment_summary: dict,
        last_sync: str,
        sync_now: str,
    ) -> bool:
        created_at = str(attachment_summary.get("created_at") or "").strip()
        if not created_at:
            return False

        created_at_dt = self._parse_timestamp(created_at)
        return self._parse_timestamp(last_sync) < created_at_dt <= self._parse_timestamp(
            sync_now
        )

    def _parse_timestamp(self, value: str) -> datetime:
        normalized_value = value.strip()
        if normalized_value.endswith("Z"):
            normalized_value = normalized_value[:-1] + "+00:00"
        parsed_value = datetime.fromisoformat(normalized_value)
        if parsed_value.tzinfo is None:
            return parsed_value.replace(tzinfo=timezone.utc)
        return parsed_value.astimezone(timezone.utc)

    def _collect_comment_attachment_files(self, comment: dict) -> list[dict]:
        attachment_files = list(comment.get("attachment_files") or [])
        for reply in comment.get("replies") or []:
            attachment_files.extend(reply.get("attachment_files") or [])
        return attachment_files

    def _import_attachment(
        self,
        project: dict,
        repo_target: RepoTarget,
        attachment_id: str,
        task: dict | None = None,
    ) -> None:
        if self.state.has_attachment(attachment_id):
            return
        if not self._begin_attachment_import(attachment_id):
            return

        attachment_file = self.client.get_attachment_file(attachment_id)
        try:
            if task is None:
                comment = self.client.get_comment(str(attachment_file["comment_id"]))
                task = self.client.get_task(str(comment["object_id"]))
            entity = self.client.get_entity(str(task["entity_id"]))
            target_path = build_attachment_target_path(entity, attachment_file)
            temp_path = self._temp_attachment_download_path(attachment_file)

            LOGGER.info("Importing attachment %s into %s", attachment_id, target_path.as_posix())
            self.client.download_attachment_file(
                attachment_id,
                str(attachment_file.get("name") or attachment_id),
                temp_path,
            )

            commit_message = self._build_attachment_commit_message(
                project,
                entity,
                attachment_file,
                target_path,
            )
            self.git_backend.import_file(repo_target, temp_path, target_path, commit_message)
            self.state.mark_attachment_imported(attachment_id)
        finally:
            self._finish_attachment_import(attachment_id)

    def _begin_attachment_import(self, attachment_id: str) -> bool:
        with self._attachments_lock:
            if attachment_id in self._attachments_in_progress:
                return False
            self._attachments_in_progress.add(attachment_id)
            return True

    def _finish_attachment_import(self, attachment_id: str) -> None:
        with self._attachments_lock:
            self._attachments_in_progress.discard(attachment_id)

    def _temp_attachment_download_path(self, attachment_file: dict) -> Path:
        extension = str(attachment_file.get("extension") or "").strip(".").lower() or "bin"
        return self.settings.tmp_root / f"{attachment_file['id']}.{extension}"

    def _build_attachment_commit_message(
        self,
        project: dict,
        entity: dict,
        attachment_file: dict,
        target_path: Path,
    ) -> str:
        project_name = project.get("code") or project.get("name") or project.get("id")
        entity_name = entity.get("name") or entity.get("id") or "entity"
        file_name = attachment_file.get("name") or attachment_file.get("id")
        return (
            f"Import attachment from Kitsu: "
            f"{project_name} / {entity_name} / {file_name} -> {target_path.as_posix()}"
        )
