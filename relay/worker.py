"""Standalone synthetic ingestion worker. It imports no dashboard or HTTP server."""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from src.storage import Ledger
from src.normalizer import normalize
from relay.dataset import ACCOUNT, FOLDER, SINCE, pages, manifest
from relay.search import project

def retry_sharing(operation):
    """Bounded retry for Windows readers/AV holding a replace target briefly."""
    for attempt in range(31):
        try:
            return operation()
        except PermissionError:
            if attempt == 30:
                raise
            time.sleep(0.05)

def write_json(path, body):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(body, indent=2), encoding="utf-8")
    retry_sharing(lambda: temporary.replace(path))

def run(folder, action="initial", delay=0):
    folder = Path(folder).resolve()
    if not folder.is_relative_to(Path(__file__).resolve().parents[1]/".runtime"):
        raise ValueError("Worker output must stay inside the synthetic portfolio workspace")
    folder.mkdir(parents=True, exist_ok=True)
    exports = folder / "exports"
    exports.mkdir(exist_ok=True)
    ledger = Ledger(folder / "ledger.sqlite3")
    recovered = retry_sharing(lambda: ledger.recover(exports))
    version = 2 if action == "delta" or ledger.meta("dataset_version") == "2" else 1
    feed = pages(version)
    if action == "delta":
        ledger.set_meta("dataset_version", "2")
    checkpoint = ledger.checkpoint(ACCOUNT, FOLDER)
    start = 0 if action in ("initial","fault_before","fault_after","replay") else (int(checkpoint["url"].rsplit("/",1)[1]) if checkpoint else 0)
    if action == "delta":
        start = 12
    run_id = "demo_" + uuid.uuid4().hex
    ledger.start(run_id)
    write_json(folder / "fixture.json", manifest())
    for page_index in range(start, len(feed)):
        records = [normalize(raw, ACCOUNT) for raw in feed[page_index]]
        if action == "fault_before" and page_index == 4:
            # Real abrupt process termination while the source transaction is open:
            # message/revision writes happened, checkpoint statement has not.
            def interrupt(statement):
                if statement.lstrip().upper().startswith("INSERT INTO CHECKPOINTS"):
                    os._exit(71)
            ledger.db.set_trace_callback(interrupt)
        counts = ledger.ingest_page(run_id, ACCOUNT, records, folder=FOLDER,
            checkpoint={"since": SINCE, "url": "synthetic://bulletins/page/%d" % (page_index+1),
                        "complete": page_index == len(feed)-1})
        if action == "fault_after" and page_index == 4:
            os._exit(72)  # Commit persisted, export intentionally not reached.
        retry_sharing(lambda: ledger.export_pending(exports))
        project(folder / "ledger.sqlite3", folder / "search.sqlite3")
        write_json(folder / "progress.json", {"state":"RUNNING", "page":page_index+1,
            "pages":len(feed), "run_id":run_id,"counts":counts,"recovered_exports":len(recovered),
            "stage":"Committed page + outbox + search projection"})
        if delay:
            time.sleep(delay)
    ledger.finish(run_id, "COMPLETE")
    retry_sharing(lambda: ledger.export_pending(exports))
    project(folder / "ledger.sqlite3", folder / "search.sqlite3")
    write_json(folder / "progress.json", {"state":"COMPLETE","page":len(feed),"pages":len(feed),
        "run_id":run_id,"counts":ledger.counts(run_id),"recovered_exports":len(recovered),
        "dashboard_imported": any(name == "app" or name == "http.server" for name in sys.modules),
        "stage":"Source pages committed; export and search projection complete"})
    ledger.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", required=True)
    parser.add_argument("--action", choices=["initial","fault_before","fault_after","resume","delta","replay"], default="initial")
    parser.add_argument("--delay", type=float, default=0)
    args = parser.parse_args()
    run(args.folder, args.action, args.delay)
