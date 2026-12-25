from frappe.model.document import Document


class ITAssetType(Document):
	def validate(self):
		self.type_name = " ".join(self.type_name.split())
		self.tag_prefix = (self.tag_prefix or "").strip().upper()
