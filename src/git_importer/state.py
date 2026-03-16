from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ImportState:
    path: Path
    imported_preview_ids: set[str]
    imported_attachment_ids: set[str]
    project_last_syncs: dict[str, str]

    @classmethod
    def load(cls, path: Path) -> "ImportState":
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            preview_ids = set(data.get("imported_preview_ids", []))
            attachment_ids = set(data.get("imported_attachment_ids", []))
            project_last_syncs = {
                str(project_id): str(timestamp)
                for project_id, timestamp in (data.get("project_last_syncs") or {}).items()
                if str(timestamp).strip()
            }
        else:
            preview_ids = set()
            attachment_ids = set()
            project_last_syncs = {}
        return cls(
            path=path,
            imported_preview_ids=preview_ids,
            imported_attachment_ids=attachment_ids,
            project_last_syncs=project_last_syncs,
        )

    def has_preview(self, preview_id: str) -> bool:
        return preview_id in self.imported_preview_ids

    def has_attachment(self, attachment_id: str) -> bool:
        return attachment_id in self.imported_attachment_ids

    def get_project_last_sync(self, project_id: str) -> str | None:
        return self.project_last_syncs.get(project_id)

    def set_project_last_sync(self, project_id: str, timestamp: str) -> None:
        self.project_last_syncs[project_id] = timestamp
        self.save()

    def mark_imported(self, preview_id: str) -> None:
        self.imported_preview_ids.add(preview_id)
        self.save()

    def mark_attachment_imported(self, attachment_id: str) -> None:
        self.imported_attachment_ids.add(attachment_id)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "imported_preview_ids": sorted(self.imported_preview_ids),
            "imported_attachment_ids": sorted(self.imported_attachment_ids),
            "project_last_syncs": dict(sorted(self.project_last_syncs.items())),
        }
        temp_path = self.path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temp_path.replace(self.path)
