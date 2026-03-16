from __future__ import annotations

import re
from pathlib import Path


_SLUG_RE = re.compile(r"[^a-z0-9]+")
_INVALID_PATH_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def slugify(value: str, fallback: str = "unknown") -> str:
    normalized = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return normalized or fallback


def sanitize_file_name(value: str, fallback: str = "file.bin") -> str:
    sanitized = _INVALID_PATH_CHARS_RE.sub("_", (value or "").strip())
    sanitized = sanitized.rstrip(". ").strip()
    return sanitized or fallback


def build_attachment_target_path(entity: dict, attachment_file: dict) -> Path:
    task_segment = slugify(entity.get("name") or str(entity.get("id") or "task"))
    file_name = sanitize_file_name(
        attachment_file.get("name") or str(attachment_file.get("id") or ""),
    )
    return Path("assets") / task_segment / file_name
