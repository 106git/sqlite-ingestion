"""Bounded demo orchestration over the reused ledger; no production paths."""

import collections
import json
import re
import sqlite3
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from src.normalizer import normalize, content_hash
from relay.dataset import ACCOUNT, FOLDER, expected, digest
from relay.search import readonly
from relay.worker import write_json

PROJECT = Path(__file__).resolve().parents[1]
ACTIONS = {
    "initial",
    "fault_before",
    "fault_after",
    "resume",
    "replay",
    "delta",
    "verify",
    "headless",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def export_records(folder):
    rows = []
    for path in sorted((Path(folder) / "exports").glob("messages_*.jsonl")):
        rows.extend(
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        )
    return rows


def inspect(folder):
    folder = Path(folder)
    path = folder / "ledger.sqlite3"
    result = {
        "messages": 0,
        "revisions": 0,
        "exported": 0,
        "pending_exports": 0,
        "checkpoint": 0,
        "pages": 12,
        "duplicates": 0,
        "updates": 0,
        "dataset_version": 1,
        "runs": [],
        "topics": [],
        "search_documents": 0,
        "recovered_exports": 0,
    }
    if not path.exists():
        return result
    with readonly(path) as db:
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"messages", "revisions", "checkpoints", "runs", "metadata"}.issubset(
            tables
        ):
            result["initializing"] = True
            return result
        result["messages"] = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        result["revisions"] = db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0]
        cp = db.execute(
            "SELECT url,complete FROM checkpoints WHERE account=? AND folder=?",
            (ACCOUNT, FOLDER),
        ).fetchone()
        if cp:
            result["checkpoint"] = int(cp["url"].rsplit("/", 1)[1])
            result["checkpoint_complete"] = bool(cp["complete"])
        result["runs"] = [
            dict(r)
            for r in db.execute(
                "SELECT run_id,state,counts FROM runs ORDER BY started_at DESC LIMIT 6"
            )
        ]
        for r in result["runs"]:
            c = json.loads(r["counts"])
            r["counts"] = c
            result["duplicates"] += c["unchanged"]
            result["updates"] += c["updated"]
        v = db.execute(
            "SELECT value FROM metadata WHERE key='dataset_version'"
        ).fetchone()
        result["dataset_version"] = int(v[0]) if v else 1
    result["pages"] = 13 if result["dataset_version"] == 2 else 12
    result["exported"] = len(export_records(folder))
    result["pending_exports"] = max(0, result["revisions"] - result["exported"])
    if (folder / "search.sqlite3").exists():
        with readonly(folder / "search.sqlite3") as db:
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='research_insights'"
            ).fetchone():
                result["search_documents"] = db.execute(
                    "SELECT COUNT(*) FROM research_insights"
                ).fetchone()[0]
                result["topics"] = [
                    dict(r)
                    for r in db.execute(
                        "SELECT topic,COUNT(*) AS count FROM research_insights GROUP BY topic ORDER BY topic"
                    )
                ]
    try:
        result["recovered_exports"] = json.loads(
            (folder / "progress.json").read_text()
        )["recovered_exports"]
    except (OSError, ValueError, KeyError):
        pass
    return result


