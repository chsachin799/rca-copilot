"""Context management: log severity filtering, template clustering, and token budgeting."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_HEX_RE = re.compile(r"\b[0-9a-f]{7,32}\b", re.IGNORECASE)
_ORD_RE = re.compile(r"\b(?:ord|sku|trace)-[a-z0-9-]+\b", re.IGNORECASE)

SEVERITY_RANK = {"CRITICAL": 4, "ERROR": 3, "WARNING": 2, "INFO": 1}


def estimate_tokens(text: str) -> int:
    """Fast ~4-chars-per-token estimator."""
    return max(1, (len(text) + 3) // 4)


def normalize_log_template(msg: str) -> str:
    """Collapse variable IDs and numbers into stable template placeholders."""
    templated = _ORD_RE.sub("<ID>", msg)
    templated = _HEX_RE.sub("<HEX>", templated)
    templated = _NUM_RE.sub("<NUM>", templated)
    return templated.strip()


def reduce_logs(
    logs: list[dict[str, Any]],
    *,
    token_budget: int = 700,
    max_clusters: int = 12,
    enabled: bool = True,
) -> dict[str, Any]:
    """Filter, dedupe/cluster log lines by template, and trim to `token_budget`."""
    if not logs:
        return {
            "mode": "clustered" if enabled else "raw",
            "total_lines": 0,
            "approx_tokens": 0,
            "truncated": False,
            "items": [],
        }

    if not enabled:
        # Unclustered ablation baseline: keep raw log entries up to 2.5x token budget
        char_cap = max(800, token_budget * 6)
        kept: list[dict[str, Any]] = []
        total_chars = 2
        truncated = False
        for entry in logs:
            s = json.dumps(entry, default=str)
            if kept and total_chars + len(s) + 2 > char_cap:
                truncated = True
                break
            kept.append(entry)
            total_chars += len(s) + 2
        return {
            "mode": "raw",
            "total_lines": len(logs),
            "approx_tokens": estimate_tokens(json.dumps(kept, default=str)),
            "truncated": truncated,
            "items": kept,
        }

    clusters: dict[tuple[str, str, str], dict[str, Any]] = {}
    latencies: dict[tuple[str, str, str], list[float]] = defaultdict(list)

    for entry in logs:
        svc = str(entry.get("service", "unknown"))
        lvl = str(entry.get("level", "INFO")).upper()
        msg = str(entry.get("msg", ""))
        err_type = str(entry.get("error_type", ""))
        tmpl = normalize_log_template(f"{msg} {err_type}".strip())
        key = (svc, lvl, tmpl)

        if key not in clusters:
            clusters[key] = {
                "service": svc,
                "level": lvl,
                "template": tmpl,
                "count": 0,
                "sample_msg": msg[:180],
                "sample_trace_id": str(entry.get("trace_id", "-")),
                "config_version": str(entry.get("config_version", "unknown")),
            }
            if err_type:
                clusters[key]["error_type"] = err_type
        clusters[key]["count"] += 1
        if "latency_ms" in entry:
            try:
                latencies[key].append(float(entry["latency_ms"]))
            except (TypeError, ValueError):
                pass

    ranked: list[dict[str, Any]] = []
    for key, item in clusters.items():
        lats = latencies.get(key)
        if lats:
            item["max_latency_ms"] = round(max(lats), 1)
        # Prioritize ERROR/WARNING, non-generic messages, and higher latency/count
        sev = SEVERITY_RANK.get(item["level"], 1)
        non_generic = 1 if item["sample_msg"] != "request completed" else 0
        slow_bonus = 1 if item.get("max_latency_ms", 0.0) >= 800.0 else 0
        ranked.append((sev, non_generic, slow_bonus, item["count"], item))

    ranked.sort(key=lambda t: (t[0], t[1], t[2], t[3]), reverse=True)

    char_cap = max(200, token_budget * 4)
    selected: list[dict[str, Any]] = []
    total_chars = 2
    truncated = False
    for _, _, _, _, item in ranked[:max_clusters]:
        encoded = json.dumps(item, default=str)
        if selected and total_chars + len(encoded) + 2 > char_cap:
            truncated = True
            break
        selected.append(item)
        total_chars += len(encoded) + 2

    if len(ranked) > len(selected):
        truncated = True

    return {
        "mode": "clustered",
        "total_lines": len(logs),
        "approx_tokens": estimate_tokens(json.dumps(selected, default=str)),
        "truncated": truncated,
        "items": selected,
    }
