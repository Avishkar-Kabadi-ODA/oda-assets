import json

import frappe
from frappe.client import get_count, get_list, get_value
from frappe.desk.form.load import getdoc
from frappe.desk.form.save import savedocs
from frappe.desk.query_report import get_script, run
from frappe.desk.search import search_link
from frappe.tests import IntegrationTestCase

from oda_assets import lifecycle
from oda_assets.oda_assets.page.my_it_assets.my_it_assets import get_my_assets
from oda_assets.permissions import has_app_permission
from oda_assets.tests.utils import ORDINARY, make_holder, make_laptop, make_user


class TestAccess(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.asha = make_holder("asha@oda.test", "Asha Rao")
		cls.ravi = make_holder("ravi@oda.test", "Ravi Kale")
		cls.manager = make_user("itmanager@oda.test", "IT Asset Manager")
		cls.tech = make_user("ittech@oda.test", "IT Asset User")
		cls.nobody = make_user("nobody@oda.test", ORDINARY)
		cls.mine = make_laptop(purchase_price=60000, order_number="PO-77").name
		cls.other = make_laptop(purchase_price=60000).name
		cls.my_row = lifecycle.issue_asset(cls.mine, cls.asha)
		cls.other_row = lifecycle.issue_asset(cls.other, cls.ravi)

	def tearDown(self):
		frappe.set_user("Administrator")

	def load(self, doctype, name):
		"""What the browser receives for a form, after a JSON round trip."""
		frappe.response.docs = []
		getdoc(doctype, name)
		return json.loads(frappe.as_json(frappe.response.docs[0]))

	def test_ordinary_user_reaches_only_own_records_on_every_api(self):
		frappe.set_user("asha@oda.test")
		self.assertIn("Desk User", frappe.get_roles())
		for doctype, mine, other in (
			("IT Asset", self.mine, self.other),
			("IT Asset Allocation", self.my_row, self.other_row),
		):
			names = [d["name"] for d in get_list(doctype, limit_page_length=0)]
			self.assertEqual((mine in names, other in names), (True, False))
			self.assertEqual(get_count(doctype, {"name": other}), 0)
			self.assertFalse(get_value(doctype, "name", {"name": other}))
			self.assertRaises(frappe.PermissionError, getdoc, doctype, other)
			self.assertNotIn(other, str(search_link(doctype, other)))
		seen = self.load("IT Asset", self.mine)
		self.assertFalse(seen.get("purchase_price") or seen.get("order_number"))
		self.assertEqual(seen["mac_address"], "XXXXXXXX")
		for doctype in ("IT Asset Holder", "IT Asset Event", "IT Asset Import"):
			self.assertRaises(frappe.PermissionError, get_list, doctype)
		seen["hostname"] = "MINE"
		self.assertRaises(frappe.PermissionError, savedocs, frappe.as_json(seen), "Save")

	def test_my_assets_shows_only_own_even_to_staff(self):
		frappe.set_user("asha@oda.test")
		self.assertTrue(has_app_permission())
		names = [a.asset for a in get_my_assets()["assets"]]
		self.assertEqual((self.mine in names, self.other in names), (True, False))
		frappe.set_user(self.manager)
		self.assertEqual(get_my_assets(), {"linked": False, "assets": []})
		frappe.set_user(self.nobody)
		self.assertFalse(has_app_permission())
		self.assertEqual(get_list("IT Asset"), [])

	def test_system_manager_alone_sees_nothing(self):
		frappe.set_user(make_user("sysonly@oda.test", "System Manager"))
		for doctype in ("IT Asset", "IT Asset Allocation"):
			self.assertEqual(get_list(doctype), [])
		self.assertFalse(frappe.has_permission("IT Asset", "read", self.mine))
		self.assertFalse(frappe.has_permission("IT Asset", "write", self.mine))

	def test_a_leaver_loses_access(self):
		email = "leaver2@oda.test"
		name = make_holder(email, "Leaver Two")
		asset = make_laptop().name
		lifecycle.issue_asset(asset, name)
		frappe.db.set_value("IT Asset Holder", name, "status", "Left")
		frappe.set_user(email)
		self.assertEqual(get_list("IT Asset"), [])

	def test_technician_never_sees_the_price(self):
		frappe.set_user(self.tech)
		seen = self.load("IT Asset", self.mine)
		self.assertFalse(seen.get("purchase_price") or seen.get("order_number"))
		for field in ("purchase_price", "order_number"):
			rows = frappe.get_list("IT Asset", {"name": self.mine}, ["name", field])
			self.assertFalse(rows[0].get(field))
		for filters in ({"purchase_price": (">", 1)}, {"order_number": "PO-77"}):
			try:
				self.assertEqual(frappe.get_list("IT Asset", filters), [])
			except frappe.PermissionError:
				pass
		self.assertFalse(frappe.has_permission("IT Asset Event", "read"))
		self.assertFalse(frappe.get_doc("Report", "IT Asset Fleet Summary").is_permitted())

	def test_each_role_can_open_its_reports(self):
		auditor = make_user("auditor@oda.test", "IT Asset Auditor")
		everyone = {self.manager, self.tech, auditor}
		for report, allowed in (
			("IT Asset Fleet Summary", {self.manager, auditor}),
			("IT Asset Compliance Gaps", everyone),
			("IT Asset Lifecycle", everyone),
			("IT Asset Access Review", {self.manager, auditor}),
		):
			for user in (*everyone, "asha@oda.test"):
				frappe.set_user(user)
				if user in allowed:
					get_script(report)
					self.assertTrue(run(report, filters={})["result"], (report, user))
				else:
					self.assertRaises(frappe.PermissionError, run, report, filters={})

	def test_saving_the_way_the_browser_does(self):
		"""Dates arrive as text and hidden fields are missing. Neither may count as an edit."""
		for user, price_seen in ((self.tech, False), (self.manager, True)):
			frappe.set_user(user)
			sent = self.load("IT Asset", self.mine)
			self.assertEqual(bool(sent.get("purchase_price")), price_seen)
			sent["hostname"] = f"HOST-{user[:6].upper()}"
			savedocs(frappe.as_json(sent), "Save")
			frappe.set_user("Administrator")
			stored = frappe.get_doc("IT Asset", self.mine)
			self.assertEqual((stored.purchase_price, stored.order_number), (60000, "PO-77"))
			event = frappe.get_last_doc("IT Asset Event", {"asset": self.mine}, order_by="sequence desc")
			self.assertEqual(list(json.loads(event.details)["changes"]), ["hostname"])
			frappe.set_user(user)
			row = self.load("IT Asset Allocation", self.my_row)
			row["remarks"] = f"By {user}"
			savedocs(frappe.as_json(row), "Save")
			row = self.load("IT Asset Allocation", self.my_row)
			row["allocation_date"] = "2020-01-01"
			self.assertRaises(frappe.ValidationError, savedocs, frappe.as_json(row), "Save")
