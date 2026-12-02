# Architecture and implementation boundaries

## Demonstrated application

```mermaid
flowchart LR
    A[Authored synthetic feed] --> B[Reused normalizer]
    B --> W[Standalone child worker]
    W --> T
    subgraph T[Single SQLite source transaction]
      M[Messages]
      R[Durable revisions]
      C[Checkpoint]
    end
    T --> E[Recoverable JSONL export]
    T --> P[Deterministic SQL / FTS5 projection]
    UI[Optional loopback dashboard] -. allowlisted command .-> CT[Controller]
    CT -. spawn / inspect .-> W
    E -. read status .-> UI
    P -. named read-only query .-> UI
```

The worker does not import the HTTP server or dashboard. The browser observes committed state and sends bounded controls. Projection is a deterministic transformation of synthetic inputs, not natural-language inference.

## Source transaction

The reused Ledger.ingest_page writes messages, membership, revisions, run counters and the next folder checkpoint in one SQLite transaction. Account plus immutable source ID is the primary identity. A changed content hash creates a revision. Duplicate delivery updates observation metadata but creates no duplicate revision.

## Failure boundaries

- **Before commit:** page five's messages/revisions are uncommitted when a trace callback terminates the synthetic child process before the checkpoint insert. SQLite discards that transaction. Forty messages and checkpoint four remain.
- **After commit/pre-export:** page five returns from the committed transaction, then the child exits before export. Fifty messages and checkpoint five remain, but the previous export contains forty revisions.
- A new worker opens the same ledger, invokes the existing recovery/export path, marks interrupted runs and resumes from the saved cursor. A sorted identity/content-hash digest must match a clean run.
- Only the demo child is interrupted. The server and other local processes are never targeted.

The verification command checks integrity, expected IDs, semantic parity, checkpoint completion, revision/export equality and search projection parity. Runtime clocks and run identifiers are excluded from semantic comparison.

## SQL and provenance

The original research schema is reused rather than introducing a competing research engine. This demo populates one authored engineering note per synthetic message. It retains message identity, source identity, body span, content hash and synthetic source URI.

Named queries implement FTS5 literal terms, JSON topic membership, source grouping, provenance listing and a revision audit. SQL is static; values are bound. Source/query connections use SQLite mode=ro and query_only. The API accepts neither raw SQL nor arbitrary paths.

The derived search store is refreshed in one SQLite WAL transaction. Concurrent readers keep their previous snapshot until their read transaction closes; the new projection becomes visible atomically. This avoids replacing an open database file on Windows. A dedicated acceptance test holds a read transaction across a five-update/five-new ingestion and confirms both snapshot isolation and the final 105-document projection.

Status polling explicitly marks a transient read-model transition as RETRYING while the worker is busy, retains the last available snapshot and its observation time, and labels that condition in the interface. A fresh scenario resets that cache. Persistent idle read errors still surface as failures. Metadata replacement and durable export use a bounded retry for transient Windows sharing locks; no production source module was modified for this adaptation.

## Historical cases versus demonstrated components

The 62,909-locator index, negative-result cache, constrained eight-tool MCP facade and display-isolation release are **documented historical engineering cases**, not implied components or throughput of the 100-record demo.

The original MCP adapter reused native evaluators without opening another broker connection. This application demonstrates the same constrained read-interface principle through local HTTP, but does not start that MCP server.

The original Visualizer work removed display from authoritative publication/enrollment. Here, independence is narrower and directly inspectable: the worker can run without the HTTP application. The headless proof uses a separate synthetic workspace and does not rewrite the active operations session.

## Files

- src/storage.py, normalizer.py, errors.py, logging_config.py: exact selected modules.
- relay/dataset.py: deterministic authored fixture.
- relay/worker.py: synthetic pages over the reused Ledger.
- relay/search.py + schema.sql: derived SQL/FTS read model.
- relay/engine.py: one-writer orchestration, state inspection and invariants.
- app.py: loopback HTTP boundary and static interface.
- static/: optional dashboard.
- tests/: temporary-workspace integration/security/recovery tests.
