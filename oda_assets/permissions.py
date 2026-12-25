"""Record-level access. Asset staff see everything their role allows; everyone else sees only their own."""

import frappe

from oda_assets.constants import ACTIVE, STAFF_ROLES


def is_asset_staff(user: str) -> bool:
	return user == "Administrator" or bool(set(STAFF_ROLES) & set(frappe.get_roles(user)))


def has_app_permission() -> bool:
	"""Who gets the app's tile on the apps screen: asset staff, and people who can hold assets."""
	user = frappe.session.user
	if is_asset_staff(user):
		return True
	# Every desk page load asks this, also on a site that has the new code but is not migrated yet.
	return frappe.db.table_exists("IT Asset Holder") and bool(holder_of(user))


def holder_of(user: str) -> str | None:
	return frappe.db.get_value("IT Asset Holder", {"user": user, "status": "Active"}, "name")


def asset_query(user: str | None = None, doctype: str | None = None) -> str:
	return _own_records("IT Asset", "custodian", user)


def allocation_query(user: str | None = None, doctype: str | None = None) -> str:
	return _own_records("IT Asset Allocation", "holder", user)


def _own_records(doctype: str, fieldname: str, user: str | None) -> str:
	user = user or frappe.session.user
	if is_asset_staff(user):
		return ""
	holder = holder_of(user)
	return f"`tab{doctype}`.`{fieldname}` = {frappe.db.escape(holder)}" if holder else "1=0"


def asset_has_permission(doc, ptype=None, user=None, debug=False) -> bool:
	return _may_access(doc, "custodian", ptype, user)


def allocation_has_permission(doc, ptype=None, user=None, debug=False) -> bool:
	return _may_access(doc, "holder", ptype, user)


def _may_access(doc, fieldname, ptype, user) -> bool:
	user = user or frappe.session.user
	if is_asset_staff(user):
		return True
	if ptype not in (None, "read", "select", "print"):
		return False
	holder = holder_of(user)
	return bool(holder and doc.get(fieldname) == holder)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def holder_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | None = None
):
	"""Active holders for the Issue and Reserve dialogs."""
	if not is_asset_staff(frappe.session.user):
		raise frappe.PermissionError
	like = f"%{txt}%"
	return frappe.get_all(
		"IT Asset Holder",
		filters={"status": "Active"},
		or_filters={"name": ("like", like), "full_name": ("like", like), "work_email": ("like", like)},
		fields=["name", "full_name", "work_email", "department"],
		order_by="full_name",
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)


def has_active_assets(holder: str) -> list[dict]:
	return frappe.get_all(
		"IT Asset Allocation",
		filters={"holder": holder, "assignment_status": ACTIVE},
		fields=["name", "asset", "asset_type", "model"],
	)
