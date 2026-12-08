PYTHON ?= $(if $(wildcard $(CURDIR)/.venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
export PYTHONPATH := $(CURDIR)/visual:$(CURDIR)$(if $(PYTHONPATH),:$(PYTHONPATH))
.PHONY: start agent test core-test visual-test browser-test authoring-contracts authoring-check acceptance dev-setup dev-check browser-check
start:
	./scripts/start.sh
agent:
	./scripts/start.sh --agent
visual-test: dev-check
	./scripts/fetch-visual.sh
	$(MAKE) -C visual test PYTHON=$(PYTHON)
authoring-contracts:
	./scripts/fetch-visual.sh
	cd visual && $(PYTHON) -m neon_visual.contracts --check
	$(PYTHON) -m neon_explain.authoring --generate
authoring-check:
	./scripts/fetch-visual.sh
	cd visual && $(PYTHON) -m neon_visual.contracts --check
	$(PYTHON) -m neon_explain.authoring --check
test: visual-test
	$(PYTHON) -m neon_explain.authoring --check
	$(PYTHON) -m unittest discover -s tests -v
	@command -v node >/dev/null && node --check static/chat.js && node --check static/app.js && node --check static/ui-config.js || test -z "$$(command -v node)"
core-test: dev-check
	./scripts/fetch-core.sh
	./scripts/fetch-visual.sh
	PYTHONPATH=core:$(PYTHONPATH) NEON_PRODUCT=neon_explain.product $(PYTHON) -m unittest discover -s tests -v
browser-test: dev-check
	./scripts/fetch-visual.sh
	@set -e; CHROMIUM_PATH="$$($(PYTHON) scripts/dev_env.py browser-path)"; export CHROMIUM_PATH; \
	  $(PYTHON) tests/browser_smoke.py

# Run both suites and browser acceptance against the pinned dependency.
acceptance: test
	@set -e; CHROMIUM_PATH="$$($(PYTHON) scripts/dev_env.py browser-path)"; export CHROMIUM_PATH; \
	  $(PYTHON) tests/visual_acceptance.py; \
	  $(PYTHON) tests/browser_smoke.py

# Host development setup; system libraries are installed separately (docs/development.md).
dev-setup:
	@command -v uv >/dev/null || { echo 'Install uv first.' >&2; exit 1; }
	@if [ ! -e .venv ] && [ ! -L .venv ]; then uv venv --python 3.13 .venv; fi
	@test -x .venv/bin/python || { echo 'Invalid .venv; repair it before setup.' >&2; exit 1; }
	.venv/bin/python scripts/dev_env.py python
	uv pip install --python .venv/bin/python -r requirements-dev.txt
	@echo 'See docs/development.md for browser and system prerequisites.'
dev-check:
	$(PYTHON) scripts/dev_env.py check
browser-check: dev-check
	$(PYTHON) scripts/dev_env.py browser-path
