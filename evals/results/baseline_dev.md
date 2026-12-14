# Evaluation Results (dev split, runs=1)

| System | Accuracy (mean +/- std) | Faithfulness | Abstention | Recall@3 | Trajectory | Avg Latency (s) | Tokens | Requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rule_based | 0.75 +/- 0.00 | 1.00 | 1.00 | 0.61 | 1.00 | 0.064 | 0 | 0 |
| single_agent | 0.55 +/- 0.00 | 1.00 | 1.00 | 0.06 | 0.61 | 32.540 | 88837 | 74 |

## Failure Taxonomy

| System | retrieval_miss | wrong_hypothesis | tool_error | hallucinated_evidence | context_overflow | wrong_abstention |
|---|---:|---:|---:|---:|---:|---:|
| rule_based | 5 | 0 | 0 | 0 | 0 | 0 |
| single_agent | 3 | 0 | 1 | 0 | 4 | 1 |
