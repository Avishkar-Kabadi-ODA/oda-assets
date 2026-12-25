import frappe
from frappe import _

from oda_assets.fleet import summary

COLUMNS = (
	("total", "ODA Assets", "Int"),
	("in_service", "In Service", "Int"),
	("in_use", "In Use", "Int"),
	("available", "Available", "Int"),
	("in_repair", "In Repair", "Int"),
	("reserved", "Reserved", "Int"),
	("utilization", "Utilization", "Percent"),
	("average_age", "Average Age (Years)", "Float"),
	("value", "Purchase Value", "Currency"),
	("unpriced", "Without a Price", "Int"),
)


def execute(filters=None):
	columns = [{"fieldname": "asset_type", "label": _("Asset Type"), "fieldtype": "Data", "width": 190}]
	columns += [{"fieldname": f, "label": _(label), "fieldtype": t, "width": 115} for f, label, t in COLUMNS]
	columns[-2].update({"options": "currency", "width": 140})
	types = frappe.get_all(
		"IT Asset", filters={"owned_by_oda": 1}, pluck="asset_type", distinct=True, order_by="asset_type"
	)
	data = [{"asset_type": t, "currency": "INR", **summary(t)} for t in types]
	total = summary()
	data.append({"asset_type": _("Whole fleet"), "currency": "INR", "bold": 1, **total})
	cards = [
		{"label": _("In Service"), "value": total["in_service"], "datatype": "Int"},
		{"label": _("In Use"), "value": total["in_use"], "datatype": "Int"},
		{"label": _("Utilization"), "value": total["utilization"], "datatype": "Percent"},
		{
			"label": _("Purchase Value, Including Retired"),
			"value": total["value"],
			"datatype": "Currency",
			"currency": "INR",
		},
	]
	return columns, data, None, None, cards
