import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from relay.dataset import ACCOUNT
from relay.search import project


class ProjectionTest(unittest.TestCase):
    def test_delta_reconciles_updates_and_removals_without_rewriting_others(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.db"
            search = Path(directory) / "search.db"
            with closing(sqlite3.connect(ledger)) as db:
                db.execute("CREATE TABLE messages(source_account, graph_message_id, content_hash, record)")
                for n, word in enumerate(("retained", "obsolete", "removed")):
                    self.insert(db, n, word)
                db.commit()
                project(ledger, search)
                with closing(sqlite3.connect(search)) as index:
                    before = index.execute("SELECT rowid FROM insight_fts WHERE insight_fts MATCH 'retained'").fetchone()
                    db.execute("DELETE FROM messages WHERE graph_message_id <> 'bulletin-0'")
                    self.insert(db, 1, "replacement")
                    db.commit()
                    project(ledger, search)
                    project(ledger, search)
                    self.assertEqual(index.execute("SELECT rowid FROM insight_fts WHERE insight_fts MATCH 'retained'").fetchone(), before)
                    self.assertEqual(index.execute("SELECT count(*) FROM insight_fts").fetchone(), (2,))
                    self.assertEqual(index.execute("SELECT count(*) FROM insight_fts WHERE insight_fts MATCH 'obsolete OR removed'").fetchone(), (0,))
                    self.assertEqual(index.execute("SELECT count(*) FROM insight_fts WHERE insight_fts MATCH 'replacement'").fetchone(), (1,))

    @staticmethod
    def insert(db, n, word):
        ident = f"bulletin-{n}"
        body = json.dumps(dict(graph_message_id=ident, source_account=ACCOUNT,
                               received_at="2026-10-01", subject=word, body_text=word))
        db.execute("INSERT INTO messages VALUES(?,?,?,?)", (ACCOUNT, ident, word, body))
