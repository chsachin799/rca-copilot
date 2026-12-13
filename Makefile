.PHONY: test lint up-core down-core inject revert record eval-replay ui demo

PYTHON ?= .venv/bin/python
SCENARIO ?= s01

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .

up-core:
	$(PYTHON) scripts/init_config_repo.py
	docker compose -f docker-compose.core.yml up -d --build

down-core:
	docker compose -f docker-compose.core.yml down

inject:
	$(PYTHON) -m fault_injection.injector inject $(SCENARIO)

revert:
	$(PYTHON) -m fault_injection.injector revert $(SCENARIO)

record:
	@echo "TODO(Phase 1): record live snapshot for $(SCENARIO) into evals/replay/"

eval-replay:
	@echo "TODO(Phase 3): python -m evals.run_eval --mode replay --split dev"

ui:
	@echo "TODO(Phase 6): streamlit run ui/app.py"

demo:
	@echo "TODO(Phase 6): replay-mode demo"
