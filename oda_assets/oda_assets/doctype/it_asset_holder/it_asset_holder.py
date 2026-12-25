import frappe
from frappe import _
from frappe.model.document import Document

from oda_assets.offboarding import alert_open_assets, check_open_assets


class ITAssetHolder(Document):
	def validate(self):
		self.full_name = " ".join(self.full_name.split())
		self.work_email = self.work_email.strip().lower()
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
