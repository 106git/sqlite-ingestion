"""Structured audit events with an allowlisted, non-content payload."""

import json
import logging
from datetime import datetime, timezone

FIELDS = {
    "route_path",
    "method",
    "link_kind",
    "graph_responses",
    "result",
    "mailbox",
    "requested",
    "retrieved",
    "pages",
    "retry",
    "status",
    "delay_seconds",
    "storage_path",
    "discovered",
    "new",
    "updated",
    "unchanged",
    "failed",
    "removed",
    "outside_window",
    "run_state",
    "error_type",
    "sync_since",
    "resumed",
    "folder_count",
}


def utcnow():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Audit:
    def __init__(self, run_id, path=None):
        self.run_id = run_id
        self.logger = logging.getLogger(f"outlook.audit.{run_id}")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.logger.handlers.clear()
        self.handler = None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.handler = logging.FileHandler(path, encoding="utf-8")
            self.logger.addHandler(self.handler)

    def event(self, event, **fields):
        if set(fields) - FIELDS:
            raise ValueError("Unapproved audit field; email content/secrets cannot be logged.")
        payload = {"timestamp_utc": utcnow(), "run_id": self.run_id, "event": event, **fields}
        self.logger.info(json.dumps(payload, ensure_ascii=True))

    def close(self):
        if self.handler:
            self.logger.removeHandler(self.handler)
            self.handler.close()
