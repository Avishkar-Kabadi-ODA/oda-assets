from frappe.model.document import Document


class ITAssetManufacturer(Document):
	def autoname(self):
		self.manufacturer_name = self.name = " ".join(self.manufacturer_name.split())
