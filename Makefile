PYTHON ?= python3
export PYTHONPATH := $(CURDIR)/visual:$(CURDIR)$(if $(PYTHONPATH),:$(PYTHONPATH))
.PHONY: start agent test core-test visual-test browser-test authoring-contracts authoring-check acceptance
start:
	./scripts/start.sh
agent:
	./scripts/start.sh --agent
visual-test:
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
core-test:
	./scripts/fetch-core.sh
	./scripts/fetch-visual.sh
	PYTHONPATH=core:$(PYTHONPATH) NEON_PRODUCT=neon_explain.product $(PYTHON) -m unittest discover -s tests -v
browser-test:
	./scripts/fetch-visual.sh
	$(PYTHON) tests/browser_smoke.py

# Run both suites and browser acceptance against the pinned dependency.
acceptance: test
	$(PYTHON) tests/visual_acceptance.py
	$(PYTHON) tests/browser_smoke.py
