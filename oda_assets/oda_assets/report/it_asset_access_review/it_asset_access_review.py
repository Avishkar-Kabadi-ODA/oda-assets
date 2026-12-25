import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, now_datetime

from oda_assets.constants import STAFF_ROLES


def execute(filters=None):
	"""Who can reach the asset register beyond their own devices, and what looks wrong with it."""
	columns = [
		{"fieldname": "user", "label": _("User"), "fieldtype": "Data", "width": 240},
		{"fieldname": "full_name", "label": _("Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "roles", "label": _("Roles"), "fieldtype": "Data", "width": 300},
		{"fieldname": "last_active", "label": _("Last Active"), "fieldtype": "Datetime", "width": 170},
		{"fieldname": "finding", "label": _("Finding"), "fieldtype": "Data", "width": 320},
	]
	roles = {}
	for r in frappe.get_all(
		"Has Role",
		filters={"parenttype": "User", "role": ("in", (*STAFF_ROLES, "System Manager"))},
		fields=["parent", "role"],
	):
		roles.setdefault(r.parent, set()).add(r.role)
	data = []
	stale = add_days(now_datetime(), -90)
	two_factor = cint(frappe.db.get_single_value("System Settings", "enable_two_factor_auth"))
	for u in frappe.get_all(
		"User",
		filters={"name": ("in", list(roles) or [""]), "enabled": 1},
		fields=["name", "full_name", "last_active"],
		order_by="name",
	):
		held = roles[u.name]
		findings = []
		if frappe.db.get_value("IT Asset Holder", {"user": u.name}, "status") == "Left":
			findings.append(_("Holder has left"))
		if not u.last_active or get_datetime(u.last_active) < stale:
			findings.append(_("Not active for 90 days"))
		if "IT Asset Auditor" in held and "IT Asset Manager" in held:
			findings.append(_("Manager and auditor at once"))
		if not two_factor:
			findings.append(_("Two-factor login is off for the site"))
		data.append(
			{
				"user": u.name,
				"full_name": u.full_name,
				"roles": ", ".join(sorted(held)),
				"last_active": u.last_active,
				"finding": "; ".join(findings),
			}
		)
	return columns, data
