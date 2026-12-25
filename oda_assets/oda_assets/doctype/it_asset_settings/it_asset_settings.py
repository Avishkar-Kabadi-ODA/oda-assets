import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address


class ITAssetSettings(Document):
	def validate(self):
		for email in (self.alert_recipients or "").split():
			if not validate_email_address(email):
				frappe.throw(_("{0} is not a valid email address").format(email))
