# Reliable Data Project, Delivery Report

Delivered on 28 October 2026.

## Launch and review

From the project folder run `.\Start-Demo.ps1`, then open http://127.0.0.1:8768. Alternatively use `.venv\Scripts\python.exe -B app.py`. The application needs only Python 3.11+ with SQLite FTS5; no runtime packages, accounts or subscription are required.

Follow Overview -> Operations lab -> Case studies -> Architecture -> Evidence. README.md gives the exact five-minute walkthrough, expected counts, query examples and failure boundaries.

## Acceptance evidence

- 27 automated integration, recovery, SQL and HTTP/security tests pass with zero failures, errors or skips.
- 14 browser acceptance checks pass across desktop 1440 x 1050 and mobile 390 x 844.
- The browser walkthrough records zero external requests and zero JavaScript runtime errors.
- Seven authored-data screenshots document desktop and mobile views in docs/screenshots.
- Dated receipts and implementation hashes are in evidence/acceptance.json and evidence/browser-validation.json. Rerunning verification replaces them with actual new results.
- The clean-room command extracts the real distribution ZIP, creates a new dependency-free virtual environment and runs the whole acceptance suite. See the external evidence/cleanroom.json receipt for its actual result and exact archive SHA-256.

## Demonstrated achievements

1. Recoverable ingestion using the exact existing normalizer and relational ledger, with transactions binding messages, revisions and checkpoints.
2. Durable outbox recovery after real abrupt child-process termination: before commit leaves 40 records/page 4; after commit leaves 50 records/page 5 and ten pending exports. Fresh-controller resume matches the clean semantic digest.
3. Deduplication and revision semantics: 120 initial deliveries yield 100 identities and revisions; replay preserves the digest; five updates plus five new identities yield 105 identities and 110 revisions.
4. Functional SQL/FTS5, JSON topic filters, source grouping, revision audit, actual query plans and clickable source/hash lineage. Inputs are bound and connections are read-only.
5. Concurrent search projection through a WAL transaction. An established reader retains its 100-record snapshot while the new 105-record view commits.
6. Optional operations dashboard and independent worker. A separate headless run checks persisted data and records whether the HTTP/dashboard modules were imported.
7. Separate historical case studies: 1,273 to 4 canonical reads; 1.5665 to 0.4394 seconds warm; a frozen 62,909-row locator index; and constrained MCP integration.

The historical cold result was slower at 1.7236 seconds. Those numbers are copied-input offline evidence, not this application's throughput or natural-session performance. Original source datasets are absent. The application demonstrates synthetic persistence/recovery, not certified semantic extraction or financial profitability.

## Isolation and package

The package contains selected reused modules with recorded source hashes. Runtime workspaces are isolated from the original systems.

Run `python -B package_demo.py` to create dist/relay-engineering-showcase.zip and its external manifest. The package contains allowlisted code, authored static assets, documentation, screenshots and curated evidence. It excludes .runtime, .venv, node_modules, the private audit and failed-run debug screenshots. A targeted scan and file hashes are recorded in evidence/distribution-audit.json. The scan covers the allowlisted package contents; dependency notices are documented in RIGHTS.md.

## Deployment scope

Source reuse permission and dependency notices are recorded in [RIGHTS.md](../RIGHTS.md).

The current application is a local single-user showcase, not a multi-tenant service. Its CSRF/Host/Origin controls are not public authentication. Cross-platform operation is documented; the completed functional/browser validation was on Windows with Chromium. No broader OS/browser matrix, enterprise load test or production SLA is claimed. Historical receipts are sanitised aggregate extracts with private-source hashes; an external reviewer cannot independently reconstruct the original private benchmark from this package alone.