def verify(folder):
    folder = Path(folder)
    facts = inspect(folder)
    if not (folder / "ledger.sqlite3").exists():
        raise ValueError("Run a scenario before verifying")
    with readonly(folder / "ledger.sqlite3") as db:
        actual = [
            (r["graph_message_id"], r["content_hash"])
            for r in db.execute(
                "SELECT graph_message_id,content_hash FROM messages ORDER BY graph_message_id"
            )
        ]
        revisions = [
            json.loads(r[0])
            for r in db.execute("SELECT record FROM revisions ORDER BY sequence")
        ]
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
    ideal = sorted(
        (r["id"], content_hash(normalize(r, ACCOUNT)))
        for r in expected(facts["dataset_version"])
    )
    exports = export_records(folder)
    key = lambda row: (row["graph_message_id"], row["content_hash"], row["event_type"])
    exported_keys = collections.Counter(key(r) for r in exports)
    revision_keys = collections.Counter(key(r) for r in revisions)
    checks = [
        {"name": "SQLite integrity", "pass": integrity == "ok", "detail": integrity},
        {
            "name": "Expected unique identities",
            "pass": len(actual) == len(ideal),
            "detail": "%d / %d" % (len(actual), len(ideal)),
        },
        {
            "name": "Semantic source parity",
            "pass": actual == ideal,
            "detail": "SHA-256 over sorted identity/content-hash pairs",
        },
        {
            "name": "Transactional checkpoint complete",
            "pass": facts.get("checkpoint_complete", False)
            and facts["checkpoint"] == facts["pages"],
            "detail": "Page %d / %d" % (facts["checkpoint"], facts["pages"]),
        },
        {
            "name": "Outbox/export parity",
            "pass": exported_keys == revision_keys,
            "detail": "%d durable revisions / %d exported"
            % (len(revisions), len(exports)),
        },
        {
            "name": "Search projection parity",
            "pass": facts["search_documents"] == len(ideal),
            "detail": "%d searchable documents" % facts["search_documents"],
        },
    ]
    result = {
        "at": now(),
        "status": "PASS" if all(c["pass"] for c in checks) else "INCOMPLETE",
        "checks": checks,
        "semantic_sha256": digest(actual),
        "expected_sha256": digest(ideal),
        "synthetic": True,
        "facts": facts,
    }
    write_json(folder / "verification.json", result)
    return result


class BusyError(Exception):
    pass


