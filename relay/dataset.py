"""Versioned, authored synthetic bulletins. No network, files or private config."""
import copy
import hashlib
import json

ACCOUNT = "operator@example.invalid"
FOLDER = "synthetic-inbox"
SINCE = "2026-10-01T00:00:00Z"
SEED = 42
TOPICS = ("Reliability", "Data engineering", "Automation", "Security")
SOURCES = ("Northstar Notes", "Cedar Systems", "Atlas Workshop", "Harbour Engineering")
BODIES = (
    "Checkpoint recovery keeps a committed transaction durable. SQLite WAL and a transactional outbox allow restart without losing a bulletin. Verify the checkpoint before resuming the next page.",
    "Source lineage connects each record to its original payload hash. Parameterized SQL and a provenance index make data quality inspectable. Preserve the source identity when normalizing a bulletin.",
    "Bounded retry and pagination make automation predictable. A single writer processes each page, reports progress and resumes from a committed cursor. Duplicate delivery must remain safe.",
    "Read-only integration limits authority. Reject arbitrary file paths and SQL, keep credentials outside the demonstration and expose only allowlisted operations. Synthetic data is safe to inspect.",
)

def raw_message(i, changed=False):
    topic = i % 4
    body = BODIES[topic] + " Synthetic bulletin %03d, fixture seed 42." % i
    if changed:
        body += " Revision two adds a reviewed recovery note."
    return {
        "id": "bulletin-%03d" % i,
        "internetMessageId": "<bulletin-%03d@bulletins.example.invalid>" % i,
        "conversationId": "synthetic-thread-%02d" % (i // 5),
        "subject": "%s / field note %03d" % (TOPICS[topic], i),
        "from": {"emailAddress": {"name": SOURCES[topic], "address": "source-%d@example.invalid" % topic}},
        "sender": {"emailAddress": {"name": SOURCES[topic], "address": "source-%d@example.invalid" % topic}},
        "toRecipients": [{"emailAddress": {"name": "Demo operator", "address": ACCOUNT}}],
        "receivedDateTime": "2026-10-%02dT09:%02d:00Z" % (1 + i // 60, i % 60),
        "sentDateTime": "2026-10-%02dT09:%02d:00Z" % (1 + i // 60, i % 60),
        "body": {"contentType": "text", "content": body},
        "isRead": False, "isDraft": False, "hasAttachments": False,
        "parentFolderId": FOLDER, "categories": [TOPICS[topic]],
    }

def pages(version=1):
    rows = [raw_message(i, version == 2 and i < 5) for i in range(100)]
    result = [rows[i:i+10] for i in range(0, 100, 10)]
    result += [copy.deepcopy(rows[:10]), copy.deepcopy(rows[10:20])]
    if version == 2:
        result.append([raw_message(i, True) for i in range(5)] + [raw_message(i) for i in range(100, 105)])
    return result

def expected(version=1):
    return [raw_message(i, version == 2 and i < 5) for i in range(105 if version == 2 else 100)]

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()

def manifest():
    return {"fixture_version": 1, "seed": SEED, "unique_initial": 100,
            "initial_pages": 12, "duplicate_deliveries": 20, "delta_new": 5,
            "delta_updates": 5, "raw_fixture_sha256": digest(pages()),
            "data_classification": "Entirely authored synthetic engineering bulletins"}
