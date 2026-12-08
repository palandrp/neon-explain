# Product acceptance

Run on the installed image after the source and visual acceptance suites pass. The test uses a new SQLite database, generated accounts and a generated MCP token. It starts Core HTTP and MCP within an isolated container and connects through its loopback interface, with no host mounts, published ports or external networking. It does not use the working catalog, private configuration or production credentials.

From the Explain checkout:

```sh
make core-test

docker run --rm -i --pull=never --network none --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=64m \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --entrypoint python "neon-explain:$(python3 -c 'from neon_explain import __version__; print(__version__)')" - --disposable \
  < tests/product_acceptance.py
```

Use the installed Explain image matching the checkout. No image pull or build is required. The test includes import, repeat import, HTTP authentication, viewer restrictions, CSP headers, localized catalog reads, MCP authorization, document mutations, revision conflicts, stale translations, archive/restore, online backup, offline database restore, session revocation and read-only MCP after restart.

Check the running deployment separately:

```sh
docker compose --profile agent ps
./scripts/mcp-smoke.sh
```

The MCP smoke requires a running MCP service. Check login, catalog search, locale selection, Focus view and keyboard shortcuts in the browser. Do not use the working database for destructive tests. External agent requests, OAuth/Funnel and the actual Compose start/update/restore scripts are outside the isolated image test. Keep the existing browser acceptance results with the release record.

For a reported unclosed SQLite connection in the source test suite, rerun with allocation traces before changing runtime code:

```sh
PYTHONTRACEMALLOC=5 PYTHONWARNINGS=always::ResourceWarning make core-test
```
