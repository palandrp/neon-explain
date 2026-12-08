# Runtime benchmark

Run against a healthy local deployment with at least one document selected. Keep the display unchanged during the browser observation. The synthetic SQLite benchmark is separate; this test uses the current catalog and does not populate it.

```sh
python3 tests/benchmark_runtime.py http --origin http://localhost:8096
```

Use the exact `LOCAL_URL` from `private/settings.env` if different. Public OAuth mode is not supported. The script prompts for a local account (password via `getpass`), creates a temporary session and logs out. Use an existing viewer account if available. No catalog, display or revision writes are issued. Credentials are not passed through command-line arguments or printed. Chromium and Playwright are required for browser polling; set `CHROMIUM_PATH` to the installed executable. `--skip-browser` runs only HTTP measurements and reports polling as not run.

For MCP, run with the existing agent service; the token remains inside its container:

```sh
docker compose --profile agent exec -T mcp python - mcp < tests/benchmark_runtime.py
```

Both modes use five warmup calls per workload, 100 measured calls by default, fresh HTTP connections and local JSON decoding. The concurrent marker workload uses four workers. `--samples` and `--workers` adjust these counts. `--query` selects the search term (default `devops`); use a term present in the installed catalog. Timings include transport, authentication, server processing, response body and decoding, not model inference. Body sizes exclude HTTP headers. Rates are measured across the batch, not estimates from p95.

Browser polling uses the real Core shell, the authenticated session and the installed renderer. After initial synchronization, it observes marker and active-document requests for 12 seconds. A stable display must produce marker responses without full-document requests or page errors. A concurrent display change invalidates the observation; rerun without changing the display. The script does not benchmark visual rendering duration or a remote agent.

Record product versions, catalog size, p50/p95, response bytes, worker count and polling outcome. Do not compare these measurements directly with the synthetic 10,000-document SQLite workload; they use different data and include different layers.
