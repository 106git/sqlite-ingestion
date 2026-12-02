"""Contract tests run against real SQLite, child processes and local HTTP."""
from contextlib import closing
import hashlib
import http.client
import json
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from app import create_server, ROOT
from relay.engine import Engine, inspect, verify, BusyError
from relay.search import query, document, readonly
from relay.dataset import manifest, pages
from relay.worker import write_json

class DemoTest(unittest.TestCase):
    def setUp(self):
        (ROOT/".runtime"/"tests").mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/".runtime"/"tests")
        self.engine=Engine(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()
    def complete(self):
        self.engine.execute("initial")
        return self.engine.status()
    def test_initial_ingestion_and_integrity(self):
        s=self.complete()
        self.assertEqual(s["facts"]["messages"],100)
        self.assertEqual(s["facts"]["revisions"],100)
        self.assertEqual(s["facts"]["duplicates"],20)
        self.assertEqual(s["facts"]["checkpoint"],12)
        self.assertEqual(s["verification"]["status"],"PASS")
    def test_before_commit_process_crash_rolls_back(self):
        self.engine.execute("fault_before")
        s=self.engine.status()
        self.assertEqual(s["state"],"INTERRUPTED")
        self.assertEqual(s["facts"]["messages"],40)
        self.assertEqual(s["facts"]["checkpoint"],4)
        self.assertEqual(s["facts"]["exported"],40)
        self.engine=Engine(self.temp.name)  # Recreate controller, not just worker.
        self.engine.execute("resume")
        self.assertEqual(verify(self.engine.active)["status"],"PASS")
        self.assertEqual(inspect(self.engine.active)["revisions"],100)
    def test_after_commit_crash_preserves_checkpoint_and_recovers_outbox(self):
        self.engine.execute("fault_after")
        f=self.engine.status()["facts"]
        self.assertEqual((f["messages"],f["checkpoint"],f["exported"],f["pending_exports"]),(50,5,40,10))
        self.engine=Engine(self.temp.name)
        self.engine.execute("resume")
        self.assertEqual(verify(self.engine.active)["status"],"PASS")
        self.assertEqual(inspect(self.engine.active)["revisions"],100)
        self.assertGreaterEqual(inspect(self.engine.active)["recovered_exports"],1)
    def test_recovery_matches_clean_semantic_digest(self):
        clean=self.complete()["verification"]["semantic_sha256"]
        self.engine.execute("fault_after")
        self.engine.execute("resume")
        self.assertEqual(self.engine.status()["verification"]["semantic_sha256"],clean)
    def test_replay_is_idempotent(self):
        clean=self.complete()["verification"]["semantic_sha256"]
        self.engine.execute("replay")
        s=self.engine.status()
        self.assertEqual(s["facts"]["revisions"],100)
        self.assertEqual(s["verification"]["semantic_sha256"],clean)
    def test_delta_revisions_and_second_replay(self):
        self.complete()
        self.engine.execute("delta")
        s=self.engine.status()
        self.assertEqual((s["facts"]["messages"],s["facts"]["revisions"]),(105,110))
        self.assertEqual(s["verification"]["status"],"PASS")
        self.engine.execute("replay")
        self.assertEqual(inspect(self.engine.active)["revisions"],110)
        self.assertEqual(verify(self.engine.active)["status"],"PASS")
    def test_literal_fts_and_topic(self):
        self.complete()
        r=query(self.engine.active,text="checkpoint")
        self.assertEqual(r["count"],25)
        self.assertIn("MATCH ?",r["sql"])
        self.assertTrue(r["plan"])
        self.assertEqual(query(self.engine.active,text="lineage",topic="Data engineering")["count"],25)
    def test_projection_wal_preserves_concurrent_reader_snapshot(self):
        self.complete()
        with readonly(self.engine.active/"search.sqlite3") as reader:
            reader.execute("BEGIN")
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM research_insights").fetchone()[0],100)
            self.engine.execute("delta")
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM research_insights").fetchone()[0],100)
        self.assertEqual(query(self.engine.active,text="")["count"],105)
        self.assertEqual(verify(self.engine.active)["status"],"PASS")
    def test_named_queries_and_lineage(self):
        self.complete()
        self.assertEqual(query(self.engine.active,"sources")["count"],4)
        r=query(self.engine.active,"lineage")
        self.assertEqual(r["count"],100)
        d=document(self.engine.active,r["rows"][0]["id"])
        self.assertEqual(d["source_provenance"]["classification"],"SYNTHETIC")
        self.assertEqual(len(d["content_hash"]),64)
        self.assertEqual(query(self.engine.active,"revisions")["count"],100)
    def test_injection_is_not_sql(self):
        self.complete()
        self.assertEqual(query(self.engine.active,text="' OR 1=1 --")["count"],0)
        with self.assertRaises(ValueError):query(self.engine.active,"DROP TABLE messages")
        with self.assertRaises(ValueError):query(self.engine.active,topic="anything")
    def test_source_connection_is_readonly(self):
        self.complete()
        with readonly(self.engine.active/"ledger.sqlite3") as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM messages")
    def test_integrity_detects_tamper(self):
        self.complete()
        with closing(sqlite3.connect(self.engine.active/"ledger.sqlite3")) as db:
            with db:
                db.execute("UPDATE messages SET content_hash='wrong' WHERE graph_message_id='bulletin-001'")
        self.assertEqual(verify(self.engine.active)["status"],"INCOMPLETE")
    def test_headless_without_dashboard_dependency(self):
        self.engine.execute("headless")
        self.assertEqual(self.engine.headless["status"],"PASS")
        self.assertEqual(self.engine.headless["messages"],100)
        self.assertFalse(self.engine.headless["dashboard_imported"])
        self.assertNotIn("from app", (ROOT/"relay/worker.py").read_text())
    def test_single_writer_and_allowlist(self):
        self.engine.lock.acquire()
        try:
            with self.assertRaises(BusyError):self.engine.execute("initial")
        finally:self.engine.lock.release()
        with self.assertRaises(ValueError):self.engine.execute("live")
    def test_worker_timeout_releases_writer_and_preserves_recovery(self):
        self.engine.execute("fault_after")
        with patch("relay.engine.subprocess.run",side_effect=subprocess.TimeoutExpired("worker",40)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.engine.execute("resume")
        self.assertEqual(self.engine.state,"ERROR")
        self.assertIn("timed out",self.engine.error)
        self.assertFalse(self.engine.lock.locked())
        self.assertEqual(inspect(self.engine.active)["messages"],50)
        self.engine.execute("resume")
        self.assertEqual(self.engine.status()["verification"]["status"],"PASS")
    def test_fixture_is_fixed_and_synthetic(self):
        self.assertEqual(manifest(),manifest())
        self.assertEqual(len(pages()),12)
        self.assertTrue(all(r["from"]["emailAddress"]["address"].endswith("@example.invalid") for page in pages() for r in page))
    def test_status_during_schema_initialisation(self):
        folder=Path(self.temp.name)/"opening"
        folder.mkdir()
        (folder/"ledger.sqlite3").touch()
        self.assertEqual(inspect(folder)["messages"],0)
        self.assertTrue(inspect(folder)["initializing"])
    def test_busy_status_marks_transient_snapshot_and_idle_errors_surface(self):
        self.engine.lock.acquire()
        try:
            with patch("relay.engine.inspect",side_effect=sqlite3.OperationalError("Synthetic schema transition")):
                status=self.engine.status()
                self.assertEqual(status["read_status"],"RETRYING")
                self.assertTrue(status["busy"])
                self.assertEqual(status["facts"]["messages"],0)
        finally:self.engine.lock.release()
        with patch("relay.engine.inspect",side_effect=sqlite3.OperationalError("Persistent error")):
            with self.assertRaises(sqlite3.OperationalError):self.engine.status()
    def test_metadata_transient_sharing_lock(self):
        target=Path(self.temp.name)/"metadata.json"
        original=Path.replace
        calls=[]
        def briefly_locked(source,destination):
            calls.append(1)
            if len(calls)==1:raise PermissionError("Synthetic transient sharing violation")
            return original(source,destination)
        with patch.object(Path,"replace",briefly_locked), patch("relay.worker.time.sleep"):
            write_json(target,{"status":"committed"})
        self.assertEqual(json.loads(target.read_text()),{"status":"committed"})
        self.assertEqual(len(calls),2)
    def test_vendored_source_hashes(self):
        provenance=json.loads((ROOT/"evidence/source-provenance.json").read_text())
        for f in provenance["source_files"]:
            content = (ROOT / f["file"]).read_bytes()
            hashes = {hashlib.sha256(content).hexdigest()}
            if b"\r" not in content:
                hashes.add(hashlib.sha256(content.replace(b"\n", b"\r\n")).hexdigest())
            self.assertIn(f["sha256"], hashes, f["file"])

class HTTPTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT/".runtime/tests").mkdir(parents=True,exist_ok=True)
        cls.temp=tempfile.TemporaryDirectory(dir=ROOT/".runtime/tests")
        cls.server=create_server(0,cls.temp.name)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.port=cls.server.server_port
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        if cls.server.engine.thread:cls.server.engine.thread.join(timeout=45)
        cls.server.server_close();cls.temp.cleanup()
    def call(self,path,method="GET",body=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=5)
        c.request(method,path,body=body,headers=headers or {})
        r=c.getresponse();data=r.read();status=r.status;head=dict(r.getheaders());c.close()
        return status,data,head
    def test_home_and_static(self):
        for path in ["/","/styles.css","/app.js","/favicon.svg"]:
            status,body,headers=self.call(path)
            self.assertEqual(status,200);self.assertTrue(body)
            self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
    def test_untrusted_host(self):
        self.assertEqual(self.call("/api/session",headers={"Host":"untrusted.invalid"})[0],403)
    def test_missing_control_token(self):
        self.assertEqual(self.call("/api/actions","POST",'{"action":"initial"}',{"Content-Type":"application/json","Origin":"http://127.0.0.1:%d"%self.port})[0],403)
    def test_cross_origin(self):
        self.assertEqual(self.call("/api/session",headers={"Origin":"https://example.invalid"})[0],403)
    def test_control_and_status(self):
        headers={"Content-Type":"application/json","Origin":"http://127.0.0.1:%d"%self.port,"X-Demo-Token":self.server.demo_token}
        self.assertEqual(self.call("/api/actions","POST",'{"action":"initial"}',headers)[0],202)
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            code,body,_=self.call("/api/status")
            self.assertEqual(code,200,body)
            state=json.loads(body)
            if state["state"]=="COMPLETE" and not state["busy"]:break
            time.sleep(.1)
        self.assertEqual(state["state"],"COMPLETE",state)
        self.assertEqual(state["facts"]["messages"],100)
        result=json.loads(self.call("/api/query?q=checkpoint")[1])
        self.assertEqual(result["count"],25)
    def test_unsupported_sql_and_paths(self):
        self.assertEqual(self.call("/api/query?sql=DELETE")[0],400)
        self.assertEqual(self.call("/../src/storage.py")[0],404)
        self.assertEqual(self.call("/api/code?id=../../private")[0],400)
    def test_invalid_action_and_large_body(self):
        headers={"Content-Type":"application/json","Origin":"http://127.0.0.1:%d"%self.port,"X-Demo-Token":self.server.demo_token}
        self.assertEqual(self.call("/api/actions","POST",'{"action":"publish"}',headers)[0],400)
        self.assertEqual(self.call("/api/actions","POST"," "*2100,headers)[0],413)
    def test_code_and_evidence(self):
        for ident in ["ledger","search","recovery","normalizer"]:
            self.assertEqual(self.call("/api/code?id="+ident)[0],200)
        self.assertEqual(self.call("/api/download")[0],200)
