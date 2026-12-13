"""Baseline A: deterministic rule-based RCA system (zero LLM calls)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from agents.state import EvidenceItem, RCAReport, RootCauseCategory
from mcp_servers.observability_mcp import (
    get_metrics,
    get_traces,
    list_alerts,
    list_recent_changes,
    query_logs,
)
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever

SERVICES = ("payment", "inventory", "checkout", "gateway")


@dataclass
class AgentRunResult:
    """Standard output returned by baselines and multi-agent pipelines for eval scoring."""

    report: RCAReport
    retrieved_docs: list[str] = field(default_factory=list)
    retrieved_refs: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    tokens: int = 0
    requests: int = 0
    errors: list[str] = field(default_factory=list)


def _metric_val(series_list: list[dict[str, Any]], service: str) -> float:
    for item in series_list:
        svc = (item.get("metric") or {}).get("service")
        if svc == service:
            raw = item.get("value")
            if isinstance(raw, list) and len(raw) >= 2:
                try:
                    val = float(raw[1])
                    return 0.0 if val != val else val  # guard NaN
                except (TypeError, ValueError):
                    return 0.0
    return 0.0


def run_rule_based(
    scenario_id: str,
    *,
    retriever: HybridRetriever | None = None,
) -> AgentRunResult:
    """Investigate an incident deterministically using rules over MCP tools + RAG."""
    rag = retriever or HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")
    tool_calls: list[str] = []

    alerts_res = list_alerts(limit=5, scenario_id=scenario_id)
    tool_calls.append("list_alerts")
    err_logs_res = query_logs(service="all", level="ERROR", limit=50, scenario_id=scenario_id)
    tool_calls.append("query_logs")
    warn_logs_res = query_logs(service="all", level="WARNING", limit=20, scenario_id=scenario_id)
    tool_calls.append("query_logs")
    err_rate_res = get_metrics(promql="error_rate", service="all", scenario_id=scenario_id)
    tool_calls.append("get_metrics")
    p95_res = get_metrics(promql="p95_latency", service="all", scenario_id=scenario_id)
    tool_calls.append("get_metrics")
    mem_res = get_metrics(
        promql="simulated_memory_leak_bytes",
        service="all",
        scenario_id=scenario_id,
    )
    tool_calls.append("get_metrics")
    traces_res = get_traces(service="all", min_duration_ms=500.0, limit=15, scenario_id=scenario_id)
    tool_calls.append("get_traces")
    changes_res = list_recent_changes(limit=5, scenario_id=scenario_id)
    tool_calls.append("list_recent_changes")

    err_items = err_logs_res["items"]
    warn_items = warn_logs_res["items"]
    changes = changes_res["items"]
    alerts = alerts_res["items"]

    alert_name = "UnknownAlert"
    alert_id = "alert:unknown"
    if alerts:
        alert_id = str(alerts[0].get("alert_id") or "alert:unknown")
        labels = alerts[0].get("payload", {}).get("commonLabels", {})
        alert_name = str(labels.get("alertname") or alert_name)

    err_series = [
        i for i in err_rate_res["items"] if i.get("metric_group") == "error_rate_by_service"
    ]
    p95_series = [
        i for i in p95_res["items"] if i.get("metric_group") == "p95_latency_seconds_by_service"
    ]
    mem_series = [
        i for i in mem_res["items"] if i.get("metric_group") == "simulated_memory_leak_bytes"
    ]

    # Detect memory leak or latency from INFO logs if no ERROR logs fired (e.g. slow_dependency)
    all_logs_res = query_logs(service="all", limit=50, scenario_id=scenario_id)
    tool_calls.append("query_logs")
    max_svc_latency: dict[str, float] = Counter()
    for entry in all_logs_res["items"]:
        svc = str(entry.get("service", ""))
        if svc in SERVICES and "latency_ms" in entry:
            max_svc_latency[svc] = max(max_svc_latency[svc], float(entry["latency_ms"]))

    latest_commit = changes[0] if changes else {}
    commit_msg = str(latest_commit.get("message", ""))
    commit_diff = str(latest_commit.get("diff", ""))
    has_recent_config_change = bool(
        commit_diff and not commit_msg.startswith("chore(config): initial")
    )

    # Abstain when logs, latency, and config diff are all clean
    slow_svcs = [
        s for s in ("payment", "inventory", "checkout", "gateway") if max_svc_latency[s] > 750.0
    ]
    if not err_items and not warn_items and not slow_svcs and not has_recent_config_change:
        return AgentRunResult(
            report=RCAReport(
                incident_id=scenario_id,
                root_cause=(
                    "Insufficient evidence: logs, metrics, and config history show healthy traffic."
                ),
                category=RootCauseCategory.UNKNOWN,
                affected_service="unknown",
                evidence=[
                    EvidenceItem(
                        source_type="alert",
                        source_ref=alert_id,
                        summary=f"Received {alert_name} without corroborating errors or latency.",
                    )
                ],
                suggested_fix=(
                    "Abstain and collect ingress/load-balancer or external network telemetry."
                ),
                confidence=0.2,
                abstained=True,
                checked_sources=[
                    "list_alerts",
                    "query_logs",
                    "get_metrics",
                    "get_traces",
                    "list_recent_changes",
                ],
            ),
            tool_calls=tool_calls,
        )

    # Pick affected service: prefer deepest service showing primary fault signal
    svc_err_counts: Counter[str] = Counter(str(e.get("service", "")) for e in err_items)
    leaking_svcs = [s for s in SERVICES if _metric_val(mem_series, s) > 0]
    warn_leak_svcs = [
        str(w.get("service", ""))
        for w in warn_items
        if "memory leak" in str(w.get("msg", "")).lower()
    ]

    affected_service = "checkout"
    if leaking_svcs:
        affected_service = leaking_svcs[0]
    elif warn_leak_svcs:
        affected_service = warn_leak_svcs[0]
    else:
        # Prefer leaf services with direct errors over upstream proxy 502s
        direct_err_svcs = [
            s
            for s in ("payment", "inventory", "checkout", "gateway")
            if any(
                e.get("service") == s and e.get("msg") != "request completed"
                for e in err_items
            )
        ]
        # Exclude gateway/checkout generic 502s if a deeper service has errors
        non_proxy = [
            s
            for s in direct_err_svcs
            if not all(
                "Downstream" in str(e.get("msg", "")) or "unreachable" in str(e.get("msg", ""))
                for e in err_items
                if e.get("service") == s and e.get("msg") != "request completed"
            )
        ]
        if non_proxy:
            affected_service = non_proxy[0]
        elif direct_err_svcs:
            affected_service = direct_err_svcs[0]
        elif slow_svcs:
            affected_service = slow_svcs[0]
        elif svc_err_counts:
            affected_service = svc_err_counts.most_common(1)[0][0]

    # Map observable signals to RootCauseCategory
    svc_logs_text = " ".join(
        str(e.get("msg", "")) + " " + str(e.get("error_type", ""))
        for e in (err_items + warn_items)
        if e.get("service") == affected_service
    ).lower()

    category = RootCauseCategory.DEPENDENCY_ERRORS
    if "db pool exhausted" in svc_logs_text or "pooltimeout" in svc_logs_text:
        category = RootCauseCategory.DB_POOL_EXHAUSTION
    elif "servicedownerror" in svc_logs_text or "simulated crash" in svc_logs_text:
        category = RootCauseCategory.SERVICE_DOWN
    elif "memory leak" in svc_logs_text or "memoryexhaustederror" in svc_logs_text or leaking_svcs:
        category = RootCauseCategory.MEMORY_LEAK
    elif (
        "no address associated with hostname" in svc_logs_text
        or "baddependencyerror" in svc_logs_text
        or commit_msg.startswith("deploy(")
    ):
        category = RootCauseCategory.BAD_DEPLOY
    elif commit_msg.startswith("chore(config):"):
        category = RootCauseCategory.BAD_CONFIG_COMMIT
    elif slow_svcs and not err_items:
        category = RootCauseCategory.SLOW_DEPENDENCY
    elif max_svc_latency[affected_service] >= 3000.0 and svc_err_counts[affected_service] > 0:
        category = RootCauseCategory.RESOURCE_SATURATION
    elif (
        _metric_val(p95_series, affected_service) > 0.8
        and _metric_val(err_series, affected_service) < 0.1
    ):
        category = RootCauseCategory.SLOW_DEPENDENCY

    # Search RAG runbooks with observable symptom query
    rag_query = f"{alert_name} {affected_service} {category.value} {svc_logs_text[:180]}"
    hits = rag.search(rag_query, top_k=5, mode="hybrid", use_reranker=True, doc_type="runbook")
    tool_calls.append("search_knowledge")

    retrieved_docs: list[str] = []
    retrieved_refs: list[str] = []
    for h in hits:
        if h.chunk.doc_id not in retrieved_docs:
            retrieved_docs.append(h.chunk.doc_id)
        retrieved_refs.append(h.chunk.chunk_id)
        retrieved_refs.append(h.chunk.doc_id)

    evidence: list[EvidenceItem] = []
    # Cite first real error/warning trace from affected service
    for entry in err_items + warn_items + all_logs_res["items"]:
        if entry.get("service") == affected_service:
            tid = str(entry.get("trace_id", "-"))
            ref = f"{affected_service}:{tid}" if tid != "-" else f"logs:{affected_service}"
            evidence.append(
                EvidenceItem(
                    source_type="logs",
                    source_ref=ref,
                    summary=f"{entry.get('level')}: {entry.get('msg')}",
                )
            )
            break

    if has_recent_config_change and latest_commit.get("sha"):
        evidence.append(
            EvidenceItem(
                source_type="commit",
                source_ref=f"commit:{latest_commit['sha']}",
                summary=f"Recent commit {latest_commit['sha']}: {commit_msg}",
            )
        )
    if hits:
        evidence.append(
            EvidenceItem(
                source_type="runbook",
                source_ref=f"runbook:{hits[0].chunk.doc_id}",
                summary=f"Matched runbook {hits[0].chunk.doc_id} ({hits[0].chunk.heading}).",
            )
        )
    if not evidence:
        evidence.append(
            EvidenceItem(
                source_type="alert",
                source_ref=alert_id,
                summary=f"Alert {alert_name} observed on {affected_service}.",
            )
        )

    # Also ensure traces_res was used cleanly
    if traces_res["items"]:
        top_trace = traces_res["items"][0]
        evidence.append(
            EvidenceItem(
                source_type="traces",
                source_ref=str(top_trace["trace_id"]),
                summary=(
                    f"Trace {top_trace['trace_id']} spanned {top_trace['services']} "
                    f"({top_trace['duration_ms']} ms)."
                ),
            )
        )

    return AgentRunResult(
        report=RCAReport(
            incident_id=scenario_id,
            root_cause=f"Rule-based RCA identified {category.value} on {affected_service}.",
            category=category,
            affected_service=affected_service,
            evidence=evidence,
            suggested_fix=(
                f"Apply remediation per {retrieved_docs[0] if retrieved_docs else 'runbook'}."
            ),
            confidence=0.75,
            abstained=False,
            checked_sources=[
                "list_alerts",
                "query_logs",
                "get_metrics",
                "get_traces",
                "list_recent_changes",
                "search_knowledge",
            ],
        ),
        retrieved_docs=retrieved_docs,
        retrieved_refs=retrieved_refs,
        tool_calls=tool_calls,
    )
