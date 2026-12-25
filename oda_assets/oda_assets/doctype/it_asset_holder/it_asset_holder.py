import frappe
from frappe import _
from frappe.model.document import Document

from oda_assets.offboarding import alert_open_assets, check_open_assets


class ITAssetHolder(Document):
	def validate(self):
		if self.user:
			self.update(details_of(self.user))
		self.full_name = " ".join((self.full_name or "").split())
		self.work_email = (self.work_email or "").strip().lower()
		self.warn_if_no_desk_access()
		check_open_assets(self)

	def warn_if_no_desk_access(self):
		"""Frappe gives Desk User, and with it access to one's own assets, only to System Users."""
		if (
			self.user
			and self.has_value_changed("user")
			and frappe.db.get_value("User", self.user, "user_type") != "System User"
		):
			frappe.msgprint(
				_(
					"{0} has no role with desk access, so they cannot see or acknowledge their assets yet. Give them any desk role."
				).format(self.user),
				indicator="orange",
				alert=True,
			)

	def on_update(self):
		alert_open_assets(self)


def details_of(user: str) -> dict:
	"""Name and email of a login. For a person with a login these are never typed."""
	row = frappe.db.get_value("User", user, ["full_name", "email"], as_dict=True) or {}
	return {"full_name": row.get("full_name"), "work_email": row.get("email")}


@frappe.whitelist()
def get_user_details(user: str) -> dict:
	"""Fills the form when a login is chosen. Only for people who may edit holders."""
	frappe.has_permission("IT Asset Holder", "write", throw=True)
	return details_of(user)
