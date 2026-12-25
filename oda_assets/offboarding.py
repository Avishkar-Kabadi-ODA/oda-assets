"""Return of assets when a holder leaves."""

import frappe
from frappe import _
from frappe.utils import cint

from oda_assets.permissions import has_active_assets


def _is_leaving(doc) -> bool:
	before = doc.get_doc_before_save()
	return doc.status == "Left" and bool(before) and before.status != "Left"


def check_open_assets(doc):
	if not _is_leaving(doc) or not (assets := has_active_assets(doc.name)):
		return
	message = _("{0} still holds: {1}").format(doc.full_name, ", ".join(a.asset for a in assets))
	if cint(frappe.db.get_single_value("IT Asset Settings", "block_exit_with_open_assets")):
		frappe.throw(message, title=_("IT assets not returned"))
	frappe.msgprint(message, title=_("IT assets not returned"), indicator="orange")


def alert_open_assets(doc):
	if _is_leaving(doc) and (assets := has_active_assets(doc.name)):
		from oda_assets.tasks import notify

		notify(
			_("Collect IT assets from {0}").format(doc.full_name),
			[f"{a.asset} ({a.asset_type}, {a.model or '-'})" for a in assets],
		)
