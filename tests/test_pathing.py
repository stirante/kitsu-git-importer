from git_importer.pathing import build_attachment_target_path


def test_build_attachment_target_path_is_deterministic():
    path = build_attachment_target_path(
        {
            "name": "Test Task",
        },
        {
            "id": "abc-123",
            "name": "layout-final.png",
        },
    )

    assert path.as_posix() == "assets/test-task/layout-final.png"
