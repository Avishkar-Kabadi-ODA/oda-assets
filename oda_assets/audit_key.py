"""The key that signs the audit log. It belongs to this app, not to the site, so the log still checks
out after the data moves to another site. It lives only in site_config.json and is never logged or shown.
"""

import secrets

import frappe
from frappe import _
from frappe.installer import update_site_config

CONFIG_KEY = "oda_assets_audit_key"


class AuditKeyMissingError(frappe.ValidationError):
	pass


def get_audit_key() -> str:
	return frappe.conf.get(CONFIG_KEY) or _refuse()


def ensure_audit_key() -> None:
	"""Create the key once. Never replace a lost one: that would make every old event look altered."""
	# Read the file itself, because frappe.conf may be older than it.
	if frappe.get_site_config().get(CONFIG_KEY):
		return
	if frappe.db.count("IT Asset Event") or frappe.db.exists("IT Asset", {"event_count": (">", 0)}):
		_refuse()
	update_site_config(CONFIG_KEY, secrets.token_hex(32), validate=False)


def _refuse():
	frappe.throw(
		_(
			"The IT asset audit key is missing. Copy {0} from the backup of this site's site_config.json, or from the site that the data came from. No new key was created, because it could not verify the existing audit log."
		).format(CONFIG_KEY),
		AuditKeyMissingError,
		title=_("Audit Key Missing"),
	)
