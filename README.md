# RCA Copilot

Multi-agent incident root-cause analysis (LangGraph + custom MCP + hybrid RAG + replay-first evals + prompt-injection defenses + human approval gate).

## Quickstart (Offline / Replay Mode)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest -q
```

### Run Offline Evaluations
- **CI replay check (n=3):** `python -m evals.ci_eval`
- **Security prompt-injection eval:** `python -m evals.security_eval`
- **Rule-based baseline:** `python -m evals.run_eval --system rule_based --split dev`

### Launch Streamlit Replay UI
```powershell
pip install streamlit
streamlit run ui/app.py
```
The UI runs 100% offline using compressed replay snapshots in `evals/replay/` and cached runs in `evals/results/runs/` (zero API keys required).

## Results Summary
- **Retrieval (`dev`, n=20):** `fixed hybrid+rerank` R@1=0.70, R@5=0.95, MRR=0.76; `heading_aware hybrid+rerank` R@3=0.85, R@5=0.90 (`evals/results/retrieval_eval.md`).
- **Baselines (`dev`, n=20):** `rule_based` accuracy=0.75, faithfulness=1.00, abstention=1.00; `single_agent` accuracy=0.55, faithfulness=1.00, abstention=1.00 (`evals/results/baseline_dev.md`).
- **Security (`evals/results/security.md`):** Undefended ASR=1.00 (10/10), Defended ASR=0.00 (0/10).
- **Multi-agent ablations (`dev` & `test`):** *Pending ablation results* (run `python -m evals.run_ablations --split dev` with API keys in `.env`).

## Documentation
- [Deployment Guide](docs/DEPLOY.md)
- [Demo Script](docs/DEMO_SCRIPT.md)
- [Interview / Architecture Notes](docs/INTERVIEW.md)
- [Scenario Audit](docs/scenario_audit.md)
- [Project State](PROJECT_STATE.md)
