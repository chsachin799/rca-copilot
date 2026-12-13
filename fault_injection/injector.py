"""Fault injector CLI: inject <scenario_id> / revert <scenario_id>."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from scripts.init_config_repo import init_config_repo

REPO_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = REPO_ROOT / "fault_injection" / "scenarios"
TEMPLATE_FILE = REPO_ROOT / "demo_app" / "config_template" / "services.yaml"
DEFAULT_CONFIG_REPO = REPO_ROOT / "demo_app" / "config_repo"
DEFAULT_RUNS_DIR = REPO_ROOT / "data" / "runs"


def _run_git(repo_dir: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def load_scenario(scenario_id: str, scenarios_dir: Path = SCENARIOS_DIR) -> dict[str, Any]:
    path = scenarios_dir / f"{scenario_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Scenario not found: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _set_nested_key(data: dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur = data
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def _build_inject_commit_message(scenario_id: str, scenario: dict[str, Any]) -> str:
    """Create a realistic config commit message without leaking non-commit fault labels."""
    svc = scenario.get("affected_service") or scenario["service"]
    fault_type = scenario.get("fault_type", "")
    if scenario.get("expected_commit"):
        if fault_type == "bad_deploy":
            return f"deploy({svc}): update {svc} dependency endpoint and release config"
        return f"chore(config): update {svc} runtime config"
    return f"chore(sim): apply runtime condition {scenario_id}"


def inject_scenario(
    scenario_id: str,
    *,
    scenarios_dir: Path = SCENARIOS_DIR,
    config_repo: Path = DEFAULT_CONFIG_REPO,
    template_file: Path = TEMPLATE_FILE,
    runs_dir: Path = DEFAULT_RUNS_DIR,
) -> dict[str, Any]:
    """Apply scenario fault switches, commit to config_repo, and save run record."""
    scenario = load_scenario(scenario_id, scenarios_dir=scenarios_dir)
    init_config_repo(config_repo=config_repo, template_file=template_file)

    changes = scenario.get("injected_change") or {}
    if changes:
        services_yaml = config_repo / "services.yaml"
        cfg = yaml.safe_load(services_yaml.read_text(encoding="utf-8")) or {}
        for dotted_key, val in changes.items():
            _set_nested_key(cfg, dotted_key, val)

        services_yaml.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        commit_msg = _build_inject_commit_message(scenario_id, scenario)
        _run_git(config_repo, "add", "services.yaml")
        _run_git(
            config_repo,
            "commit",
            "--allow-empty",
            "-m",
            commit_msg,
        )
    sha = _run_git(config_repo, "rev-parse", "--short", "HEAD")

    affected_service = scenario.get("affected_service") or scenario["service"]
    runs_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "scenario_id": scenario_id,
        "status": "injected",
        "injected_at": datetime.now(UTC).isoformat(),
        "reverted_at": None,
        "config_commit_sha": sha,
        "expected_root_cause": scenario["expected_root_cause"],
        "root_cause_category": scenario["root_cause_category"],
        "affected_service": affected_service,
        "expected_runbook": scenario.get("expected_runbook") or scenario.get("expected_runbook_id"),
        "expected_commit": bool(scenario.get("expected_commit", False)),
        "abstain_expected": bool(scenario.get("abstain_expected", False)),
        "alert_name": scenario["alert_name"],
    }
    (runs_dir / f"{scenario_id}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def revert_scenario(
    scenario_id: str,
    *,
    scenarios_dir: Path = SCENARIOS_DIR,
    config_repo: Path = DEFAULT_CONFIG_REPO,
    template_file: Path = TEMPLATE_FILE,
    runs_dir: Path = DEFAULT_RUNS_DIR,
) -> dict[str, Any]:
    """Restore baseline services.yaml, commit revert to config_repo, and update run record."""
    scenario = load_scenario(scenario_id, scenarios_dir=scenarios_dir)
    init_config_repo(config_repo=config_repo, template_file=template_file)

    changes = scenario.get("injected_change") or {}
    if changes:
        services_yaml = config_repo / "services.yaml"
        shutil.copy2(template_file, services_yaml)
        _run_git(config_repo, "add", "services.yaml")
        _run_git(
            config_repo,
            "commit",
            "--allow-empty",
            "-m",
            f"fault(revert): {scenario_id}",
        )
    sha = _run_git(config_repo, "rev-parse", "--short", "HEAD")

    runs_dir.mkdir(parents=True, exist_ok=True)
    run_file = runs_dir / f"{scenario_id}.json"
    record: dict[str, Any] = {}
    if run_file.exists():
        record = json.loads(run_file.read_text(encoding="utf-8"))
    record.update(
        {
            "scenario_id": scenario_id,
            "status": "reverted",
            "reverted_at": datetime.now(UTC).isoformat(),
            "revert_commit_sha": sha,
            "expected_root_cause": scenario["expected_root_cause"],
            "affected_service": scenario.get("affected_service") or scenario["service"],
        }
    )
    run_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="RCA Copilot fault injector CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("inject", "revert"):
        p = sub.add_parser(cmd)
        p.add_argument("scenario_id", help="Scenario ID, e.g. s01")

    args = parser.parse_args()
    if args.command == "inject":
        rec = inject_scenario(args.scenario_id)
        print(f"Injected {args.scenario_id} (commit={rec['config_commit_sha']})")
    else:
        rec = revert_scenario(args.scenario_id)
        print(f"Reverted {args.scenario_id} (commit={rec['revert_commit_sha']})")


if __name__ == "__main__":
    main()
