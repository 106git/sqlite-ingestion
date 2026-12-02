# Technical walkthrough

Start the local application using the [technical guide](TECHNICAL_GUIDE.md). All scenarios below use generated records in isolated workspaces.

## Ingestion and replay

Run clean ingestion in **Operations lab**. The 120 deliveries produce 100 identities and 100 revisions. Replay the same input: counts and the semantic digest remain unchanged. Source identity and content hash determine whether input is a duplicate or a new revision.

## Failure before commit

Interrupt the worker before page 5 commits. The ledger retains 40 records and checkpoint 4. Resume ingestion and compare its completed digest with a clean run. The records and checkpoint share a transaction, preventing the cursor from advancing past unwritten data.

## Failure after commit

Interrupt after commit but before export. The ledger retains 50 records while export contains 40. Resume the worker to recover the outbox and complete ingestion. This exercises database durability and downstream consistency as separate concerns.

## Query and reader behaviour

Run a named FTS5 search and inspect its parameters, query plan and source lineage. The HTTP interface accepts named queries rather than arbitrary SQL. The concurrent-reader test checks that the earlier projection remains stable until its read transaction ends.

## Worker independence

Run headless verification. The worker completes without importing the HTTP application and uses a separate workspace from the active dashboard session.

## Results

The [dated acceptance receipt](../evidence/acceptance.json) and [evidence methodology](EVIDENCE.md) describe test conditions. Historical cache and locator-index measurements are separate from this application's generated-record workload. Production authentication, managed deployment and capacity testing remain deployment work.
