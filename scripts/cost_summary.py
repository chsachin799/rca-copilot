"""Summarize token, request, market-price estimate ($0 actual), and latency across eval runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "evals" / "results"


def summarize_costs(results_dir: Path = RESULTS_DIR) -> list[dict[str, Any]]:
    """Aggregate metrics from saved eval JSON files (dev/test ablations & baselines)."""
    rows: list[dict[str, Any]] = []
    for fname in ("baseline_dev.json", "ablation_dev.json", "final_test.json"):
        path = results_dir / fname
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for s in data.get("summaries") or []:
            toks = int(s.get("total_tokens", 0))
            # Illustrative market-rate reference ($0.60 / 1M blended tokens); actual spend is $0
            would_cost = round((toks / 1_000_000) * 0.60, 4)
            rows.append(
                {
                    "source": fname,
                    "system": s["system"],
                    "split": s["split"],
                    "runs": s["runs"],
                    "accuracy": s["accuracy_mean"],
                    "avg_latency_s": s["avg_latency_s"],
                    "total_tokens": toks,
                    "total_requests": s["total_requests"],
                    "actual_usd": 0.0,
                    "would_cost_market_est_usd": would_cost,
                }
            )
    return rows


if __name__ == "__main__":
    summary = summarize_costs()
    print(
        "Source | System | Split | Acc | AvgLat(s) | Tokens | Reqs | ActualUSD | MarketEstUSD"
    )
    for r in summary:
        print(
            f"{r['source']} | {r['system']} | {r['split']} | {r['accuracy']:.2f} | "
            f"{r['avg_latency_s']:.3f} | {r['total_tokens']} | {r['total_requests']} | "
            f"$0.00 | ${r['would_cost_market_est_usd']:.4f}"
        )
