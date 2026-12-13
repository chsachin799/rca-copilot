# ZERO-COST PATCH: paste this after the master prompt AND the 8 GB patch

**Constraint:** I will NOT pay for anything. No credit card, no paid API, no paid hosting. Every service, library and platform must be usable on a **free tier or be open source / local**. This patch **overrides** any conflicting part of the master prompt and the 8 GB patch.

## A. Rules

1. Before adding any external service, check that it has a free tier that works without a credit card. Tell me the limit and what happens when it is hit. If you are unsure, say so, and pick the free/local alternative.
2. **Free-tier limits change.** Do not hardcode assumptions. Put all limits in `config/limits.yaml` and make the code adapt.
3. Add a README section "Cost: $0" listing every service used and its free-tier limits.
4. If a free option cannot do something, **cut that feature** and note it under Limitations. Do not silently switch to a paid option.

## B. LLM access (the biggest cost risk)

- `llm.py` must support **multiple free providers behind one OpenAI-compatible interface**, selected by env vars. Candidates (verify current limits yourself, they change often): **Groq**, **Google AI Studio (Gemini)**, **OpenRouter `:free` models**, **NVIDIA NIM**, **Cerebras**. I will create the keys myself; provide a `docs/FREE_KEYS.md` with click-by-click steps.
- Implement: **automatic failover** across providers on 429/5xx, **per-provider rate limiter** (RPM + daily request budget + tokens-per-minute) driven by `limits.yaml`, **exponential backoff**, and an **on-disk response cache** (hash of model + prompt + params) so reruns cost zero quota.
- Evals must be **resumable**: save progress per scenario/run so a daily-quota stop can continue the next day without redoing work.
- Use the **small/fast free model** for Triage and extraction, and the **best free large model** only for Hypothesis and Verifier. Report cost as **token counts and request counts** (dollar cost is $0, but keep a "would-cost-at-market-price" estimate column using a configurable price table, clearly labeled as an estimate).
- **Judge model caveat:** free models are weaker judges. Use a different model for judging than for generating, keep a human spot-check of 10-15 judgements, and say so in the README.
- Note: some free tiers may use prompts for provider training. Our data is entirely synthetic, so that is fine. Never send real personal data or secrets.

## C. Eval budget plan (so free quotas last)

- Development: run **1 run on a 5-scenario subset** in replay mode with caching.
- Ablations on the dev set: **1 run per variant**.
- Headline numbers (best config + baselines on dev and the held-out test): **3 runs**. Spread these across days if needed.
- The rule-based baseline costs no LLM calls, so run it freely.
- Show me an **estimated request count** for each eval command before running it, and refuse to start if it exceeds the day's remaining budget (from `limits.yaml`).

## D. Free replacements and confirmations

| Need | Free choice |
|---|---|
| Embeddings | Small **local CPU** model (MiniLM-class), cached to disk. No API. |
| Reranker | Local small cross-encoder, lazy-loaded, or disabled via flag (report both in the ablation) |
| Vector DB + app DB | **pgvector in local Postgres** (Docker, free) |
| BM25 | `rank_bm25` library |
| Agent tracing | **Langfuse Cloud Hobby (free, no card)** for demos only, plus **JSONL trace files as the source of truth for evals**. The Hobby tier has a monthly unit cap (about 50k units; verify), and every LLM call generates several units, so **do not send full eval runs to Langfuse**. Only send a handful of showcase runs. Alternative: Arize Phoenix running locally (free, open source). |
| Eval framework | Own harness + **RAGAS** (open source). Check that RAGAS can use my free judge model; if it is too heavy on quota, implement a simple claim-support faithfulness check myself and say so. |
| Orchestration, MCP SDK, FastAPI, Streamlit, DuckDB, Prometheus, pytest, ruff | All open source |
| GitHub MCP | Use my **free GitHub account** with a **private/public repo** `rca-demo-config` and a fine-grained token with minimal scopes. Local-git fallback stays. |
| Slack integration | **Skip real Slack.** Implement a `slack_notifier` interface with a **mock/file-based adapter** (writes the message to a log and shows it in the UI). Mention in Limitations. |
| CI | **GitHub Actions** (free for public repos; check minutes for private). CI eval runs in **replay mode with cached agent outputs only** (no LLM calls) so it consumes no quota. |
| Docker | Docker Engine/Desktop for personal use. No paid registry; build locally. |

## E. Free deployment (important change)

- The public demo must be **replay-only with precomputed agent outputs**: pre-run the agents on recorded incidents locally, store results (RCA report, evidence, step-by-step trace) as JSON, and have the deployed UI **display** them step by step. It then needs **no LLM key, no database server, no Docker stack** and cannot burn my free quota, even if strangers click around.
- Deploy the Streamlit UI on a free host such as **Streamlit Community Cloud** or **Hugging Face Spaces** (verify they are currently free and need no card). Keep the app small and memory-light; load data from JSON/SQLite files in the repo.
- Provide an **optional "run live" mode** in the UI that is **disabled on the public deployment** and works locally with my own keys.
- Add a short demo video (record with a free screen recorder) and an architecture diagram in the README. No paid tools.

## F. Things that must not creep in

No paid LLM APIs, no paid vector DBs, no managed Postgres plans, no paid observability tiers, no cloud VMs, no paid domains, no paid CI minutes. If any step seems to require them, stop and propose a free alternative or a feature cut.

## G. Start instruction

Begin with **Phase 0 only**. In your Phase 0 plan summary, include: the list of free providers you will wire into `llm.py`, the Langfuse-vs-Phoenix decision, the free deployment target, and anything in the master prompt you had to cut or change to stay at $0.
