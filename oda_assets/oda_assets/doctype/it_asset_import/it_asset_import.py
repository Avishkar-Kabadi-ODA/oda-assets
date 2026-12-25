import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from oda_assets.constants import MANAGER
from oda_assets.migration import Migration, files_hash, read_table


class ITAssetImport(Document):
	def validate(self):
		before = self.get_doc_before_save()
		if self.flags.via_run:
			return
		if before and before.status == "Imported":
			frappe.throw(_("This import is finished and cannot be edited"))
		# Any edit makes an earlier dry run worthless.
		self.update({"status": "Draft", "report_html": None, "files_hash": None, "imported_on": None})

	def on_trash(self):
		if self.status == "Imported":
			frappe.throw(_("A finished import is part of the audit trail and cannot be deleted"))

	def read(self, url: str) -> tuple[bytes, str]:
		name = frappe.db.get_value(
			"File",
			{"file_url": url, "attached_to_doctype": self.doctype, "attached_to_name": self.name},
			"name",
		)
		if not name:
			frappe.throw(_("Attach the file to this import"))
		file = frappe.get_doc("File", name)
		if not file.is_private:
			frappe.throw(
				_("{0} is public. It lists people and devices, so attach it as a private file.").format(
					file.file_name
				)
			)
		content = file.get_content(encodings=[])
		return (content.encode() if isinstance(content, str) else content), file.file_name

	def prepare(self) -> Migration:
		inventory, inventory_name = self.read(self.inventory_file)
		allocations, allocations_name = self.read(self.allocations_file)
		digest = files_hash(inventory, allocations)
		if self.status == "Ready" and self.files_hash != digest:
			frappe.throw(_("The files changed after the dry run. Run it again."))
		self.files_hash = digest
		return Migration(
			read_table(inventory, inventory_name),
			read_table(allocations, allocations_name),
			self.date_format,
			self.tags_not_owned,
		)

	@frappe.whitelist(methods=["POST"])
	def dry_run(self):
		doc = self.locked()
		doc.status = "Draft"
		migration = doc.prepare()
		doc.status = "Has Errors" if migration.errors else "Ready"
		doc.report_html = migration.html()
		doc.finish()
		return doc.status

	@frappe.whitelist(methods=["POST"])
	def run_import(self):
		doc = self.locked()
		if doc.status != "Ready":
			frappe.throw(_("Run a dry run without errors first"))
		migration = doc.prepare()
		result = migration.run()
		doc.update({"status": "Imported", "imported_on": now_datetime(), "report_html": migration.html()})
		doc.finish()
		return result

	def locked(self):
		"""Work on the stored record, not on whatever the browser sent."""
		frappe.only_for(MANAGER)
		return frappe.get_doc(self.doctype, self.name, for_update=True)

	def finish(self):
		self.flags.via_run = True
		self.save()
