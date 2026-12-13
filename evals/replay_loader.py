"""Offline loader for compressed replay snapshots in evals/replay/ (no Docker required)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPLAY_DIR = REPO_ROOT / "evals" / "replay"
DEFAULT_SPLITS_FILE = REPO_ROOT / "evals" / "splits.yaml"


class ReplayGroundTruth(BaseModel):
    """Ground-truth metadata stored inside each recorded incident snapshot."""

    scenario_id: str
    fault_type: str
    affected_service: str
    expected_root_cause: str
    root_cause_category: str
    expected_runbook: str
    expected_commit: bool
    abstain_expected: bool = False
    alert_name: str
    difficulty: str
    config_commit_sha: str
    injected_change: dict[str, Any] = Field(default_factory=dict)


class ReplaySnapshot(BaseModel):
    """Self-contained recorded incident snapshot for offline MCP/eval replay."""

    scenario_id: str
    recorded_at: str
    window: dict[str, str]
    ground_truth: ReplayGroundTruth
    alert: dict[str, Any]
    logs: dict[str, list[dict[str, Any]]]
    metrics: dict[str, Any]
    commits: list[dict[str, Any]] = Field(default_factory=list)


def load_replay_snapshot(
    scenario_id: str,
    replay_dir: Path = DEFAULT_REPLAY_DIR,
) -> ReplaySnapshot:
    """Load and validate a compressed <scenario_id>.json.gz snapshot."""
    path = replay_dir / f"{scenario_id}.json.gz"
    if not path.exists():
        raise FileNotFoundError(f"Replay snapshot not found: {path}")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        raw = json.load(fh)
    return ReplaySnapshot.model_validate(raw)


def list_replay_scenarios(replay_dir: Path = DEFAULT_REPLAY_DIR) -> list[str]:
    """Return sorted scenario IDs available in evals/replay/."""
    if not replay_dir.exists():
        return []
    return sorted(p.name[: -len(".json.gz")] for p in replay_dir.glob("*.json.gz"))


def load_split(
    split: str,
    splits_file: Path = DEFAULT_SPLITS_FILE,
) -> list[str]:
    """Load 'dev' or 'test' scenario IDs from evals/splits.yaml."""
    if split not in ("dev", "test"):
        raise ValueError(f"Invalid split '{split}'; expected 'dev' or 'test'")
    data = yaml.safe_load(splits_file.read_text(encoding="utf-8")) or {}
    return list(data.get(split) or [])
