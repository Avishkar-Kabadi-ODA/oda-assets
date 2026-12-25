"""Append-only audit log.

Each asset has its own chain: an event stores the hash of the one before it, and the hash is an HMAC
keyed from the app's own audit key (see audit_key.py). Editing, removing or inserting a row directly in the database
breaks the chain, and the daily check reports it. This makes tampering evident, not impossible: someone
who holds both the database and site_config.json could rebuild a chain, so ship backups off the server.
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime

import frappe

from oda_assets.audit_key import get_audit_key

HASHED_FIELDS = (
	"asset",
	"sequence",
	"event_type",
	"from_status",
	"to_status",
	"event_time",
	"user",
	"allocation",
	"holder",
	"details",
	"previous_hash",
)


def _digest(row) -> str:
	payload = json.dumps([str(row.get(f) or "") for f in HASHED_FIELDS], ensure_ascii=False)
	key = hashlib.sha256(b"oda_assets.audit:" + get_audit_key().encode()).digest()
	return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def log_event(
	asset: str, event_type: str, from_status=None, to_status=None, allocation=None, holder=None, **details
):
	"""Write one event. The row lock on the asset keeps the sequence free of gaps and duplicates."""
	head = frappe.db.sql(
		"select event_count, last_event_hash from `tabIT Asset` where name = %s for update",
		asset,
		as_dict=True,
	)[0]
	clean = {k: v for k, v in details.items() if v not in (None, "")}
	doc = frappe.new_doc("IT Asset Event")
	doc.update(
		{
			"asset": asset,
			"sequence": (head.event_count or 0) + 1,
			"event_type": event_type,
			"from_status": from_status,
			"to_status": to_status,
			"event_time": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f"),
			"user": frappe.session.user,
			"allocation": allocation,
			"holder": holder,
			"details": json.dumps(clean, default=str, ensure_ascii=False, sort_keys=True) if clean else None,
			"previous_hash": head.last_event_hash,
		}
	)
	doc.event_key = f"{asset}#{doc.sequence}"
	doc.event_hash = _digest(doc)
	doc.flags.via_log_event = True
	doc.insert(ignore_permissions=True, ignore_links=True)
	frappe.db.set_value(
		"IT Asset",
		asset,
		{"event_count": doc.sequence, "last_event_hash": doc.event_hash},
		update_modified=False,
	)
	return doc


def verify_chain(asset: str) -> str | None:
	"""Return a description of the first problem found, or None when the chain is intact."""
	rows = frappe.db.sql(
		"select * from `tabIT Asset Event` where asset = %s order by sequence", asset, as_dict=True
	)
	previous = None
	for i, row in enumerate(rows, 1):
		if row.sequence != i:
			return f"event {i} is missing"
		if (row.previous_hash or None) != previous or not hmac.compare_digest(
			row.event_hash or "", _digest(row)
		):
			return f"event {i} was altered"
		previous = row.event_hash
	head = frappe.db.sql(
		"select event_count, last_event_hash from `tabIT Asset` where name = %s", asset, as_dict=True
	)
	if head and ((head[0].event_count or 0) != len(rows) or (head[0].last_event_hash or None) != previous):
		return "the last events are missing"
	return None
