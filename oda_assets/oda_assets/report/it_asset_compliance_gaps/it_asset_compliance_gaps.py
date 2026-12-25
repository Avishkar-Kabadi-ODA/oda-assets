from frappe import _

from oda_assets.fleet import compliance_gaps


def execute(filters=None):
	filters = filters or {}
	columns = [
		{"fieldname": "asset", "label": _("Asset"), "fieldtype": "Link", "options": "IT Asset", "width": 170},
		{"fieldname": "asset_type", "label": _("Asset Type"), "fieldtype": "Data", "width": 130},
		{"fieldname": "custodian_name", "label": _("Current Owner"), "fieldtype": "Data", "width": 170},
		{"fieldname": "gap", "label": _("Gap"), "fieldtype": "Data", "width": 280},
		{"fieldname": "severity", "label": _("Severity"), "fieldtype": "Data", "width": 90},
		{"fieldname": "control", "label": _("ISO 27001:2022 Control"), "fieldtype": "Data", "width": 180},
	]
	data = [
		g for g in compliance_gaps() if not filters.get("severity") or g["severity"] == filters["severity"]
	]
	data.sort(key=lambda g: (("High", "Medium", "Low").index(g["severity"]), g["gap"], g["asset"]))
	counts = {s: sum(g["severity"] == s for g in data) for s in ("High", "Medium", "Low")}
	colors = {"High": "Red", "Medium": "Orange", "Low": "Blue"}
	return (
		columns,
		data,
		None,
		None,
		[{"label": _(s), "value": n, "datatype": "Int", "indicator": colors[s]} for s, n in counts.items()],
	)
