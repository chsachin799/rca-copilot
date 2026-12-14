# Deployment Guide (Free Tier — Streamlit Community Cloud)

RCA Copilot is designed for **$0 deployment** on Streamlit Community Cloud using precomputed replay snapshots (`evals/replay/*.json.gz`) and cached evaluation runs (`evals/results/runs/*.json`).

## Prerequisites
- GitHub repository pushed (`chsachin799/rca-copilot`)
- No API keys required in production (replay-only mode)

## Steps
1. Sign in to [share.streamlit.io](https://share.streamlit.io) with GitHub.
2. Click **New app** and select:
   - **Repository:** `chsachin799/rca-copilot`
   - **Branch:** `main`
   - **Main file path:** `ui/app.py`
3. In **Advanced settings**, ensure Python 3.11+ is selected.
4. Click **Deploy**.

## Backup Target
- **Hugging Face Spaces (Streamlit SDK):** Same `ui/app.py` entrypoint; no secrets needed.
