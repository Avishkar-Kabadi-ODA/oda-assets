import frappe

from oda_assets.audit_key import ensure_audit_key
from oda_assets.constants import AUDITOR, MANAGER, TECHNICIAN

TAG_BASE = "ODA/PUN/"
SERIAL = ("supports_serial_number", "requires_serial_number")
# Bought and issued to people
CARRIED = ("issuable", "requires_details", "supports_serial_number", "supports_warranty")
# Fixed network and security equipment. It keeps settings or recordings, so it is wiped before disposal.
NETWORK = (
	"requires_details",
	*SERIAL,
	"supports_mac_address",
	"supports_warranty",
	"supports_specifications",
	"stores_data",
)
APPLIANCE = ("supports_serial_number", "supports_warranty", "supports_specifications")
# ODA's tag convention: asset type, series after ODA/PUN/, and the options that are on. Others are off.
ASSET_TYPES = {
	"Laptop": (
		"CA/LT-",
		*CARRIED,
		"requires_serial_number",
		"supports_service_tag",
		"supports_mac_address",
		"requires_mac_address",
		"requires_warranty",
		"supports_specifications",
		"is_endpoint",
		"stores_data",
	),
	"Laptop Power Adapter": ("CA/LPA-", *CARRIED, "supports_specifications"),
	"Power Utilities": ("CA/PB-", *CARRIED, "supports_specifications"),
	"Monitor": (
		"CA/M-",
		*CARRIED,
		"requires_serial_number",
		"supports_service_tag",
		"supports_specifications",
	),
	"Keyboard-Mouse Combo": ("CA/KM-", *CARRIED, "requires_serial_number"),
	# Both kinds of mouse share one series.
	"Wireless Mouse": ("CA/MS-", *CARRIED, "requires_serial_number"),
	"Wired Mouse": ("CA/MS-", *CARRIED, "requires_serial_number"),
	"Headset": ("CA/HP-", *CARRIED, "requires_serial_number"),
	"Docking Station": (
		"CA/DS-",
		*CARRIED,
		"requires_serial_number",
		"supports_mac_address",
		"supports_specifications",
	),
	"Speaker": ("CA/SP-", *CARRIED, "requires_serial_number"),
	"Firewall": ("IT/FW-", *NETWORK),
	"Network Switch": ("IT/SW-", *NETWORK),
	"Wireless Access Point": ("IT/AP-", *NETWORK),
	"Biometric Device": ("IT/BM-", *NETWORK),
	"Camera": ("IT/SC-", *NETWORK),
	"Projector": ("OE/PJ-", *APPLIANCE),
	"Water Dispenser": ("OE/WD-", *APPLIANCE),
	"Fridge": ("OE/FR-", *APPLIANCE),
	# The convention gives Oven the series of Table. It has none until ODA picks a free one.
	"Oven": (None, *APPLIANCE),
	"Cupboard": ("OE/SU-",),
	"Fan": ("OE/FN-",),
	"Table": ("OE/WT-",),
	"Glass Table": ("OE/GT-",),
	"Chair": ("OE/CH-",),
	"Workstation": ("OE/WS-",),
}
MANUFACTURERS = {
	"Dell": 1,
	"HP": 0,
	"Lenovo": 0,
	"Samsung": 0,
	"Acer": 0,
	"Zebronics": 0,
	"SonicWall": 0,
	"Cisco Meraki": 0,
}


def type_flags(name: str) -> dict:
	options = {o for _series, *row in ASSET_TYPES.values() for o in row}
	return {o: int(o in ASSET_TYPES[name]) for o in options}


def seed_masters():
	"""Add the asset types and manufacturers that are missing. Existing ones keep local changes."""
	for name, (series, *_options) in ASSET_TYPES.items():
		if not frappe.db.exists("IT Asset Type", name):
			frappe.get_doc(
				{
					"doctype": "IT Asset Type",
					"type_name": name,
					"tag_series": [{"series": TAG_BASE + series}] if series else [],
					**type_flags(name),
				}
			).insert(ignore_permissions=True)
	for name, uses_tag in MANUFACTURERS.items():
		if not frappe.db.exists("IT Asset Manufacturer", name):
			frappe.get_doc(
				{"doctype": "IT Asset Manufacturer", "manufacturer_name": name, "uses_service_tag": uses_tag}
			).insert(ignore_permissions=True)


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
	seed_masters()
	# Store the defaults so that every setting has a real value from day one.
	settings = frappe.get_single("IT Asset Settings")
	for df in settings.meta.fields:
		if df.default and not settings.get(df.fieldname):
			settings.set(df.fieldname, df.default)
	settings.save(ignore_permissions=True)
