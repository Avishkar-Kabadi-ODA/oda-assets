import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class ITAssetType(Document):
	def validate(self):
		self.type_name = " ".join(self.type_name.split())
		self.check_series()
		for f in ("serial_number", "mac_address", "warranty"):
			if not self.get(f"supports_{f}"):
				self.set(f"requires_{f}", 0)

	def on_update(self):
		# Assets carry a copy, so that lists and cards can filter on it.
		if self.has_value_changed("issuable"):
			frappe.db.set_value(
				"IT Asset", {"asset_type": self.name}, "issuable", self.issuable, update_modified=False
			)

	def check_series(self):
		seen = set()
		for row in self.tag_series:
			row.series = " ".join((row.series or "").split()).upper()
			row.digits = min(max(cint(row.digits) or 3, 1), 6)
			if not row.series or row.series[-1].isdigit():
				frappe.throw(
					_(
						"Row {0}: a series must end with a letter or a sign such as -, because a number follows"
					).format(row.idx)
				)
			if row.series in seen:
				frappe.throw(_("Row {0}: the series {1} is listed twice").format(row.idx, row.series))
			seen.add(row.series)
