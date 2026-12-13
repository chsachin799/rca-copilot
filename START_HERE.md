# How to start (VS Code + Cline)

1. Create a folder, copy everything from this starter into it, `git init`, first commit.
2. Create free API keys (Groq, Google AI Studio, optionally OpenRouter/NVIDIA). Keep them in `.env`, never commit.
3. In Cline: pick a STRONG free model for Phase 0 planning. Use **Plan mode** first.
4. First message to Cline (copy exactly):

   "Read .clinerules, PROJECT_STATE.md and docs/prompts/*.md. Start Phase 0 only. Give me the plan summary, the tracing decision, the free deployment target, and assumptions. Wait for my approval before coding."

5. After each phase: check Done-when list, read the code, ask the model to "explain these files as if I'm explaining to an interviewer", write your own notes in LEARNINGS.md, commit.
6. Change the model only BETWEEN phases. Update the Model log table in PROJECT_STATE.md.
7. If a model fails at a task twice, switch to a stronger one for that task instead of looping.

## Model suggestions (check what is free today)
- Planning, LangGraph, verifier, security, eval harness: strongest free model
- Boilerplate, UI, tests, README: fast free model

## Rate-limit tips
- Groq: good for small tasks, may hit tokens-per-minute limits on big Cline requests.
- Keep files small and focused, so Cline sends less context.
- Close unused files/tabs in VS Code, since Cline may include open files.
