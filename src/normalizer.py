"""Deterministic normalized content, retaining fact/provenance without inference."""

import hashlib
import json
from datetime import datetime, timezone
from html.parser import HTMLParser

from src.errors import DataError

SCALARS = {
    "internetMessageId": "internet_message_id",
    "conversationId": "conversation_id",
    "subject": "subject",
    "importance": "importance",
    "bodyPreview": "body_preview",
    "webLink": "web_link",
    "parentFolderId": "parent_folder_id",
}
BOOLEANS = {"isRead": "is_read", "hasAttachments": "has_attachments", "isDraft": "is_draft"}
DATES = {"receivedDateTime": "received_at", "sentDateTime": "sent_at"}


def address(value):
    if value is None:
        return {"name": None, "address": None}
    if not isinstance(value, dict) or not isinstance(value.get("emailAddress", {}), dict):
        raise DataError("Malformed email address structure.")
    email = value.get("emailAddress", {})
    for key in ("name", "address"):
        if email.get(key) is not None and not isinstance(email[key], str):
            raise DataError("Malformed email address field.")
    return {"name": email.get("name"), "address": email.get("address")}


def recipients(value):
    if value is None:
        return []
    if not isinstance(value, list):
        raise DataError("Malformed recipients collection.")
    return [address(x) for x in value]


def timestamp(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise DataError("Malformed email timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        raise DataError("Email timestamp must include a valid timezone.") from None


def normalize(raw, source_account, previous=None):
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        raise DataError("Message id is required.")
    if previous and previous["graph_message_id"] != raw["id"]:
        raise DataError("Message patch identity mismatch.")
    result = dict(previous or {})
    result.update(schema_version=1, graph_message_id=raw["id"], source_account=source_account)
    for field, key in SCALARS.items():
        if field in raw or key not in result:
            value = raw.get(field)
            if value is not None and not isinstance(value, str):
                raise DataError("Malformed message text field.")
            result[key] = value
    for field, key in BOOLEANS.items():
        if field in raw or key not in result:
            value = raw.get(field)
            if value is not None and not isinstance(value, bool):
                raise DataError("Malformed boolean field.")
            result[key] = value
    for field, key in DATES.items():
        if field in raw or key not in result:
            result[key] = timestamp(raw.get(field))
    for field in ("sender", "from"):
        if field in raw or field not in result:
            result[field] = address(raw.get(field))
    for field, key in (("toRecipients", "to_recipients"), ("ccRecipients", "cc_recipients")):
        if field in raw or key not in result:
            result[key] = recipients(raw.get(field))
    if "body" in raw or "body_content" not in result:
        body = {} if raw.get("body") is None else raw["body"]
        if not isinstance(body, dict):
            raise DataError("Malformed body object.")
        content, kind = body.get("content"), body.get("contentType")
        if content is not None and not isinstance(content, str):
            raise DataError("Malformed body content.")
        if kind is not None and (
            not isinstance(kind, str) or kind.casefold() not in {"text", "html"}
        ):
            raise DataError("Unknown body content type.")
        result["body_content"] = content
        result["body_content_type"] = kind.casefold() if kind else None
    if "categories" in raw or "categories" not in result:
        cats = [] if raw.get("categories") is None else raw["categories"]
        if not isinstance(cats, list) or any(not isinstance(x, str) for x in cats):
            raise DataError("Malformed categories.")
        result["categories"] = sorted(set(cats))
    result.setdefault("attachments", None)
    result["body_text"] = plain_text(result.get("body_content"), result.get("body_content_type"))
    addresses = {
        result[x]["address"].casefold() for x in ("from", "sender") if result[x]["address"]
    }
    targets = {
        x["address"].casefold()
        for x in result["to_recipients"] + result["cc_recipients"]
        if x["address"]
    }
    result["direction"] = (
        "outbound"
        if source_account.casefold() in addresses
        else "inbound"
        if source_account.casefold() in targets
        else "unknown"
    )
    return result


def content_hash(record):
    return hashlib.sha256(
        json.dumps(
            record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def attachment_metadata(raw):
    if not isinstance(raw.get("id"), str):
        raise DataError("Attachment id is required.")
    size = raw.get("size")
    if size is not None and (type(size) is not int or size < 0):
        raise DataError("Malformed attachment size.")
    return {
        "attachment_id": raw["id"],
        "filename": raw.get("name"),
        "type": raw.get("@odata.type"),
        "size": size,
        "contentType": raw.get("contentType"),
        "is_inline": raw.get("isInline"),
    }


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"br", "p", "div", "li", "tr"} and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"p", "div", "li", "tr"} and not self.hidden:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain_text(content, kind):
    if content is None:
        return None
    if kind != "html":
        return content.replace("\r\n", "\n")
    parser = TextParser()
    parser.feed(content)
    return "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
