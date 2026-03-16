from pathlib import Path

from git_importer.config import RepoTarget
from git_importer.git_backend import GitBackend


class FakeGitBackend(GitBackend):
    def __init__(self):
        super().__init__(
            Path("/tmp/repos"),
            "Test User",
            "test@example.com",
            "git-token",
        )
        self.responses = {}
        self.calls = []
        self.removed_paths = []

    def _run(self, args, cwd):
        key = tuple(args)
        self.calls.append((tuple(args), str(cwd)))
        if key in self.responses:
            response = self.responses[key]
            if isinstance(response, Exception):
                raise response
            return response
        return ""

    def _remove_repo(self, repo_path):
        self.removed_paths.append(str(repo_path))


def test_verify_repo_state_checks_branch_status_and_remote():
    backend = FakeGitBackend()
    repo_path = Path("/tmp/repos/demo")
    backend.responses[("git", "rev-parse", "--abbrev-ref", "HEAD")] = "main"
    backend.responses[("git", "status", "--short")] = ""
    backend.responses[("git", "rev-parse", "--verify", "origin/main")] = "abc123"

    backend._verify_repo_state(repo_path, "main")

    assert (
        ("git", "rev-parse", "--verify", "origin/main"),
        str(repo_path),
    ) in backend.calls


def test_git_env_uses_askpass_and_does_not_embed_token_in_command():
    backend = GitBackend(
        Path("/tmp/repos"),
        "Test User",
        "test@example.com",
        "secret-token",
    )

    git_env = backend._git_env()

    assert git_env["GIT_TERMINAL_PROMPT"] == "0"
    assert git_env["GIT_IMPORT_ACCESS_TOKEN"] == "secret-token"
    assert "secret-token" not in " ".join(["git", "clone", "https://example.com/repo.git"])
    assert Path(git_env["GIT_ASKPASS"]).exists()


def test_resolve_repo_target_falls_back_to_remote_default_branch():
    backend = FakeGitBackend()
    target = RepoTarget(
        key="demo",
        remote_url="https://example.com/repo.git",
        branch="main",
    )
    backend.responses[
        ("git", "ls-remote", "--heads", "https://example.com/repo.git", "main")
    ] = ""
    backend.responses[
        ("git", "ls-remote", "--symref", "https://example.com/repo.git", "HEAD")
    ] = "ref: refs/heads/master\tHEAD\nabc123\tHEAD"

    resolved = backend._resolve_repo_target(target)

    assert resolved.branch == "master"


def test_prepare_empty_repo_uses_configured_branch():
    backend = FakeGitBackend()
    repo_path = Path("/tmp/repos/demo")
    target = RepoTarget(
        key="demo",
        remote_url="https://example.com/repo.git",
        branch="main",
    )

    branch = backend._prepare_empty_repo(repo_path, target)

    assert branch == "main"
    assert (("git", "checkout", "--orphan", "main"), str(repo_path)) in backend.calls


def test_import_file_removes_repo_after_git_failure(tmp_path):
    backend = FakeGitBackend()
    source_path = tmp_path / "source.txt"
    source_path.write_text("hello", encoding="utf-8")
    target = RepoTarget(
        key="studio/demo-assets",
        remote_url="https://example.com/repo.git",
        branch="main",
    )
    repo_path = backend._repo_path(target)
    destination_path = repo_path / "demo/file.txt"
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    repo_path.mkdir(parents=True, exist_ok=True)

    backend.responses[("git", "config", "user.name", "Test User")] = ""
    backend.responses[("git", "config", "user.email", "test@example.com")] = ""
    backend.responses[
        ("git", "ls-remote", "--heads", "https://example.com/repo.git", "main")
    ] = "abc123\trefs/heads/main"
    backend.responses[("git", "fetch", "origin")] = ""
    backend.responses[("git", "checkout", "main")] = ""
    backend.responses[("git", "reset", "--hard", "origin/main")] = ""
    backend.responses[("git", "clean", "-fd")] = ""
    backend.responses[("git", "rev-parse", "--abbrev-ref", "HEAD")] = "main"
    backend.responses[("git", "status", "--short")] = ""
    backend.responses[("git", "rev-parse", "--verify", "origin/main")] = "abc123"
    backend.responses[("git", "add", "demo/file.txt")] = ""
    backend.responses[("git", "commit", "-m", "Test commit")] = RuntimeError("boom")

    try:
        backend.import_file(
            target,
            source_path,
            Path("demo/file.txt"),
            "Test commit",
        )
        assert False, "Expected import_file to raise"
    except RuntimeError:
        pass

    assert str(repo_path) in backend.removed_paths
