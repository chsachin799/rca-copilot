# Evaluation Results (dev split, runs=1) — INVALID (v1, contaminated)

> **INVALID (v1, contaminated):** Every number below was produced on `evals/replay_v1_contaminated/` (Prometheus rolling-window bleed in 33/40 snapshots). Do not quote these numbers. Re-run ablations on `v2` replay snapshots.

| System | Accuracy (mean +/- std) | Faithfulness | Abstention | Recall@3 | Trajectory | Avg Latency (s) | Tokens | Requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rule_based | 0.75 +/- 0.00 | 1.00 | 1.00 | 0.61 | 1.00 | 0.064 | 0 | 0 |
| single_agent | 0.55 +/- 0.00 | 1.00 | 1.00 | 0.06 | 0.61 | 32.540 | 88837 | 74 |
| multi_no_verifier | 0.55 +/- 0.00 | 1.00 | 0.50 | 0.11 | 1.00 | 18.829 | 45433 | 56 |
| multi_verifier | 0.45 +/- 0.00 | 1.00 | 0.00 | 0.11 | 1.00 | 4.810 | 69809 | 79 |
| multi_no_rerank | 0.40 +/- 0.00 | 1.00 | 0.00 | 0.22 | 1.00 | 9.406 | 65930 | 76 |
| multi_no_context | 0.40 +/- 0.00 | 1.00 | 0.00 | 0.11 | 1.00 | 17.875 | 82489 | 82 |

## Failure Taxonomy

| System | retrieval_miss | wrong_hypothesis | tool_error | hallucinated_evidence | context_overflow | wrong_abstention |
|---|---:|---:|---:|---:|---:|---:|
| rule_based | 5 | 0 | 0 | 0 | 0 | 0 |
| single_agent | 3 | 0 | 1 | 0 | 4 | 1 |
| multi_no_verifier | 5 | 0 | 3 | 0 | 0 | 1 |
| multi_verifier | 7 | 0 | 3 | 0 | 0 | 1 |
| multi_no_rerank | 8 | 0 | 2 | 0 | 0 | 2 |
| multi_no_context | 6 | 0 | 6 | 0 | 0 | 0 |
