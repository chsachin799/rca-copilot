# Interview & Architecture Notes

## System Architecture
- **Observability MCP Server (`mcp_servers/observability_mcp/`):** Read-only stdio MCP server exposing `query_logs`, `get_metrics`, `get_traces`, `list_recent_changes`, and `list_alerts` over both live (DuckDB + Prometheus + git) and offline replay backends.
- **Hybrid RAG (`rag/`):** Combines deterministic TF-IDF / optional ONNX `FastEmbedEmbedder` with `BM25Okapi`, Reciprocal Rank Fusion (RRF), and zero-torch `LightReranker` over 30 markdown runbooks/incidents.
- **Multi-Agent Graph (`agents/graph.py`):** LangGraph workflow with Triage, Logs/Metrics, Hypothesis, and Verifier nodes, bounded by `agents/context.py` token budgets and `agents/tracing.py` JSONL tracing.
- **Security & Approval (`agents/security.py`, `agents/actions.py`):** Untrusted tool outputs are sanitized and wrapped in `<untrusted_tool_output>` tags; write tools are blocked by `enforce_tool_allowlist`; post-RCA actions (Slack/GitHub) require explicit human `approved` state in `ApprovalStore`.

## Key Measured Results
- **Retrieval:** `LightReranker` lifted `dev` R@1 from 0.40 to 0.70 (fixed) and R@3 from 0.60 to 0.85 (heading-aware).
- **Baselines (`dev`, n=20):** `rule_based` (0.75 accuracy, 1.00 faithfulness) vs `single_agent` (0.55 accuracy, 1.00 faithfulness).
- **Security:** Prompt-injection Attack Success Rate dropped from 100% (10/10) undefended to 0% (0/10) defended.
- **Multi-agent ablations:** *Pending ablation results.*