class Engine:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if not self.root.is_relative_to(PROJECT / ".runtime"):
            raise ValueError(
                "Demo state must stay inside this portfolio's .runtime directory"
            )
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self._schedule_lock = threading.Lock()
        self.thread = None
        self.state = "READY"
        self.active = None
        self.error = None
        self.headless = None
        self.events = []
        self.last_facts = inspect(self.root / "absent")
        self.observed_at = now()
        pointer = self.root / "active.json"
        if pointer.exists():
            key = json.loads(pointer.read_text()).get("session", "")
            if not re.fullmatch(r"session_[a-f0-9]{12}", key):
                raise ValueError("Invalid demo session pointer")
            self.active = self.root / key
            self.state = "RECOVERY_REQUIRED"
            if (self.active / "progress.json").exists():
                prior = json.loads((self.active / "progress.json").read_text())
                if prior.get("state") == "COMPLETE":
                    self.state = "COMPLETE"
        self.event(
            "READY", "Offline workspace ready. No network or private configuration."
        )

    def event(self, name, detail):
        self.events.insert(0, {"at": now(), "name": name, "detail": detail})
        self.events = self.events[:35]

    def status(self):
        busy_before = self.lock.locked() or bool(self.thread and self.thread.is_alive())
        read_status = "CURRENT"
        try:
            facts = (
                inspect(self.active) if self.active else inspect(self.root / "absent")
            )
            self.last_facts = facts
            self.observed_at = now()
        except (
            sqlite3.OperationalError,
            PermissionError,
            FileNotFoundError,
            json.JSONDecodeError,
        ) as exc:
            if not busy_before:
                raise
            facts = self.last_facts
            read_status = "RETRYING"
            self.read_diagnostic = {
                "type": type(exc).__name__,
                "detail": str(exc),
                "at": now(),
            }
        verification = None
        if self.active and (self.active / "verification.json").exists():
            verification = json.loads((self.active / "verification.json").read_text())
        busy = (
            busy_before
            or self.lock.locked()
            or bool(self.thread and self.thread.is_alive())
        )
        return {
            "state": self.state,
            "busy": busy,
            "error": self.error,
            "facts": facts,
            "read_status": read_status,
            "observed_at": self.observed_at,
            "events": self.events[:],
            "verification": verification,
            "headless": self.headless,
            "session": self.active.name if self.active else None,
            "network": "DISABLED_BY_DESIGN",
            "sqlite_version": sqlite3.sqlite_version,
        }

    def execute(self, action, delay=0):
        if action not in ACTIONS:
            raise ValueError("Action is not allowlisted")
        if not self.lock.acquire(blocking=False):
            raise BusyError("A demo worker is already running")
        try:
            if (
                action not in {"initial", "fault_before", "fault_after", "headless"}
                and not self.active
            ):
                raise ValueError("Start a scenario first")
            if action == "delta":
                f = inspect(self.active)
                if self.state != "COMPLETE" or f["dataset_version"] != 1:
                    raise ValueError("Delta requires a completed initial dataset")
            if action == "replay" and self.state != "COMPLETE":
                raise ValueError("Replay requires a completed scenario")
            if action == "resume" and self.state not in {
                "INTERRUPTED",
                "RECOVERY_REQUIRED",
                "ERROR",
            }:
                raise ValueError("Resume requires an interrupted scenario")
            if action == "verify":
                self.event(
                    "VERIFY",
                    "Checking SQLite, identity, checkpoint, exports and projection.",
                )
                return verify(self.active)
            if action in {"initial", "fault_before", "fault_after"}:
                self.active = self.root / ("session_" + uuid.uuid4().hex[:12])
                self.active.mkdir()
                self.last_facts = inspect(self.root / "absent")
                self.observed_at = now()
                write_json(self.root / "active.json", {"session": self.active.name})
            folder = self.active
            previous_state = self.state
            if action == "headless":
                folder = self.root / ("headless_" + uuid.uuid4().hex[:12])
                folder.mkdir()
            self.state = "RUNNING"
            self.error = None
            self.event("START", action.replace("_", " ") + " / isolated child process")
            command = [
                sys.executable,
                "-B",
                "-m",
                "relay.worker",
                "--folder",
                str(folder),
                "--action",
                "initial" if action == "headless" else action,
                "--delay",
                str(delay),
            ]
            try:
                process = subprocess.run(
                    command, cwd=PROJECT, capture_output=True, text=True, timeout=40
                )
            except subprocess.TimeoutExpired:
                self.state = "ERROR"
                self.error = (
                    "Synthetic worker timed out; resume to recover committed pages."
                )
                self.event("ERROR", self.error)
                raise
            if process.returncode in {71, 72}:
                self.state = "INTERRUPTED"
                boundary = (
                    "before commit"
                    if process.returncode == 71
                    else "after commit, before export"
                )
                self.event(
                    "INTERRUPTED",
                    "Child terminated " + boundary + ". Durable state is inspectable.",
                )
            elif process.returncode:
                self.state = "ERROR"
                self.error = "Synthetic worker failed; see local diagnostic."
                write_json(folder / "error.json", {"stderr": process.stderr[-3000:]})
                self.event("ERROR", self.error)
                raise RuntimeError(self.error)
            else:
                result = verify(folder)
                if action == "headless":
                    self.headless = {
                        "status": result["status"],
                        "messages": result["facts"]["messages"],
                        "semantic_sha256": result["semantic_sha256"],
                        "dashboard_imported": json.loads(
                            (folder / "progress.json").read_text()
                        )["dashboard_imported"],
                    }
                    self.event(
                        "HEADLESS",
                        "Worker completed and verified without importing the HTTP/dashboard layer.",
                    )
                    self.state = previous_state
                else:
                    self.state = "COMPLETE"
                    self.event(
                        "COMPLETE",
                        "%d unique bulletins; integrity %s."
                        % (result["facts"]["messages"], result["status"]),
                    )
            return self.status()
        finally:
            self.lock.release()

    def start(self, action):
        if action not in ACTIONS:
            raise ValueError("Action is not allowlisted")
        if self.lock.locked():
            raise BusyError("A demo worker is already running")

        def task():
            try:
                self.execute(action, delay=0.18)
            except Exception as exc:
                self.error = str(exc)
                self.state = "ERROR"
                self.event("ERROR", str(exc))

        # Hold a separate scheduling mutex while thread reaches execute.
        with self._schedule_lock:
            if self.thread and self.thread.is_alive():
                raise BusyError("A demo worker is already running")
            self.thread = threading.Thread(target=task, daemon=True)
            self.thread.start()
        return {"accepted": True, "action": action}
