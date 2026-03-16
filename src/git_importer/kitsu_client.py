from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterator

import requests


class KitsuClient:
    def __init__(self, base_url: str, api_token: str, timeout_seconds: int) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.last_server_datetime = datetime.now(timezone.utc)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {api_token}",
                "Accept": "application/json",
            }
        )

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _get(self, path: str, **kwargs) -> requests.Response:
        response = self.session.get(
            self._url(path),
            timeout=self.timeout_seconds,
            **kwargs,
        )
        response.raise_for_status()
        self._remember_server_datetime(response)
        return response

    def _remember_server_datetime(self, response: requests.Response) -> None:
        date_header = response.headers.get("Date", "").strip()
        if not date_header:
            return
        try:
            self.last_server_datetime = parsedate_to_datetime(date_header).astimezone(
                timezone.utc
            )
        except (TypeError, ValueError):
            return

    def get_server_time_marker(self) -> str:
        return self.last_server_datetime.replace(microsecond=0).isoformat()

    def list_open_projects(self) -> list[dict]:
        return self._get("/api/data/projects/open").json()

    def get_project(self, project_id: str) -> dict:
        return self._get(f"/api/data/projects/{project_id}").json()

    def iter_project_attachment_files(self, project_id: str) -> Iterator[dict]:
        page = 1
        while True:
            payload = self._get(
                f"/api/data/projects/{project_id}/attachment-files",
                params={"page": page},
            ).json()
            if isinstance(payload, dict):
                data = payload.get("data", [])
                is_more = bool(payload.get("is_more"))
            else:
                data = payload
                is_more = False

            for preview in data:
                yield preview

            if not is_more:
                break
            page += 1

    def get_attachment_file(self, attachment_file_id: str) -> dict:
        return self._get(f"/api/data/attachment-files/{attachment_file_id}").json()

    def get_comment(self, comment_id: str) -> dict:
        return self._get(f"/api/data/comments/{comment_id}").json()

    def get_task(self, task_id: str) -> dict:
        return self._get(f"/api/data/tasks/{task_id}").json()

    def get_entity(self, entity_id: str) -> dict:
        return self._get(f"/api/data/entities/{entity_id}").json()

    def get_task_type(self, task_type_id: str) -> dict:
        return self._get(f"/api/data/task-types/{task_type_id}").json()

    def download_attachment_file(
        self,
        attachment_file_id: str,
        file_name: str,
        destination_path: Path,
    ) -> None:
        path = f"/api/data/attachment-files/{attachment_file_id}/file/{file_name}"
        response = self._get(path, stream=True)
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        with destination_path.open("wb") as output_file:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    output_file.write(chunk)
