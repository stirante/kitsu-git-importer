from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from git_importer.config import RepoTarget


LOGGER = logging.getLogger(__name__)


class GitBackend:
    def __init__(
        self,
        repos_root: Path,
        user_name: str,
        user_email: str,
        access_token: str,
    ) -> None:
        self.repos_root = repos_root
        self.user_name = user_name
        self.user_email = user_email
        self.access_token = access_token
        self._askpass_path = self._create_askpass_script()

    def _create_askpass_script(self) -> str:
        script_fd, script_path = tempfile.mkstemp(
            prefix="git-importer-askpass-",
            suffix=".sh",
        )
        os.close(script_fd)
        Path(script_path).write_text(
            "#!/bin/sh\n"
            'case "$1" in\n'
            '  *Username*) printf "%s" "x-access-token" ;;\n'
            '  *Password*) printf "%s" "$GIT_IMPORT_ACCESS_TOKEN" ;;\n'
            '  *) printf "%s" "$GIT_IMPORT_ACCESS_TOKEN" ;;\n'
            "esac\n",
            encoding="utf-8",
        )
        os.chmod(script_path, 0o700)
        return script_path

    def _git_env(self) -> dict[str, str]:
        return {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": self._askpass_path,
            "GIT_IMPORT_ACCESS_TOKEN": self.access_token,
        }

    def _run(self, args: list[str], cwd: Path) -> str:
        command = ["git", *args[1:]]
        result = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
            env=self._git_env(),
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Git command failed: {' '.join(command)}\n{result.stderr.strip()}"
            )
        return result.stdout.strip()

    def _repo_path(self, target: RepoTarget) -> Path:
        repo_dir_name = target.key.replace("/", "__").replace(":", "__")
        return self.repos_root / repo_dir_name

    def _resolve_repo_target(self, target: RepoTarget) -> RepoTarget:
        configured_branch = target.branch.strip() or "main"
        branch_probe = self._run(
            [
                "git",
                "ls-remote",
                "--heads",
                target.remote_url,
                configured_branch,
            ],
            cwd=self.repos_root,
        )
        if branch_probe.strip():
            return RepoTarget(
                key=target.key,
                remote_url=target.remote_url,
                branch=configured_branch,
            )

        head_probe = self._run(
            ["git", "ls-remote", "--symref", target.remote_url, "HEAD"],
            cwd=self.repos_root,
        )
        match = re.search(r"refs/heads/(?P<branch>[^\s]+)\s+HEAD", head_probe)
        if not match:
            return RepoTarget(
                key=target.key,
                remote_url=target.remote_url,
                branch="",
            )

        return RepoTarget(
            key=target.key,
            remote_url=target.remote_url,
            branch=match.group("branch"),
        )

    def _branch_for_repo(self, repo_path: Path, target: RepoTarget) -> str:
        if target.branch:
            return target.branch
        try:
            return self._run(
                ["git", "symbolic-ref", "--short", "HEAD"],
                cwd=repo_path,
            )
        except RuntimeError:
            return self._run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                cwd=repo_path,
            )

    def _repo_has_commits(self, repo_path: Path) -> bool:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            check=False,
            env=self._git_env(),
        )
        return result.returncode == 0

    def _prepare_empty_repo(self, repo_path: Path, target: RepoTarget) -> str:
        branch = target.branch or "main"
        self._run(["git", "checkout", "--orphan", branch], cwd=repo_path)
        return branch

    def _remove_repo(self, repo_path: Path) -> None:
        if repo_path.exists():
            shutil.rmtree(repo_path)

    def _clone_repo(self, target: RepoTarget, repo_path: Path) -> Path:
        self._remove_repo(repo_path)
        clone_args = ["git", "clone"]
        if target.branch:
            clone_args.extend(["--branch", target.branch])
        clone_args.extend([target.remote_url, str(repo_path)])
        try:
            self._run(clone_args, cwd=self.repos_root)
        except RuntimeError:
            if not target.branch:
                raise
            self._run(
                ["git", "clone", target.remote_url, str(repo_path)],
                cwd=self.repos_root,
        )
        self._run(["git", "config", "user.name", self.user_name], cwd=repo_path)
        self._run(["git", "config", "user.email", self.user_email], cwd=repo_path)
        if self._repo_has_commits(repo_path):
            self._verify_repo_state(repo_path, self._branch_for_repo(repo_path, target))
        else:
            self._prepare_empty_repo(repo_path, target)
        return repo_path

    def _verify_repo_state(self, repo_path: Path, branch: str) -> None:
        current_branch = self._run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path
        )
        if current_branch != branch:
            raise RuntimeError(
                f"Repository is on branch {current_branch!r}, expected {branch!r}"
            )

        status = self._run(["git", "status", "--short"], cwd=repo_path)
        if status:
            raise RuntimeError("Repository is not clean after git operation")

        self._run(
            ["git", "rev-parse", "--verify", f"origin/{branch}"],
            cwd=repo_path,
        )

    def ensure_repo(self, target: RepoTarget) -> Path:
        self.repos_root.mkdir(parents=True, exist_ok=True)
        resolved_target = self._resolve_repo_target(target)
        repo_path = self._repo_path(resolved_target)
        if not repo_path.exists():
            return self._clone_repo(resolved_target, repo_path)

        try:
            self._run(["git", "config", "user.name", self.user_name], cwd=repo_path)
            self._run(["git", "config", "user.email", self.user_email], cwd=repo_path)
            if not self._repo_has_commits(repo_path):
                self._prepare_empty_repo(repo_path, resolved_target)
                return repo_path

            active_branch = self._branch_for_repo(repo_path, resolved_target)
            self._run(["git", "fetch", "origin"], cwd=repo_path)
            self._run(["git", "checkout", active_branch], cwd=repo_path)
            self._run(
                ["git", "reset", "--hard", f"origin/{active_branch}"],
                cwd=repo_path,
            )
            self._run(["git", "clean", "-fd"], cwd=repo_path)
            self._verify_repo_state(repo_path, active_branch)
            return repo_path
        except Exception:
            LOGGER.exception(
                "Git repository validation failed for %s, recloning from scratch",
                resolved_target.key,
            )
            return self._clone_repo(resolved_target, repo_path)

    def import_file(
        self,
        target: RepoTarget,
        source_path: Path,
        destination_relative_path: Path,
        commit_message: str,
    ) -> str:
        resolved_target = self._resolve_repo_target(target)
        repo_path = self.ensure_repo(resolved_target)
        active_branch = self._branch_for_repo(repo_path, resolved_target)
        destination_path = repo_path / destination_relative_path
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination_path)

        try:
            self._run(["git", "add", str(destination_relative_path)], cwd=repo_path)

            diff_result = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                check=False,
                env=self._git_env(),
            )
            if diff_result.returncode == 0:
                self._verify_repo_state(repo_path, active_branch)
                return "unchanged"

            self._run(["git", "commit", "-m", commit_message], cwd=repo_path)
            self._run(["git", "push", "origin", active_branch], cwd=repo_path)
            self._run(["git", "fetch", "origin"], cwd=repo_path)
            local_head = self._run(["git", "rev-parse", "HEAD"], cwd=repo_path)
            remote_head = self._run(
                ["git", "rev-parse", f"origin/{active_branch}"], cwd=repo_path
            )
            if local_head != remote_head:
                raise RuntimeError(
                    "Push finished but local HEAD does not match remote branch HEAD"
                )
            self._verify_repo_state(repo_path, active_branch)
            return local_head
        except Exception:
            LOGGER.exception(
                "Git import failed for %s, removing local clone for a clean retry next time",
                resolved_target.key,
            )
            self._remove_repo(repo_path)
            raise
