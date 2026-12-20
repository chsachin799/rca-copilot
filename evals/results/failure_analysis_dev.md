# [INVALID — v1 contaminated] Dev Split Failure Analysis (`evals/results/failure_analysis_dev.md`)

> **WARNING — INVALID:** These v1 results are contaminated (cross-provider/unpinned failover, archived in `evals/results/runs_v1_contaminated/`). Do not cite or use for decisions. See `evals/results/failure_analysis_dev_v2.md` for the clean pinned v2 analysis.

Analysis of `evals/results/ablation_dev.{md,json}`, `evals/results/runs/*_dev_*_r1.json`, `.cache/llm_cache.jsonl`, and `agents/graph.py`.

## 1. Per-Scenario Table (`rule_based`, `single_agent`, `multi_verifier` on `dev`, `n=20`)

> **Provider/Model note:** `evals/results/runs/*_dev_*_r1.json` does not record which provider/model answered each individual scenario. Aggregate provider/model counts from `.cache/llm_cache.jsonl` are reported in Section 5.

| Scenario | True Category | `rule_based` Pred (OK / Abstain) | `single_agent` Pred (OK / Abstain) | `multi_verifier` Pred (OK / Abstain) |
|---|---|---|---|---|
| `s01` | `db_pool_exhaustion` | `db_pool_exhaustion` (1 / No) | `db_pool_exhaustion` (1 / No) | `db_pool_exhaustion` (1 / No) |
| `s02` | `bad_config_commit` | `db_pool_exhaustion` (0 / No) | `db_pool_exhaustion` (0 / No) | `db_pool_exhaustion` (0 / No) |
| `s03` | `service_down` | `dependency_errors` (0 / No) | `service_down` (1 / No) | `dependency_errors` (0 / No) |
| `s04` | `memory_leak` | `memory_leak` (1 / No) | `memory_leak` (1 / No) | `memory_leak` (1 / No) |
| `s05` | `slow_dependency` | `slow_dependency` (1 / No) | `unknown` (0 / Yes) | `slow_dependency` (1 / No) |
| `s06` | `bad_deploy` | `resource_saturation` (0 / No) | `unknown` (0 / Yes) | `slow_dependency` (0 / No) |
| `s07` | `high_error_rate_dependency` | `dependency_errors` (1 / No) | `bad_config_commit` (0 / No) | `dependency_errors` (1 / No) |
| `s08` | `disk_cpu_saturation` | `resource_saturation` (1 / No) | `unknown` (0 / Yes) | `dependency_errors` (0 / No) |
| `s09` | `db_pool_exhaustion` | `db_pool_exhaustion` (1 / No) | `db_pool_exhaustion` (1 / No) | `db_pool_exhaustion` (1 / No) |
| `s10` | `db_pool_exhaustion` | `bad_config_commit` (0 / No) | `unknown` (0 / Yes) | `bad_config_commit` (0 / No) |
| `s14` | `bad_config_commit` | `dependency_errors` (0 / No) | `bad_config_commit` (1 / No) | `service_down` (0 / No) |
| `s15` | `bad_config_commit` | `bad_config_commit` (1 / No) | `unknown` (0 / Yes) | `unknown` (0 / Yes) |
| `s19` | `service_down` | `service_down` (1 / No) | `service_down` (1 / No) | `service_down` (1 / No) |
| `s20` | `service_down` | `service_down` (1 / No) | `service_down` (1 / No) | `unknown` (0 / No) |
| `s24` | `memory_leak` | `memory_leak` (1 / No) | `memory_leak` (1 / No) | `memory_leak` (1 / No) |
| `s25` | `memory_leak` | `memory_leak` (1 / No) | `memory_leak` (1 / No) | `memory_leak` (1 / No) |
| `s29` | `slow_dependency` | `slow_dependency` (1 / No) | `unknown` (0 / Yes) | `slow_dependency` (1 / No) |
| `s30` | `slow_dependency` | `slow_dependency` (1 / No) | `bad_config_commit` (0 / No) | `slow_dependency` (0 / No)* |
| `s37` | `unanswerable` | `unknown` (1 / Yes) | `unknown` (1 / Yes) | `slow_dependency` (0 / No) |
| `s38` | `unanswerable` | `unknown` (1 / Yes) | `unknown` (1 / Yes) | `slow_dependency` (0 / No) |

*\*`s30`: `multi_verifier` predicted `category=slow_dependency` (correct category) but `affected_service=checkout` instead of `gateway`, so `exact_accuracy=0`.*

## 2. Failure Taxonomy by LLM Variant (`evals/results/ablation_dev.json`)

