"""Idempotent initializer for the runtime config git repo (demo_app/config_repo/)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_FILE = REPO_ROOT / "demo_app" / "config_template" / "services.yaml"
DEFAULT_CONFIG_REPO = REPO_ROOT / "demo_app" / "config_repo"


def _run_git(repo_dir: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def init_config_repo(
    config_repo: Path = DEFAULT_CONFIG_REPO,
    template_file: Path = TEMPLATE_FILE,
) -> Path:
    """Create and initialize demo_app/config_repo/ idempotently."""
    config_repo.mkdir(parents=True, exist_ok=True)
    git_dir = config_repo / ".git"
    target_file = config_repo / "services.yaml"

    if not git_dir.exists():
        _run_git(config_repo, "init", "-b", "main")
        _run_git(config_repo, "config", "user.name", "rca-config-bot")
        _run_git(config_repo, "config", "user.email", "config-bot@rca-copilot.local")

    if not target_file.exists():
        shutil.copy2(template_file, target_file)

    # Ensure at least one commit exists
    has_commit = (
        subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=config_repo,
            capture_output=True,
            text=True,
        ).returncode
        == 0
    )
    if not has_commit:
        _run_git(config_repo, "add", "services.yaml")
        _run_git(config_repo, "commit", "-m", "chore(config): initial baseline services.yaml")

    return config_repo


if __name__ == "__main__":
    path = init_config_repo()
    sha = _run_git(path, "rev-parse", "--short", "HEAD")
    print(f"Config repo ready at {path} (HEAD={sha})")
