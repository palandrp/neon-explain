# Catalog performance

Run from the repository root with Python 3.13 and the pinned Visual submodule initialized:

```sh
python3 tests/benchmark_catalog.py --documents 1000 --samples 100 --localized
python3 tests/benchmark_catalog.py --documents 10000 --samples 100 --localized
```

`--documents` counts stored documents, including translations. With `--localized`, each family contains a full DevOps source and Russian localization; the count must be even. Without it, the benchmark retains the compact three-tile source workload. IDs and search markers are synthetic. Every document is inserted through the catalog write path into a temporary SQLite database, not the live catalog. The reported database size excludes any WAL/SHM files.

Each measured read opens a connection, begins a transaction, executes the operation and closes the connection. Five warm-up iterations per workload are excluded. Report p50 and p95 with a warm OS cache. Selective searches check the expected source ID; translation matches also check the language list.

The grouped workloads exercise the browser catalog's search and pagination path. Short terms exercise substring scanning; the broad query matches all source titles. The active marker and active document are measured separately because normal browser polling does not fetch document content on every iteration.

These measurements exclude HTTP, authentication, Core audit/diagnostic costs, concurrent clients, browser rendering and external agent latency. The data is repetitive; do not extrapolate timings or storage requirements to arbitrary catalogs. Compare runs using the same host, SQLite build, document count and sample count. Keep sufficient temporary disk space for the database and WAL.

Record Visual bundle loading and rendering separately. Asset compilation, registry internals and renderer optimizations belong to NEON Visual; Explain owns catalog queries, transport and workspace behavior.
