# Host development environment

The application runs in Docker; these instructions apply to host-side tests and authoring. Use Python 3.13 with SQLite JSON and FTS5 trigram support, Git, Make and Node.js. Install uv separately. Core and Visual remain pinned submodules.

```sh
make dev-setup
make dev-check
make test
```

`dev-setup` creates `.venv` through uv if absent and installs the Playwright version in `requirements-dev.txt`. An existing environment must use Python 3.13. It does not replace that environment, install OS packages, download Chromium or start containers. The direct Playwright dependency is pinned; transitive dependencies and OS packages are not locked. Make uses `.venv/bin/python` when present, otherwise `python3`; override with `make test PYTHON=/path/to/python3.13`. Activate the environment for direct commands: `source .venv/bin/activate`.

## Browser tests on Oracle Linux 9 / WSL2

If Chromium or the Playwright driver fails to load a shared library, install the host dependencies before running the browser tests. The following package set was used for acceptance on OL9:

```sh
sudo dnf install -y \
  libatomic nspr nss alsa-lib atk at-spi2-atk at-spi2-core \
  cairo pango cups-libs dbus-libs libX11 libX11-xcb libxcb \
  libXcomposite libXdamage libXext libXfixes libXrandr \
  libxkbcommon libdrm mesa-libgbm gtk3 liberation-fonts
```

Use a trusted system Chromium, or install the Playwright-managed browser:

```sh
.venv/bin/python -m playwright install chromium
make browser-check
make acceptance
```

`browser-check`, `browser-test` and `acceptance` honor an explicit `CHROMIUM_PATH` (an executable path), then look for `chromium` or `chromium-browser` on PATH, then the Playwright-managed Chromium. An invalid explicit path fails instead of silently selecting another browser. The preflight launches Chromium and renders a small local page before the browser suites run. It does not change CSP or access a live deployment. Browser tests use `--no-sandbox`; run them on trusted local fixtures or the local Explain instance, not arbitrary websites.

For direct scripts, including the runtime benchmark, use the same browser selection:

```sh
source .venv/bin/activate
export CHROMIUM_PATH="$(python scripts/dev_env.py browser-path)"
python tests/benchmark_runtime.py http --origin http://localhost:8096
```

The runtime benchmark is available when the Performance Review patch is applied. See `docs/runtime-performance.md` for its scope. The Visual repository owns its standalone environment and tests; do not modify its checkout under `visual/`.
