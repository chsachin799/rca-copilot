# Free API Keys Setup (No Credit Card Required)

Copy `.env.example` to `.env` and fill in your keys. **Never commit `.env`.**

## 1. Groq (Small / Fast Models)
1. Go to https://console.groq.com and sign in with GitHub or Google.
2. Open **API Keys** -> **Create API Key**.
3. Copy the key into `GROQ_API_KEY` in `.env`.

## 2. Google AI Studio / Gemini (Large / Judge Models)
1. Go to https://aistudio.google.com and sign in with Google.
2. Click **Get API key** -> **Create API key**.
3. Copy the key into `GEMINI_API_KEY` in `.env`.

## 3. Optional Future Providers (TODO in `config/limits.yaml`)
- **OpenRouter (`:free` models):** https://openrouter.ai/keys
- **Cerebras:** https://cloud.cerebras.ai
- **NVIDIA NIM:** https://build.nvidia.com

## 4. Optional Showcase Tracing (Langfuse Cloud Hobby)
1. Sign up at https://cloud.langfuse.com (Hobby tier, free, no credit card).
2. Create a project and copy `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` into `.env`.
3. Keep `TRACE_MODE=jsonl` during evals so you do not exhaust the monthly Hobby unit cap.
