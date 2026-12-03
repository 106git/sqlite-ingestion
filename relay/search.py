"""Demo projection into the existing research schema and constrained real SQL."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from relay.dataset import ACCOUNT, TOPICS, SOURCES

SCHEMA = Path(__file__).with_name("schema.sql")
NAMED = {
    "search": "Full-text search",
    "sources": "Source volume",
    "lineage": "Provenance index",
    "revisions": "Revision history",
}


@contextmanager
def readonly(path):
    db = sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=3
    )
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    try:
        yield db
    finally:
        db.close()


def project(ledger_path, destination):
    """Reconcile the projection against one committed ledger snapshot."""
    db = sqlite3.connect(destination, timeout=5, uri=True)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        db.execute("ATTACH DATABASE ? AS ledger", (Path(ledger_path).resolve().as_uri() + "?mode=ro",))
        with db:
            db.execute("BEGIN IMMEDIATE")
            compatible = db.execute(
                "SELECT value FROM research_metadata WHERE key='projection_layout'"
            ).fetchone()
            if compatible is None or compatible[0] != "rowid-v1":
                db.execute("DELETE FROM insight_fts")
                db.execute("DELETE FROM research_messages")
                db.execute("INSERT OR REPLACE INTO research_metadata VALUES ('projection_layout', 'rowid-v1')")
            stale = db.execute("""
                SELECT current.message_key, insight.rowid AS fts_rowid
                FROM research_messages AS current
                LEFT JOIN research_insights AS insight ON insight.message_key=current.message_key
                LEFT JOIN ledger.messages AS source ON source.source_account=? AND source.graph_message_id=current.message_key
                WHERE source.graph_message_id IS NULL OR source.content_hash IS NOT current.content_hash
            """, (ACCOUNT,)).fetchall()
            db.executemany("DELETE FROM insight_fts WHERE rowid=?", ((r["fts_rowid"],) for r in stale))
            db.executemany("DELETE FROM research_messages WHERE message_key=?", ((r["message_key"],) for r in stale))
            changed = db.execute("""
                SELECT graph_message_id, source.content_hash, record
                FROM ledger.messages AS source
                WHERE source.source_account=? AND NOT EXISTS (
                    SELECT 1 FROM research_messages WHERE message_key=source.graph_message_id
                )
                ORDER BY graph_message_id
            """, (ACCOUNT,)).fetchall()
            _populate(db, changed)
    finally:
        db.close()


def _populate(db, records):
    for row in records:
        item = json.loads(row["record"])
        i = int(row["graph_message_id"].split("-")[1])
        topic = TOPICS[i % 4]
        source = SOURCES[i % 4]
        ident = "synthetic-" + item["graph_message_id"]
        provenance = {
            "fixture": "synthetic://seed-42/" + item["graph_message_id"],
            "source_payload_sha256": row["content_hash"],
            "classification": "SYNTHETIC",
        }
        db.execute(
            "INSERT INTO research_messages(message_key,source_account,source_message_id,content_hash,source_provenance,insight_count,status) VALUES(?,?,?,?,?,1,'SYNTHETIC_PROJECTED')",
            (
                item["graph_message_id"],
                item["source_account"],
                item["graph_message_id"],
                row["content_hash"],
                json.dumps(provenance),
            ),
        )
        insight = db.execute(
            """INSERT INTO research_insights(insight_id,message_key,source_id,source_name,email_date,
            content_hash,source_provenance,insight_type,topic,topics,insight_summary,evidence_text,source_field,span_start,span_end)
            VALUES(?,?,?,?,?,?,?,'ENGINEERING_NOTE',?,?,?,?, 'body_text',0,?)""",
            (
                ident,
                item["graph_message_id"],
                "source-%d" % (i % 4),
                source,
                item["received_at"],
                row["content_hash"],
                json.dumps(provenance),
                topic,
                json.dumps([topic]),
                item["subject"],
                item["body_text"],
                len(item["body_text"]),
            ),
        )
        db.execute(
            "INSERT INTO insight_fts(rowid,insight_id,insight_summary,evidence_text,terms) VALUES(?,?,?,?,?)",
            (insight.lastrowid, ident, item["subject"], item["body_text"], topic),
        )


def query(folder, name="search", text="checkpoint", topic=""):
    if name not in NAMED:
        raise ValueError("Unknown named query")
    if len(text) > 100 or len(topic) > 40:
        raise ValueError("Search input is too long")
    folder = Path(folder)
    target = folder / ("ledger.sqlite3" if name == "revisions" else "search.sqlite3")
    if not target.exists():
        return {
            "rows": [],
            "columns": [],
            "sql": "",
            "parameters": [],
            "plan": [],
            "count": 0,
            "note": "Run a scenario to create the synthetic index.",
        }
    params = []
    if name == "search":
        clauses = []
        if text.strip():
            # Literal token terms, never caller-controlled FTS operators.
            phrase = " AND ".join(
                '"' + t.replace('"', '""') + '"' for t in text.split()[:8]
            )
            clauses.append(
                "i.insight_id IN (SELECT insight_id FROM insight_fts WHERE insight_fts MATCH ?)"
            )
            params.append(phrase)
        if topic:
            if topic not in TOPICS:
                raise ValueError("Unknown topic")
            clauses.append("EXISTS (SELECT 1 FROM json_each(i.topics) WHERE value = ?)")
            params.append(topic)
        sql = "SELECT i.insight_id AS id, i.source_name AS source, i.topic, i.insight_summary AS title, i.content_hash AS sha256 FROM research_insights i"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY i.email_date, i.insight_id LIMIT 120"
    elif name == "sources":
        sql = "SELECT source_name AS source, topic, COUNT(*) AS bulletins FROM research_insights GROUP BY source_name, topic ORDER BY source_name"
    elif name == "lineage":
        sql = "SELECT insight_id AS id, source_name AS source, content_hash AS sha256, source_provenance AS provenance FROM research_insights ORDER BY insight_id LIMIT 120"
    else:
        sql = "SELECT sequence, json_extract(record,'$.graph_message_id') AS id, json_extract(record,'$.event_type') AS event, json_extract(record,'$.content_hash') AS sha256 FROM revisions ORDER BY sequence DESC LIMIT 120"
    with readonly(target) as db:
        plan = [dict(r) for r in db.execute("EXPLAIN QUERY PLAN " + sql, params)]
        rows = [dict(r) for r in db.execute(sql, params)]
    return {
        "rows": rows,
        "columns": list(rows[0]) if rows else [],
        "sql": sql,
        "parameters": params,
        "plan": plan,
        "count": len(rows),
        "name": NAMED[name],
        "note": "Real SQLite / FTS5; named read-only queries with bound values.",
    }


def document(folder, ident):
    if len(ident) > 80:
        raise ValueError("Invalid document identifier")
    path = Path(folder) / "search.sqlite3"
    if not path.exists():
        raise ValueError("The search index is not ready")
    with readonly(path) as db:
        row = db.execute(
            "SELECT insight_id,source_name,topic,insight_summary,evidence_text,content_hash,source_provenance FROM research_insights WHERE insight_id=?",
            (ident,),
        ).fetchone()
    if not row:
        raise ValueError("Unknown synthetic document")
    result = dict(row)
    result["source_provenance"] = json.loads(result["source_provenance"])
    return result
