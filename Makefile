.PHONY: start agent test core-test
start:
	./scripts/start.sh
agent:
	./scripts/start.sh --agent
test:
	python3 -m neon_explain.visual_assets.build --check
	python3 -m unittest discover -s tests -v
	@command -v node >/dev/null && node --check static/visual-assets.js && node --check static/diagrams.js && node tests/test_diagrams.js && node --check static/charts.js && node tests/test_charts.js && node --check static/renderer.js && node tests/test_tile_dispatch.js && node --check static/chat.js && node --check static/app.js && node --check static/ui-config.js || test -z "$$(command -v node)"
core-test:
	./scripts/fetch-core.sh
	PYTHONPATH=core:. NEON_PRODUCT=neon_explain.product python3 -m unittest discover -s tests -v
