import frappe

from oda_assets.install import ASSET_TYPES, TAG_BASE, seed_masters, type_flags
from oda_assets.tags import find_series, learn_series


def execute():
	"""Turn the single tag prefix of each asset type into a list of series, and set the new form options."""
	if not frappe.db.has_column("IT Asset Type", "tag_prefix"):
		return
	base = frappe.db.sql(
		"select value from `tabSingles` where doctype = 'IT Asset Settings' and field = 'tag_base'"
	)
	base = (base and base[0][0]) or "ODA/PUN/CA/"
	for name, prefix, mac in frappe.db.sql(
		"select name, tag_prefix, requires_mac_address from `tabIT Asset Type`"
	):
		doc = frappe.get_doc("IT Asset Type", name)
		stock = ASSET_TYPES.get(name)
		# A prefix that someone set stays. An empty one is filled from ODA's tag convention.
		if prefix:
			series = f"{base}{prefix}-"
		else:
			series = stock and stock[0] and TAG_BASE + stock[0]
		if series and not doc.tag_series:
			doc.append("tag_series", {"series": series})
		if stock:
			new = ("supports_", "issuable", "requires_details")
			doc.update({k: v for k, v in type_flags(name).items() if k.startswith(new)})
		if mac:
			doc.supports_mac_address = 1
		doc.save(ignore_permissions=True)
	seed_masters()
	tags = {}
	for name, kind in frappe.get_all("IT Asset", {"owned_by_oda": 1}, ["name", "asset_type"], as_list=True):
		tags.setdefault(kind, []).append(name)
	learn_series(find_series(tags))
