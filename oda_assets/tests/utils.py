import frappe

from oda_assets import lifecycle

# A System User needs at least one desk role. This one gives no permissions at all.
ORDINARY = "Test Desk Role"


def make_user(email, *roles, name=None):
	if not frappe.db.exists("Role", ORDINARY):
		frappe.get_doc({"doctype": "Role", "role_name": ORDINARY, "desk_access": 1}).insert()
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"user_type": "System User",
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	if name:
		user.first_name = name
	user.set("roles", [])
	user.add_roles(*roles)
	return email


def make_holder(email, name, status="Active", login=True):
	"""A made-up person, with an ordinary login that has no asset role."""
	if existing := frappe.db.get_value("IT Asset Holder", {"work_email": email}):
		return existing
	if login:
		make_user(email, ORDINARY, name=name)
	return (
		frappe.get_doc(
			{
				"doctype": "IT Asset Holder",
				"full_name": name,
				"work_email": email,
				"department": "Testing",
				"status": status,
				"user": email if login else None,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def make_laptop(**kw):
	n = frappe.generate_hash(length=8).upper()
	mac = "02" + "".join(f"{b:02X}" for b in frappe.generate_hash(length=5).encode())
	return frappe.get_doc(
		{
			"doctype": "IT Asset",
			"asset_type": "Laptop",
			"manufacturer": "Dell",
			"model": "Latitude 5440",
			"service_tag": f"ST{n}",
			"mac_address": mac,
			"purchase_date": "2026-04-13",
			"warranty_end_date": "2029-04-12",
			**kw,
		}
	).insert()


def wipe(asset):
	lifecycle.record_wipe(asset, "Clear (overwrite or factory reset)", evidence="TKT-1")
