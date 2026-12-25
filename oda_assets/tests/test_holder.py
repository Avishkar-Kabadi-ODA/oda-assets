import json
from unittest.mock import patch

import frappe
from frappe.desk.form.save import savedocs
from frappe.tests import IntegrationTestCase

from oda_assets import lifecycle
from oda_assets.tests.utils import make_holder, make_laptop, make_user


class TestHolder(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	tearDown = setUp

	def test_email_and_user_are_unique_and_normalised(self):
		name = make_holder("mira@oda.test", "Mira  Sen")
		doc = frappe.get_doc("IT Asset Holder", name)
		self.assertEqual((doc.full_name, doc.work_email), ("Mira Sen", "mira@oda.test"))
		same_email = {"doctype": "IT Asset Holder", "full_name": "Other", "work_email": " Mira@ODA.test "}
		self.assertRaises(frappe.UniqueValidationError, frappe.get_doc(same_email).insert)
		same_user = {**same_email, "work_email": "other@oda.test", "user": "mira@oda.test"}
		self.assertRaises(frappe.UniqueValidationError, frappe.get_doc(same_user).insert)
		# Any number of people may have no login.
		make_holder("nologin1@oda.test", "No Login One", login=False)
		make_holder("nologin2@oda.test", "No Login Two", login=False)

	def test_a_person_who_left_gets_no_assets(self):
		gone = make_holder("gone@oda.test", "Gone Already", status="Left")
		asset = make_laptop().name
		self.assertRaises(frappe.ValidationError, lifecycle.issue_asset, asset, gone)
		self.assertRaises(frappe.ValidationError, lifecycle.reserve_asset, asset, "For later", gone)

	def test_leaving_from_the_form_warns_and_emails_it(self):
		make_user("itmanager@oda.test", "IT Asset Manager")
		name = make_holder("leaving@oda.test", "Leaving Soon")
		asset = make_laptop().name
		lifecycle.issue_asset(asset, name)
		frappe.set_user("itmanager@oda.test")
		sent = json.loads(frappe.as_json(frappe.get_doc("IT Asset Holder", name)))
		sent["status"] = "Left"
		frappe.clear_messages()
		with patch("frappe.sendmail") as sendmail:
			savedocs(frappe.as_json(sent), "Save")
		self.assertIn(asset, str(frappe.get_message_log()))
		self.assertIn("Leaving Soon", sendmail.call_args.kwargs["subject"])
		self.assertIn(asset, sendmail.call_args.kwargs["message"])

	def test_standard_data_import(self):
		"""Frappe's Data Import needs System Manager for the tool and the asset role for the records."""
		importer = make_user("importer@oda.test", "System Manager", "IT Asset Manager")
		frappe.set_user(importer)
		rows = [
			"Full Name,Work Email,Department,Status",
			"Import One,import1@oda.test,Finance,Active",
			"Import Two,import2@oda.test,Design,Left",
		]
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "holders.csv", "is_private": 1, "content": "\n".join(rows)}
		).insert()
		doc = frappe.get_doc(
			{
				"doctype": "Data Import",
				"reference_doctype": "IT Asset Holder",
				"import_type": "Insert New Records",
				"import_file": file.file_url,
				"mute_emails": 1,
			}
		).insert()
		with patch("frappe.db.commit"), patch("frappe.db.rollback"):
			doc.get_importer().import_data()
		self.assertEqual(
			frappe.get_all(
				"IT Asset Holder",
				{"work_email": ("like", "import%")},
				["full_name", "department", "status"],
				order_by="work_email",
				as_list=True,
			),
			(("Import One", "Finance", "Active"), ("Import Two", "Design", "Left")),
		)
		frappe.set_user(make_user("sysonly@oda.test", "System Manager"))
		self.assertFalse(frappe.has_permission("IT Asset Holder", "import"))
		self.assertFalse(frappe.has_permission("IT Asset Holder", "read"))
