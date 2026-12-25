import frappe
from frappe import _
from frappe.model.document import Document


class ITAssetEvent(Document):
	def before_insert(self):
		if not self.flags.via_log_event:
			frappe.throw(_("Audit events are written by the system"), frappe.PermissionError)

	def validate(self):
		if not self.is_new():
			frappe.throw(_("Audit events cannot be changed"), frappe.PermissionError)

	def on_trash(self):
		frappe.throw(_("Audit events cannot be deleted"), frappe.PermissionError)

	def before_rename(self, *args, **kwargs):
		frappe.throw(_("Audit events cannot be renamed"), frappe.PermissionError)
