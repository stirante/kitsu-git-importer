from pathlib import Path

from git_importer.state import ImportState


def test_state_persists_project_last_sync(tmp_path: Path):
    state_path = tmp_path / "state.json"
    state = ImportState.load(state_path)

    state.set_project_last_sync("project-1", "2026-03-16T10:00:00+00:00")
    state.mark_attachment_imported("attachment-1")

    reloaded = ImportState.load(state_path)

    assert reloaded.get_project_last_sync("project-1") == "2026-03-16T10:00:00+00:00"
    assert reloaded.has_attachment("attachment-1")
