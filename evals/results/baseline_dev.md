# Evaluation Results (dev split, runs=1) — INVALID (v1, contaminated)

> **INVALID (v1, contaminated):** Every number below was produced on `evals/replay_v1_contaminated/` (Prometheus rolling-window bleed in 33/40 snapshots). Do not quote these numbers. Re-run baselines on `v2` replay snapshots.

| System | Accuracy (mean +/- std) | Faithfulness | Abstention | Recall@3 | Trajectory | Avg Latency (s) | Tokens | Requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rule_based | 0.75 +/- 0.00 | 1.00 | 1.00 | 0.61 | 1.00 | 0.064 | 0 | 0 |

## Failure Taxonomy

| System | retrieval_miss | wrong_hypothesis | tool_error | hallucinated_evidence | context_overflow | wrong_abstention |
|---|---:|---:|---:|---:|---:|---:|
| rule_based | 5 | 0 | 0 | 0 | 0 | 0 |
