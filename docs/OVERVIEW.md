# Project overview

A local Python and SQLite application for testing recoverable ingestion, revision tracking, outbox recovery and SQL/FTS5 search with generated records.

## Design

Source identities, content revisions and checkpoints commit in one transaction. An outbox recovers exports after interruption. A separate read projection supports parameter-bound queries, while the processing worker runs independently of the loopback dashboard.

| Scenario | Expected state |
|---|---|
| Initial ingestion | 120 deliveries; 100 identities and 100 revisions |
| Duplicate replay | Unchanged identity/revision counts and semantic digest |
| Five updates and five additions | 105 identities and 110 revisions |
| Interruption before page 5 commits | 40 durable records; checkpoint 4 |
| Interruption after commit, before export | 50 durable records; 40 exported; recoverable outbox |
| Search | Parameter-bound SQL and FTS5 with query-plan inspection |

The dated October validation records 27 automated tests and 14 desktop/mobile browser checks. The 30 November local review reran the 27-test acceptance suite. Historical cache, locator-index and MCP measurements are separate workloads, documented in [evidence methodology](EVIDENCE.md).

## Explore

- [Run the application](TECHNICAL_GUIDE.md)
- [Technical walkthrough](WALKTHROUGH.md)
- [Architecture](ARCHITECTURE.md)
- [Security and deployment scope](SECURITY.md)
- [Source rights](../RIGHTS.md)
