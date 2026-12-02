# SQLite ingestion technical guide

Run the ingestion worker, inspect the FTS5 projection and observe transactional recovery. All bulletins, identities and runtime data are synthetic.

## Start here

Requires **Python 3.11+ with SQLite FTS5**. The application has **no runtime third-party dependencies**, no account configuration and no external assets.

Windows PowerShell:

```powershell
.\Start-Demo.ps1
```

Or, on Windows/macOS/Linux:

```sh
python -m venv .venv
# Activate the environment using your shell, or invoke its python directly.
python -B app.py
```

Open **http://127.0.0.1:8768**. Stop with Ctrl+C. Use `python -B app.py --port 8769` if the port is occupied. Binding is always loopback; there is no public-host option.

On Windows without script execution enabled, invoke `.venv\Scripts\python.exe -B app.py` directly. Start-Demo creates a dependency-free local environment when a usable Python installation is found. It does not change PowerShell policy or production settings.

## Five-minute walkthrough

1. **Overview:** read the scope and evidence labels. Live record/page counters come from the local ledger.
2. **Operations lab → Run clean ingestion:** 12 pages deliver 100 unique bulletins plus 20 repeats. Expect 100 records, 100 revisions, no export lag and six passing integrity checks.
3. **SQL:** search `checkpoint` (25 initial matches), `lineage` (25), or `retry` (25). Source volume returns four groups. Expand the actual bound SQL/query plan. Select an ID to inspect its synthetic text and source hash.
4. **Replay duplicate feed:** 100 records and 100 revisions remain; the semantic digest is identical.
5. **Apply 5 updates + 5 new:** expect 105 records and 110 revisions. The delta changes five existing content versions and adds five identities.
6. **Interrupt a fresh run → Before transaction commit:** a separate child exits inside SQLite's page transaction. Expect 40 durable/exported records and checkpoint 4. **Resume** to 100 and a matching clean semantic digest.
7. **Interrupt a fresh run → After commit, before export:** expect 50 durable records, checkpoint 5, only 40 exported and a lag of ten revisions. **Resume** replays the outbox before continuing to 100.
8. **Architecture → Run headless proof:** a separate worker workspace completes without importing the HTTP/dashboard layer. The active operations session is preserved.
9. **Case studies / Evidence:** distinguish this synthetic demo from dated historical measurements. Download the actual evidence JSON.

A fresh run rotates to another synthetic workspace; it never deletes a production directory. Runtime data is under this project's `.runtime/` only. Closing the page does not cancel the worker. The worker also has no dependency on a running HTTP server:

```sh
python -B -m relay.worker --folder .runtime/cli-example --action initial
```

## Reproduce acceptance

```sh
python -B verify.py
```

This runs real child-process interruption/restart, SQLite integrity, outbox/replay/delta parity, SQL/FTS search, read-only queries, source-hash parity and HTTP security tests. It writes a dated, source-bound receipt to `evidence/acceptance.json`. Tests use their own temporary synthetic workspaces.

Optional browser validation (Node.js and Playwright are development-only):

```sh
npm ci
npx playwright install chromium
# Keep the local application running in another terminal:
npm run test:browser
```


## What is reused, and what is new?

- Four source modules are copied exactly from the privately owned Outlook integration: ledger, normalization, safe errors and audit helpers. `evidence/source-provenance.json` records byte hashes.
- `relay/schema.sql` is the existing relational/FTS schema extracted from that implementation. The demo deterministically projects authored bulletins into it; it does **not** run or claim certified semantic extraction.
- `relay/` supplies only synthetic orchestration, a standalone worker, constrained query/read APIs and acceptance invariants.
- The HTTP controller, interface, documentation and browser tests are portfolio-specific.
- Production repositories, databases, live accounts, credentials and licensed data are not packaged or read by the running application.

## Historical evidence is not demo throughput

The preserved 27 October 2026 copied-input benchmark reduced warm canonical reads **1,273 → 4**, with **1.5665215 → 0.4393727 seconds** and identical positive results. Cold time was **1.7236105 seconds**. These are historical offline measurements from the recorded copied-input workload.

The **62,909-record** locator count is from one frozen 7 October 2026 receipt. This application contains 100/105 synthetic records, not that historical dataset. Historical MCP evidence covers eight read-only tools and fourteen host calls. This application exposes local HTTP controls, not a new MCP server.

See [architecture](ARCHITECTURE.md), [evidence methodology](EVIDENCE.md), [security and publication boundaries](SECURITY.md), and [delivery report](DELIVERY_REPORT.md).

## Reproducible evaluation package

Run `python -B package_demo.py` to build `dist/relay-engineering-showcase.zip`. It includes only allowlisted source, authored assets, documentation, screenshots and evidence. The local environment, databases, development dependencies and private inventory report are excluded. A targeted scan and file-hash manifest are written alongside the package. Extract the archive into a new folder and follow the same start instructions; no original project or subscription is needed. Run `python -B tests/cleanroom.py` after packaging to extract the actual ZIP, create a fresh virtual environment without pip, and rerun the complete acceptance suite. Its external receipt binds the ZIP hash in `evidence/cleanroom.json`; this receipt is intentionally outside the archive to avoid a circular hash.

## Data, security and release

The server is loopback-only; mutations require a per-launch token and same-origin request. Only allowlisted operations and named read-only SQL queries are exposed. No .env loading, token cache, TWS, Graph call, SMB share, external font, CDN or telemetry exists in the runtime path.

Reuse permission and dependency notices are documented in [source rights](../RIGHTS.md). No hosted deployment is configured.
