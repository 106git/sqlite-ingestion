# Engineering case study: recoverable data ingestion

**Application:** Recoverable SQLite ingestion with synthetic data.

## Business problem

Ingestion jobs are vulnerable to duplicate delivery, repeated payloads with changed content, process interruption, export lag and read/write contention. Recovery must preserve committed records and checkpoints while reconciling downstream exports.

## System design and decisions

1. **Transactional checkpointing.** The ledger commits source identity, revisions and the cursor together so an interrupted page cannot advance the checkpoint without storing its records.
2. **Repeatable identity and revision rules.** Same source identity + same content hash is replay-safe; changed content adds a revision without creating a second identity.
3. **Recoverable export.** The database is authoritative; a lagging exported JSONL file can be rebuilt after an interruption.
4. **Query isolation.** A separate SQLite / FTS5 projection provides named, parameter-bound searches with read-only query connections. No arbitrary user SQL or file paths.
5. **Decoupled operations.** The processing worker can run without the dashboard. The dashboard observes and initiates bounded synthetic scenarios rather than becoming the source of truth.

These are directly inspectable in [source modules](../relay/), the [architecture document](ARCHITECTURE.md) and the [tests](../tests/test_demo.py).

## Validation scenarios

| Scenario | Expected durable state | Proof mechanism |
| --- | --- | --- |
| First synthetic run | 120 deliveries, 100 unique source identities | Identity and revision assertions |
| Duplicate replay | No extra identities or revisions | Digest and count equivalence |
| Five changed records and five new records | 105 identities, 110 revisions | Revision and identity checks |
| Exit before commit on page 5 | 40 records and checkpoint 4 | Forced synthetic child exit + restart |
| Exit after commit but before export | 50 durable records and 40 exported events | Outbox reconciliation and restart |
| Read during projection refresh | Earlier snapshot stays stable until transaction ends | WAL concurrent-reader test |

The project's recorded validation is **27/27 automated tests and 14/14 desktop/mobile browser checks as of 28 October 2026**. This statement does not imply tests have rerun on every later change.

## Engineering trade-offs

- **SQLite instead of a managed cloud database:** makes recovery, transactions and SQL behaviour easy to reproduce locally, but does not prove performance in a multi-tenant production deployment.
- **Synthetic fixtures instead of private source material:** makes the showcase safe to inspect and deterministic; it does not prove exact data distributions or failure rates in the original workload.
- **Crash injection at bounded child-process stages:** demonstrates persistence semantics while avoiding any interruption to a real ingestion service.
- **Curated historical aggregates:** preserve benchmark context, not a claim of measured improvement in all environments.

## Related historical engineering work (not components of Reliable Data Pipelines)

An offline warm-cache optimisation reduced canonical reads from **1,273 to 4**, with measured time from **1.5665s to 0.4394s** under its recorded copied-input conditions. A separate indexed locator design recorded **62,909** rows without duplicating native source data. The demo itself does not rerun those workloads.

Source reuse and dependency notices are documented in [source rights](../RIGHTS.md).