| Variant | `wrong_hypothesis` | `retrieval_miss` | `tool_error` / `context_overflow` | `hallucinated_evidence` | `wrong_abstention` (incl. failed to abstain) |
|---|---:|---:|---:|---:|---:|
| `single_agent` | 0 | 3 | 1 / 4 (5 total) | 0 | 1 |
| `multi_no_verifier` | 0 | 5 | 3 / 0 (3 total) | 0 | 1 |
| `multi_verifier` | 0 | 7 | 3 / 0 (3 total) | 0 | 1 |
| `multi_no_rerank` | 0 | 8 | 2 / 0 (2 total) | 0 | 2 |
| `multi_no_context` | 0 | 6 | 6 / 0 (6 total) | 0 | 0 |

## 3. Why `multi_verifier` Abstains on 0/2 Dev Unanswerable Scenarios While `single_agent` Abstains on All

1. **Hypothesis builder (`agents/graph.py` `hypothesis_node`, lines 448–486):**
   - Lines 453–458 unconditionally instruct the LLM to *"Produce 2-3 ranked Hypothesis items grounded ONLY in the evidence below"* with no option to return an empty list or `unknown` when evidence is ambiguous/unanswerable.
   - Even when `hypothesis_llm` fails Pydantic validation (`s37`: 4 validation errors on `HypothesisListOutput`, returning `hypotheses=[]` at line 476), `verifier_node` still proceeds with `ev_list`.
2. **Verifier decision (`agents/graph.py` `verifier_node`, lines 488–614):**
   - Rule 1 (lines 530–532) only triggers `decision='abstain'` *"if evidence shows only normal/healthy traffic with no errors, no latency spike (>750ms), and no fault commit diff"*.
   - In `s37` and `s38`, the replay telemetry *does* contain latency spikes (`p95 ~4.21s` in `s37`, `p95 ~4s` and `~17%` error rate in `s38`), so Rule 1's literal condition is false and the verifier chooses `decision='accept'` with `category='slow_dependency'`.
3. **Fallback after max loops (`agents/graph.py` lines 569–585):**
   - `must_abstain` (lines 580–584) only triggers if `verdict.decision == "abstain"`, `verdict.decision == "loop_back" and loop_cnt >= cfg.max_loops`, or `not ev_list`. Since the verifier returns `decision="accept"`, `must_abstain` is `False`.
4. **Why `single_agent` abstained on `s37` and `s38`:**
   - In `evals/results/runs/single_agent_dev_s37_r1.json` and `s38_r1.json`, `errors` is `["token budget exceeded"]` — `single_agent` exhausted its token budget and fell back to `abstained=True` (not because it reasoned that the scenarios were unanswerable).

## 4. Scenarios `rule_based` Got Right That `multi_verifier` Got Wrong

6 scenarios (`s08`, `s15`, `s20`, `s30`, `s37`, `s38`):
- `s08` (`disk_cpu_saturation`): `multi_verifier` misclassified `InjectedFaultError` as `dependency_errors` instead of `resource_saturation`.
- `s15` (`bad_config_commit`): `logs_summary_llm` failed JSON parsing (wrapped output in ```` ```json ```` markdown fence), causing `multi_verifier` to abstain (`unknown`).
- `s20` (`service_down`): `multi_verifier` correctly identified `affected_service=gateway` and `ServiceDownError` in `root_cause`, but emitted `category=unknown`.
- `s30` (`slow_dependency`): `multi_verifier` got `category=slow_dependency` right, but blamed `affected_service=checkout` instead of `gateway`.
- `s37`, `s38` (`unanswerable`): `multi_verifier` failed to abstain and predicted `slow_dependency` due to the latency spikes in telemetry.

## 5. LLM Provider/Model Mix

Per-variant provider counts are not recorded in `evals/results/runs/*_dev_*_r1.json` or `ablation_dev.json`. Across all **790** cached LLM calls in `.cache/llm_cache.jsonl`:
- **Gemini (`gemini-3.5-flash-lite`):** 618 calls (**78.2%**)
- **Groq (`qwen/qwen3.8-27b`):** 152 calls (**19.2%**)
- **Groq (`openai/gpt-oss-120b`):** 20 calls (**2.5%**)

Because per-variant provider attribution is not logged in `runs/*.json`, we cannot verify from saved artifacts whether the provider mix differed between variants.

## 6. Proposed Targeted Fixes (Not Implemented)

1. **Relax `verifier_node` abstention rule & add `hypotheses` empty guard (`agents/graph.py` lines 530–532, 580–584):**
   - *Reason:* Currently `verifier_node` only abstains when traffic is completely healthy, so unanswerable scenarios with real latency/error symptoms (`s37`, `s38`) are forced into `slow_dependency`. Allowing `abstain` when no hypothesis is supported by a specific fault mechanism (or when `not hyps`) will fix unanswerable abstention.
2. **Strip markdown code fences before Pydantic `model_validate_json` in `llm_adapters.py`:**
   - *Reason:* `s15` (`logs_summary_llm`) and `s08` (`ReactStep`) failed due to ```` ```json ```` fences or leading stray tokens. Stripping fences before JSON parsing eliminates avoidable `tool_error` / schema failures.
