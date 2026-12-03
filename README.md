# Recoverable data ingestion with SQLite

Ingests a paginated synthetic feed into SQLite, records content revisions and resumes from transactional checkpoints after a worker crash. JSONL export and a separate FTS5 search index can catch up from committed records. The feed runs locally and needs no external account.

## Run it

Requires Python 3.11+ with SQLite FTS5. The runtime uses the standard library only:

```sh
python -B app.py
```

Open `http://127.0.0.1:8768`. Use `--port 8769` if needed. On Windows, `Start-Demo.ps1` creates a local environment and starts the server. [The technical guide](docs/TECHNICAL_GUIDE.md) covers the launcher and browser checks.

In the operations lab, run initial ingestion, replay duplicates, then apply the delta:

| Operation | Expected result |
|---|---|
| Initial ingestion | 120 deliveries, 100 identities, 100 revisions |
| Replay | Same identities, revisions and semantic digest |
| Five updates and five additions | 105 identities, 110 revisions |
| Crash before page 5 commits | 40 records; checkpoint 4 |
| Crash after page 5 commits, before export | 50 records; 40 exported; resume catches up |

The worker also runs without the server:

```sh
python -B -m relay.worker --folder .runtime/cli-example --action initial
```

## Recovery boundaries

[`src/storage.py`](src/storage.py) commits records, revisions and the checkpoint in one transaction. Identity plus content hash distinguishes duplicate delivery from changed content. The ledger is authoritative; JSONL exports and the search projection can be rebuilt.

[`relay/worker.py`](relay/worker.py) drives the fixture and crash injection. [`relay/engine.py`](relay/engine.py) serialises actions within one controller. [`relay/search.py`](relay/search.py) updates the FTS5 read model and exposes named queries with bound values.

This is a single-host demonstration with 100/105 synthetic records. The controller lock does not coordinate separate server processes. The search API caps results at 120. Loopback binding, origin checks and a per-launch token protect local controls; they are not multi-user authentication. See [architecture](docs/ARCHITECTURE.md) and [security](docs/SECURITY.md).

## Search projection

The worker refreshes the projection after committed pages. A destination write transaction reconciles one attached read-only ledger snapshot. It compares keys and content hashes, removes changed or deleted FTS entries by stable row ID, and inserts new or revised rows. Unchanged FTS rows keep their IDs. A new projection indexes all records; an older projection rebuilds once to adopt the row-ID layout. Delete and rebuild a disposable projection from its ledger if needed.

A failed projection transaction leaves the last committed search snapshot available to WAL readers. Ledger and search commits remain separate. The destination write lock serializes projection updates but does not coordinate independent ingestion controllers.

In matched local trials, refreshing 100 revisions in a populated 100,000-record index took a median 2.40 s with full rebuild and 169 ms with incremental reconciliation. The scan still grows with the corpus.

## Check it

```sh
python -B -m unittest discover -s tests -v
```

Tests use temporary workspaces and real child-process exits, covering rollback, restart, duplicate replay, export reconciliation, concurrent readers and HTTP controls. `python -B verify.py` runs the same suite and replaces `evidence/acceptance.json` with a source-bound receipt. Use unittest when you want to preserve the retained receipt.

The retained October assessment and unrelated historical benchmarks are described in [evidence methodology](docs/EVIDENCE.md). They are dated records, not current throughput claims. Four source modules are reused from the owner's Outlook integration; [provenance](evidence/source-provenance.json) records their hashes. The owner confirmed publication permission for the reused modules and SQLite schema. See [source rights and dependency notices](RIGHTS.md).
