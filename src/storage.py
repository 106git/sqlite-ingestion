"""SQLite ledger + transactional JSONL outbox; page and checkpoint commit together."""

import json
import os
import re
import sqlite3
from pathlib import Path

from src.errors import DataError
from src.logging_config import utcnow
from src.normalizer import content_hash

COUNTERS = ("discovered", "new", "updated", "unchanged", "removed", "failed", "outside_window")


def atomic_jsonl(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class Ledger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, state TEXT NOT NULL,
            counts TEXT NOT NULL, exported INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS messages (
            source_account TEXT NOT NULL, graph_message_id TEXT NOT NULL,
            internet_message_id TEXT, conversation_id TEXT, folder TEXT,
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, received_at TEXT,
            content_hash TEXT NOT NULL, ingestion_status TEXT NOT NULL,
            last_processed_at TEXT NOT NULL, run_id TEXT NOT NULL, record TEXT NOT NULL,
            PRIMARY KEY(source_account, graph_message_id)
        );
        CREATE TABLE IF NOT EXISTS revisions (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
            record TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS membership (
            account TEXT NOT NULL, folder TEXT NOT NULL, message_id TEXT NOT NULL,
            present INTEGER NOT NULL, PRIMARY KEY(account,folder,message_id)
        );
        CREATE TABLE IF NOT EXISTS checkpoints (
            account TEXT NOT NULL, folder TEXT NOT NULL, since TEXT NOT NULL,
            url TEXT NOT NULL, complete INTEGER NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(account,folder)
        );
        CREATE TABLE IF NOT EXISTS checkpoint_history (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL,
            folder TEXT NOT NULL, run_id TEXT NOT NULL, since TEXT NOT NULL,
            complete INTEGER NOT NULL, recorded_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS message_conversation
            ON messages(source_account, conversation_id);
        CREATE INDEX IF NOT EXISTS message_received ON messages(source_account, received_at);
        """)
        version = self.meta("schema_version")
        if version not in (None, "1"):
            raise DataError("Unsupported ledger schema version; refusing to alter it.")
        self.set_meta("schema_version", "1")

    def meta(self, key):
        row = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key, value):
        with self.db:
            self.db.execute(
                "INSERT INTO metadata VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def start(self, run_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise DataError("Invalid run identifier.")
        with self.db:
            self.db.execute(
                "INSERT INTO runs(run_id,started_at,state,counts) VALUES (?,?,?,?)",
                (run_id, utcnow(), "RUNNING", json.dumps(dict.fromkeys(COUNTERS, 0))),
            )

    def finish(self, run_id, state):
        with self.db:
            self.db.execute("UPDATE runs SET state=? WHERE run_id=?", (state, run_id))

    def counts(self, run_id):
        row = self.db.execute("SELECT counts FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return dict(dict.fromkeys(COUNTERS, 0), **json.loads(row["counts"]))

    def fail_batch(self, run_id, count):
        with self.db:
            counts = self.counts(run_id)
            counts["failed"] += count
            counts["discovered"] += count
            self.db.execute("UPDATE runs SET counts=? WHERE run_id=?", (json.dumps(counts), run_id))

    def previous(self, account, message_id):
        row = self.db.execute(
            "SELECT record FROM messages WHERE source_account=? AND graph_message_id=?",
            (account, message_id),
        ).fetchone()
        return json.loads(row["record"]) if row else None

    def checkpoint(self, account, folder):
        row = self.db.execute(
            "SELECT * FROM checkpoints WHERE account=? AND folder=?", (account, folder)
        ).fetchone()
        return dict(row) if row else None

    def _checkpoint(self, account, folder, since, url, complete, run_id):
        now = utcnow()
        self.db.execute(
            """INSERT INTO checkpoints VALUES(?,?,?,?,?,?)
            ON CONFLICT(account,folder) DO UPDATE SET
            since=excluded.since,url=excluded.url,complete=excluded.complete,
            updated_at=excluded.updated_at""",
            (account, folder, since, url, int(complete), now),
        )
        self.db.execute(
            """INSERT INTO checkpoint_history(account,folder,run_id,since,complete,recorded_at)
            VALUES(?,?,?,?,?,?)""",
            (account, folder, run_id, since, int(complete), now),
        )

    def initialize_checkpoint(self, account, folder, since, url, run_id):
        with self.db:
            self._checkpoint(account, folder, since, url, False, run_id)

    def ingest_page(
        self,
        run_id,
        account,
        items,
        folder=None,
        checkpoint=None,
        checkpoint_folder=None,
        page_metrics=None,
    ):
        """items: normalized records, local removal markers, or out-of-window markers."""
        now = utcnow()
        counts = self.counts(run_id)
        with self.db:
            for item in items:
                counts["discovered"] += 1
                message_id = item["graph_message_id"]
                if item.get("_outside_window"):
                    counts["outside_window"] += 1
                    continue
                if item.get("_removed"):
                    membership = self.db.execute(
                        "SELECT present FROM membership "
                        "WHERE account=? AND folder=? AND message_id=?",
                        (account, folder, message_id),
                    ).fetchone()
                    if membership is not None and membership["present"] == 0:
                        counts["unchanged"] += 1
                        continue
                    self.db.execute(
                        "INSERT OR REPLACE INTO membership VALUES(?,?,?,0)",
                        (account, folder, message_id),
                    )
                    event = {
                        "event_type": "removed_from_folder",
                        "source_account": account,
                        "graph_message_id": message_id,
                        "folder": folder,
                        "observed_at": now,
                        "run_id": run_id,
                        "mailbox_modified": False,
                    }
                    self.db.execute(
                        "INSERT INTO revisions(run_id,record) VALUES(?,?)",
                        (run_id, json.dumps(event)),
                    )
                    counts["removed"] += 1
                    continue
                if item["source_account"] != account:
                    raise DataError("Source-account mismatch.")
                digest = content_hash(item)
                old = self.db.execute(
                    "SELECT content_hash,first_seen_at FROM messages "
                    "WHERE source_account=? AND graph_message_id=?",
                    (account, message_id),
                ).fetchone()
                kind = (
                    "new"
                    if old is None
                    else ("unchanged" if old["content_hash"] == digest else "updated")
                )
                counts[kind] += 1
                first = old["first_seen_at"] if old else now
                self.db.execute(
                    """INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(source_account,graph_message_id) DO UPDATE SET
                    internet_message_id=excluded.internet_message_id,
                    conversation_id=excluded.conversation_id,folder=excluded.folder,
                    last_seen_at=excluded.last_seen_at,received_at=excluded.received_at,
                    content_hash=excluded.content_hash,ingestion_status=excluded.ingestion_status,
                    last_processed_at=excluded.last_processed_at,run_id=excluded.run_id,
                    record=excluded.record""",
                    (
                        account,
                        message_id,
                        item["internet_message_id"],
                        item["conversation_id"],
                        item["parent_folder_id"],
                        first,
                        now,
                        item["received_at"],
                        digest,
                        "INGESTED",
                        now,
                        run_id,
                        json.dumps(item, ensure_ascii=False),
                    ),
                )
                effective_folder = folder or item.get("parent_folder_id")
                if effective_folder:
                    self.db.execute(
                        "INSERT OR REPLACE INTO membership VALUES(?,?,?,1)",
                        (account, effective_folder, message_id),
                    )
                if kind != "unchanged":
                    event = dict(
                        item,
                        event_type=kind,
                        content_hash=digest,
                        first_seen_at=first,
                        observed_at=now,
                        run_id=run_id,
                    )
                    self.db.execute(
                        "INSERT INTO revisions(run_id,record) VALUES(?,?)",
                        (run_id, json.dumps(event, ensure_ascii=False)),
                    )
            if checkpoint:
                self._checkpoint(
                    account,
                    checkpoint_folder or folder,
                    checkpoint["since"],
                    checkpoint["url"],
                    checkpoint["complete"],
                    run_id,
                )
            if page_metrics is not None:
                self.db.execute(
                    "INSERT INTO metadata VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    ("historical_stats:" + run_id, json.dumps(page_metrics)),
                )
            self.db.execute(
                "UPDATE runs SET counts=?,exported=0 WHERE run_id=?",
                (json.dumps(counts), run_id),
            )
        return counts

    def export_pending(self, directory):
        paths = []
        for run in self.db.execute("SELECT * FROM runs WHERE exported=0"):
            if not re.fullmatch(r"[A-Za-z0-9_-]+", run["run_id"]):
                raise DataError("Invalid stored run identifier.")
            events = self.db.execute(
                "SELECT record FROM revisions WHERE run_id=? ORDER BY sequence", (run["run_id"],)
            )
            path = Path(directory) / ("messages_" + run["run_id"] + ".jsonl")
            atomic_jsonl(path, (json.loads(e["record"]) for e in events))
            with self.db:
                self.db.execute("UPDATE runs SET exported=1 WHERE run_id=?", (run["run_id"],))
            paths.append(path)
        return paths

    def recover(self, directory):
        # Replay the durable outbox before classifying prior interrupted runs.
        paths = self.export_pending(directory)
        with self.db:
            self.db.execute("UPDATE runs SET state='INTERRUPTED' WHERE state='RUNNING'")
        return paths

    def close(self):
        self.db.close()
