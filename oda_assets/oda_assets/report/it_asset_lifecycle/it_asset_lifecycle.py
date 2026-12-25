import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, today

from oda_assets.constants import IN_SERVICE


def execute(filters=None):
	filters = filters or {}
	columns = [
		{"fieldname": "name", "label": _("Asset"), "fieldtype": "Link", "options": "IT Asset", "width": 170},
		{"fieldname": "asset_type", "label": _("Asset Type"), "fieldtype": "Data", "width": 130},
		{"fieldname": "model", "label": _("Model"), "fieldtype": "Data", "width": 160},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "custodian_name", "label": _("Current Owner"), "fieldtype": "Data", "width": 160},
		{"fieldname": "purchase_date", "label": _("Purchase Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "age", "label": _("Age (Years)"), "fieldtype": "Float", "precision": 1, "width": 95},
		{"fieldname": "end_of_life_date", "label": _("End of Life"), "fieldtype": "Date", "width": 110},
		{"fieldname": "days_to_end", "label": _("Days to End of Life"), "fieldtype": "Int", "width": 130},
		{"fieldname": "warranty_end_date", "label": _("Warranty End"), "fieldtype": "Date", "width": 110},
	]
	conditions = {"owned_by_oda": 1, "status": ("in", IN_SERVICE)}
	if filters.get("asset_type"):
		conditions["asset_type"] = filters["asset_type"]
	rows = frappe.get_all(
		"IT Asset",
		filters=conditions,
		fields=[c["fieldname"] for c in columns if c["fieldname"] not in ("age", "days_to_end")],
	)
	for r in rows:
		if r.purchase_date:
			r.age = flt(date_diff(today(), r.purchase_date) / 365.25, 1)
			r.days_to_end = date_diff(r.end_of_life_date, today())
	if within := cint(filters.get("within_days")):
		rows = [r for r in rows if r.get("days_to_end") is not None and r.days_to_end <= within]
	rows.sort(key=lambda r: (r.get("days_to_end") is None, r.get("days_to_end") or 0, r.name))
	return columns, rows
