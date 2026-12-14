# Demo Script (3-Minute Walkthrough)

1. **Launch Replay UI:**
   ```powershell
   streamlit run ui/app.py
   ```
2. **Select an Incident:** Pick `s01` (`db_pool_exhaustion`) from the sidebar.
3. **Inspect Agent Steps & Evidence:** Show the grounded `logs:checkout` / `metrics` / `commits` citations and raw replay snapshot summary.
4. **Review Final Report:** Highlight the `RCAReport` category, affected service, confidence, and suggested fix.
5. **Human Approval Gate:** Click **Approve** (or **Reject**) to demonstrate the `ApprovalStore` state transition before any Slack/GitHub action can execute.
6. **Human vs Agent Time:** Enter your live observed human triage time vs agent replay time in the sidebar to compute speedup.
7. **Evaluation Summary:** Point to `evals/results/baseline_dev.md`, `evals/results/security.md`, and *pending ablation results* in `evals/results/ablation_dev.md` once run.
