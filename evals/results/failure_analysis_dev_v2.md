# Dev Split Failure Analysis v2 (`evals/results/failure_analysis_dev_v2.md`)

Analysis of clean pinned v2 dev run (`gemini:gemini-3.5-flash-lite`, `n=20`, `runs=1`). No LLM calls made during this analysis.

## 1. Summary Metrics (including False-Abstention Rate on 18 Answerable Scenarios)

| System | Accuracy | Answerable Correct | False-Abstention (18 answerable) | Abstention (2 unanswerable) | Faithfulness | Requests | Tokens | Req / Correct | Tok / Correct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `rule_based` | 15/20 (0.75) | 13/18 | 0/18 (0.00) | 1.00 | 1.00 | 0 | 0 | 0.00 | 0 |
| `single_agent` | 11/20 (0.55) | 9/18 | 5/18 (0.28) | 1.00 | 1.00 | 58 | 67637 | 5.27 | 6149 |
| `multi_no_verifier` | 10/20 (0.50) | 10/18 | 0/18 (0.00) | 0.00 | 1.00 | 59 | 47177 | 5.90 | 4718 |
| `multi_verifier` | 12/20 (0.60) | 10/18 | 1/18 (0.06) | 1.00 | 1.00 | 85 | 74485 | 7.08 | 6207 |
| `multi_no_rerank` | 10/20 (0.50) | 9/18 | 1/18 (0.06) | 0.50 | 1.00 | 84 | 72851 | 8.40 | 7285 |
| `multi_no_context` | 11/20 (0.55) | 9/18 | 3/18 (0.17) | 1.00 | 1.00 | 84 | 83448 | 7.64 | 7586 |

False-abstention scenarios:
- `rule_based`: none
- `single_agent`: `s05`, `s08`, `s10`, `s15`, `s20` (5/18)
- `multi_no_verifier`: none
- `multi_verifier`: `s10` (1/18)
- `multi_no_rerank`: `s10` (1/18)
- `multi_no_context`: `s06`, `s10`, `s30` (3/18)

## 2. Per-Scenario Table (All 6 Systems)

| Scenario | `rule_based` | `single_agent` | `multi_no_verifier` | `multi_verifier` | `multi_no_rerank` | `multi_no_context` |
|---|---|---|---|---|---|---|
| `s01` | OK | OK | OK | OK | OK | OK |
| `s02` | FAIL | OK | FAIL | FAIL | FAIL | FAIL |
| `s03` | FAIL | OK | OK | OK | OK | OK |
| `s04` | OK | OK | OK | OK | OK | FAIL |
| `s05` | OK | FAIL (abs) | OK | OK | FAIL | OK |
| `s06` | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL (abs) |
| `s07` | OK | FAIL | OK | OK | OK | FAIL |
| `s08` | OK | FAIL (abs) | FAIL | FAIL | FAIL | FAIL |
| `s09` | OK | OK | OK | OK | OK | OK |
| `s10` | FAIL | FAIL (abs) | FAIL | FAIL (abs) | FAIL (abs) | FAIL (abs) |
| `s14` | FAIL | OK | FAIL | FAIL | FAIL | FAIL |
| `s15` | OK | FAIL (abs) | FAIL | FAIL | FAIL | FAIL |
| `s19` | OK | OK | OK | OK | OK | OK |
| `s20` | OK | FAIL (abs) | OK | OK | OK | OK |
| `s24` | OK | OK | OK | OK | OK | OK |
| `s25` | OK | OK | OK | OK | OK | OK |
| `s29` | OK | FAIL | FAIL | FAIL | FAIL | OK |
| `s30` | OK | FAIL | FAIL | FAIL | FAIL | FAIL (abs) |
| `s37` | OK | OK | FAIL | OK | OK | OK |
| `s38` | OK | OK | FAIL | OK | OK | OK |

## 3. Discordant Scenarios

### `multi_verifier` vs `rule_based` (5 discordant)
- `s03`: `multi_verifier` **OK**, `rule_based` **FAIL**
- `s08`: `multi_verifier` **FAIL**, `rule_based` **OK**
- `s15`: `multi_verifier` **FAIL**, `rule_based` **OK**
- `s29`: `multi_verifier` **FAIL**, `rule_based` **OK**
- `s30`: `multi_verifier` **FAIL**, `rule_based` **OK**

### `multi_verifier` vs `single_agent` (5 discordant)
- `s02`: `multi_verifier` **FAIL**, `single_agent` **OK**
- `s05`: `multi_verifier` **OK**, `single_agent` **FAIL** (false abstention)
- `s07`: `multi_verifier` **OK**, `single_agent` **FAIL**
- `s14`: `multi_verifier` **FAIL**, `single_agent` **OK**
- `s20`: `multi_verifier` **OK**, `single_agent` **FAIL** (false abstention)

## 4. Faithfulness Metric Audit

In `evals/metrics.py`, `check_faithfulness` verifies that every `EvidenceItem.source_ref` matches a real artifact collected from the replay snapshot (`collect_valid_source_refs`: service names, `logs:<svc>`, `logs:<svc>:<trace_id>`, `commit:<sha>`, `alert:<id>`, `metrics:<key>`, `runbook:<ref>`).

- **Can it fail?** Yes:
  1. If a non-abstained report cites **no evidence**, it returns `faithfulness=0.0` with `hallucinated_refs=["<no_evidence_cited>"]`.
  2. If a report cites a fabricated ref (e.g. `logs:nonexistent_service:deadbeef`), `_ref_matches` returns `False` and `faithfulness` drops below `1.0`.
- **Unit test added:** `test_check_faithfulness_rejects_fabricated_claim` in `tests/test_phase4.py` verifies both fabricated `source_ref` and empty evidence cases fail `check_faithfulness`.
- **Caveat:** `_ref_matches` checks `source_ref` existence (not whether the claim summary text semantically agrees with the log/metric content), so `1.00` means zero fabricated references rather than guaranteed semantic entailment.

## 5. Status of v1 Results
- **INVALID:** v1 dev runs (archived in `evals/results/runs_v1_contaminated/` and `evals/results/failure_analysis_dev.md`) are **INVALID** due to cross-provider contamination and unpinned model failover. Use `evals/results/failure_analysis_dev_v2.md` and `evals/results/ablation_dev.{md,json}` (v2) only.
