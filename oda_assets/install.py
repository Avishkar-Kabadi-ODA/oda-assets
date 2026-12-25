import frappe

from oda_assets.audit_key import ensure_audit_key
from oda_assets.constants import AUDITOR, MANAGER, TECHNICIAN

ASSET_TYPES = [
	# name, prefix, serial, service tag, mac, warranty, endpoint, stores data
	("Laptop", "LT", 1, 1, 1, 1, 1, 1),
	("Monitor", "M", 1, 1, 0, 0, 0, 0),
	("Power Utilities", "PB", 0, 0, 0, 0, 0, 0),
	("Docking Station", "DS", 1, 0, 0, 0, 0, 0),
	("Headset", "", 1, 0, 0, 0, 0, 0),
	("Keyboard-Mouse Combo", "", 1, 0, 0, 0, 0, 0),
	("Wireless Mouse", "", 1, 0, 0, 0, 0, 0),
	("Wired Mouse", "", 1, 0, 0, 0, 0, 0),
]
MANUFACTURERS = {"Dell": 1, "HP": 0, "Lenovo": 0, "Samsung": 0, "Acer": 0, "Zebronics": 0}


def after_migrate():
	# Also covers a site where the empty app was installed before it had any code.
	ensure_audit_key()


def after_install():
	"""Runs once: on install, or from the patch on a site that already had the empty app."""
	ensure_audit_key()
	for role in (MANAGER, TECHNICIAN, AUDITOR):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)
	for row in ASSET_TYPES:
		if not frappe.db.exists("IT Asset Type", row[0]):
			frappe.get_doc(
				{
					"doctype": "IT Asset Type",
					"type_name": row[0],
					"tag_prefix": row[1],
					"requires_serial_number": row[2],
					"supports_service_tag": row[3],
					"requires_mac_address": row[4],
					"requires_warranty": row[5],
					"is_endpoint": row[6],
					"stores_data": row[7],
				}
			).insert(ignore_permissions=True)
	for name, uses_tag in MANUFACTURERS.items():
		if not frappe.db.exists("IT Asset Manufacturer", name):
			frappe.get_doc(
				{"doctype": "IT Asset Manufacturer", "manufacturer_name": name, "uses_service_tag": uses_tag}
			).insert(ignore_permissions=True)
	# Store the defaults so that every setting has a real value from day one.
	settings = frappe.get_single("IT Asset Settings")
	for df in settings.meta.fields:
		if df.default and not settings.get(df.fieldname):
			settings.set(df.fieldname, df.default)
	settings.save(ignore_permissions=True)
