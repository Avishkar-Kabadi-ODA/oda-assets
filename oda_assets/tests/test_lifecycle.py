from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from oda_assets import lifecycle
from oda_assets.events import verify_chain
from oda_assets.permissions import holder_query
from oda_assets.tasks import check_integrity, weekly_digest
from oda_assets.tests.utils import make_holder, make_laptop, make_user, wipe


class TestLifecycle(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.asha = make_holder("asha@oda.test", "Asha Rao")
		cls.ravi = make_holder("ravi@oda.test", "Ravi Kale")
		cls.manager = make_user("itmanager@oda.test", "IT Asset Manager")
		cls.tech = make_user("ittech@oda.test", "IT Asset User")
		cls.auditor = make_user("auditor@oda.test", "IT Asset Auditor")

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def state(self, asset):
		return frappe.db.get_value(
			"IT Asset", asset, ["status", "custodian", "current_allocation", "wipe_pending"], as_dict=True
		)

	# ------------------------------------------------ problems 1 and 2: one source of truth

	def test_issue_and_return_drive_the_status(self):
		asset = make_laptop().name
		allocation = lifecycle.issue_asset(asset, self.asha, allocation_date=add_days(today(), -5))
		s = self.state(asset)
		self.assertEqual((s.status, s.custodian, s.current_allocation), ("In use", self.asha, allocation))
		lifecycle.return_asset(asset, condition="Scratch on lid")
		s = self.state(asset)
		self.assertEqual(
			(s.status, s.custodian, s.current_allocation, s.wipe_pending), ("Available", None, None, 1)
		)
		row = frappe.get_doc("IT Asset Allocation", allocation)
		self.assertEqual((row.assignment_status, str(row.return_date)), ("Archived", today()))
		self.assertIsNone(verify_chain(asset))

	def test_second_open_allocation_is_refused(self):
		asset = make_laptop().name
		lifecycle.issue_asset(asset, self.asha)
		self.assertRaises(frappe.ValidationError, lifecycle.issue_asset, asset, self.ravi)
		# Even a row written past the controller hits the unique index.
		row = frappe.get_doc(
			{
				"doctype": "IT Asset Allocation",
				"asset": asset,
				"holder": self.ravi,
				"allocation_date": today(),
				"assignment_status": "Active",
			}
		)
		row.flags.migration = True
		self.assertRaises(frappe.UniqueValidationError, row.insert)

	def test_status_cannot_be_typed(self):
		doc = make_laptop(status="Disposed", custodian=self.asha)
		self.assertEqual((doc.status, doc.custodian), ("Available", None))
		doc.status = "In use"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_client_cannot_smuggle_flags(self):
		frappe.set_user(self.tech)
		doc = make_laptop()
		payload = doc.as_dict()
		payload.update({"status": "Disposed", "flags": {"via_lifecycle": True, "ignore_permissions": True}})
		from frappe.client import insert, save

		self.assertRaises(frappe.ValidationError, save, frappe.as_json(payload))
		new = insert(
			{
				"doctype": "IT Asset",
				"asset_type": "Headset",
				"manufacturer": "HP",
				"model": "H",
				"serial_number": frappe.generate_hash(),
				"asset_tag": "ODA/PUN/CA/HS-901",
				"purchase_date": "2026-08-05",
				"status": "Disposed",
				"flags": {"migration": True},
			}
		)
		self.assertEqual(new.status, "Available")
		event = {
			"doctype": "IT Asset Event",
			"asset": doc.name,
			"event_type": "Fake",
			"flags": {"via_log_event": True},
		}
		self.assertRaises(frappe.PermissionError, insert, event)

	def test_wipe_blocks_reissue(self):
		asset = make_laptop().name
		lifecycle.issue_asset(asset, self.asha)
		lifecycle.return_asset(asset)
		self.assertRaises(frappe.ValidationError, lifecycle.issue_asset, asset, self.ravi)
		wipe(asset)
		lifecycle.issue_asset(asset, self.ravi)
		self.assertEqual(self.state(asset).status, "In use")

	def test_repair_keeps_the_owner(self):
		asset = make_laptop().name
		lifecycle.issue_asset(asset, self.asha)
		lifecycle.send_to_repair(asset, "Screen, at Dell")
		self.assertEqual(self.state(asset).custodian, self.asha)
		lifecycle.back_from_repair(asset)
		self.assertEqual(self.state(asset).status, "In use")
		lifecycle.send_to_repair(asset, "Keyboard")
		lifecycle.return_asset(asset)
		self.assertEqual(self.state(asset).status, "In repair")
		lifecycle.back_from_repair(asset)
		self.assertEqual(self.state(asset).status, "Available")

	def test_reserve_and_release(self):
		asset = make_laptop().name
		row = lifecycle.reserve_asset(asset, "Admin laptop")
		self.assertEqual(self.state(asset).status, "Reserved")
		self.assertRaises(frappe.ValidationError, lifecycle.issue_asset, asset, self.asha)
		lifecycle.release_reservation(asset)
		self.assertEqual(self.state(asset).status, "Available")
		self.assertEqual(frappe.db.get_value("IT Asset Allocation", row, "assignment_status"), "Archived")

	def test_retire_while_issued_and_dispose(self):
		asset = make_laptop().name
		allocation = lifecycle.issue_asset(asset, self.asha)
		self.assertRaises(frappe.ValidationError, lifecycle.dispose_asset, asset, "E-waste recycler")
		lifecycle.retire_asset(asset, "Board failure")
		row = frappe.get_doc("IT Asset Allocation", allocation)
		self.assertEqual((row.assignment_status, row.return_date), ("Retired", None))
		self.assertRaises(frappe.ValidationError, lifecycle.dispose_asset, asset, "E-waste recycler")
		lifecycle.dispose_asset(
			asset,
			"E-waste recycler",
			sanitisation_method="Destroy (physical destruction)",
			sanitisation_evidence="CERT-9",
		)
		doc = frappe.get_doc("IT Asset", asset)
		self.assertEqual(doc.status, "Disposed")
		doc.condition_notes = "edit"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_report_lost(self):
		asset = make_laptop().name
		lifecycle.issue_asset(asset, self.asha)
		with patch("frappe.sendmail") as sendmail:
			lifecycle.report_lost(asset, "Left in a <b>cab</b>")
		self.assertIn("&lt;b&gt;cab", sendmail.call_args.kwargs["message"])
		self.assertIn(self.manager, sendmail.call_args.kwargs["recipients"])
		self.assertEqual(self.state(asset).status, "Lost")

	# ------------------------------------------------ problems 3, 4 and 8: field rules

	def test_required_fields_follow_type_and_manufacturer(self):
		self.assertRaises(frappe.MandatoryError, make_laptop, service_tag=None)
		self.assertRaises(frappe.MandatoryError, make_laptop, mac_address=None)
		self.assertRaises(frappe.MandatoryError, make_laptop, warranty_end_date=None)
		self.assertRaises(frappe.MandatoryError, make_laptop, manufacturer="HP")  # HP needs a serial number
		pb = {
			"doctype": "IT Asset",
			"asset_type": "Power Utilities",
			"manufacturer": "Zebronics",
			"model": "UPS",
			"purchase_date": "2026-08-05",
		}
		doc = frappe.get_doc(pb).insert()
		self.assertTrue(doc.name.startswith("ODA/PUN/CA/PB-"))
		self.assertIn("Purchase Price", doc.data_gaps)
		self.assertFalse(doc.purchase_price)

	def test_mac_is_normalised_and_unique(self):
		doc = make_laptop(mac_address="aa-bb-cc-11-22-33")
		self.assertEqual(doc.mac_address, "AA:BB:CC:11:22:33")
		self.assertRaises(frappe.DuplicateEntryError, make_laptop, mac_address="AABB.CC11.2233")
		self.assertRaises(frappe.ValidationError, make_laptop, mac_address="AA:BB")

	# ------------------------------------------------ history and audit log

	def test_history_is_immutable(self):
		asset = make_laptop().name
		row = frappe.get_doc("IT Asset Allocation", lifecycle.issue_asset(asset, self.asha))
		row.remarks = "Has a dock too"
		row.save()
		row.assignment_status = "Archived"
		self.assertRaises(frappe.ValidationError, row.save)
		lifecycle.return_asset(asset)
		row.reload()
		row.remarks = "Changed later"
		self.assertRaises(frappe.ValidationError, row.save)
		self.assertRaises(frappe.ValidationError, row.delete)
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, "IT Asset", asset)

	def test_audit_log_detects_tampering(self):
		def broken():
			return [p for p in check_integrity() if asset in p]

		asset = make_laptop().name
		lifecycle.issue_asset(asset, self.asha)
		doc = frappe.get_doc("IT Asset", asset)
		doc.color = "Black"
		doc.save()
		self.assertEqual(broken(), [])
		event = frappe.get_last_doc(
			"IT Asset Event", {"asset": asset, "event_type": "Issued"}, order_by="sequence desc"
		)
		self.assertRaises(frappe.PermissionError, event.save)
		self.assertRaises(frappe.PermissionError, event.delete)
		frappe.db.set_value("IT Asset Event", event.name, "holder", self.ravi, update_modified=False)
		self.assertIn("altered", broken()[0])
		frappe.db.set_value("IT Asset Event", event.name, "holder", self.asha, update_modified=False)
		self.assertEqual(broken(), [])
		last = frappe.db.get_value("IT Asset Event", {"asset": asset}, "name", order_by="sequence desc")
		frappe.db.delete("IT Asset Event", {"name": last})
		self.assertIn("missing", broken()[0])

	def test_unused_asset_can_be_deleted_but_leaves_a_trace(self):
		asset = make_laptop().name
		frappe.delete_doc("IT Asset", asset)
		self.assertTrue(frappe.db.exists("IT Asset Event", {"asset": asset, "event_type": "Deleted"}))
		self.assertIsNone(verify_chain(asset))

	# ------------------------------------------------ access

	def test_holder_sees_only_own_assets(self):
		mine, other = make_laptop().name, make_laptop().name
		row = lifecycle.issue_asset(mine, self.asha)
		lifecycle.issue_asset(other, self.ravi)
		frappe.set_user("asha@oda.test")
		names = [d.name for d in frappe.get_list("IT Asset", limit=0)]
		self.assertIn(mine, names)
		self.assertNotIn(other, names)
		self.assertTrue(frappe.has_permission("IT Asset", "read", mine))
		self.assertFalse(frappe.has_permission("IT Asset", "read", other))
		self.assertFalse(frappe.has_permission("IT Asset", "write", mine))
		self.assertEqual(
			frappe.get_list("IT Asset", {"name": mine}, ["mac_address"])[0].mac_address, "XXXXXXXX"
		)
		self.assertRaises(frappe.PermissionError, lifecycle.issue_asset, mine, self.asha)
		self.assertRaises(frappe.PermissionError, lifecycle.return_asset, mine)
		self.assertRaises(frappe.PermissionError, holder_query, "IT Asset Holder", "", "name", 0, 20, {})
		self.assertRaises(frappe.PermissionError, frappe.get_list, "IT Asset Event")
		lifecycle.acknowledge(row)
		self.assertEqual(frappe.db.get_value("IT Asset Allocation", row, "acknowledged"), 1)
		frappe.set_user("ravi@oda.test")
		self.assertRaises(frappe.PermissionError, lifecycle.acknowledge, row)

	def test_role_separation(self):
		doc = make_laptop(purchase_price=60000)
		frappe.set_user(self.tech)
		seen = frappe.get_doc("IT Asset", doc.name)
		seen.apply_fieldlevel_read_permissions()
		self.assertFalse(seen.get("purchase_price"))
		self.assertRaises(frappe.PermissionError, lifecycle.retire_asset, doc.name, "x")
		self.assertRaises(frappe.PermissionError, lifecycle.dispose_asset, doc.name, "x")
		lifecycle.issue_asset(doc.name, self.asha)
		self.assertTrue(holder_query("IT Asset Holder", "Asha", "name", 0, 20, {}))
		# A technician's edit must not wipe the price that they cannot see.
		edit = frappe.get_doc("IT Asset", doc.name)
		edit.purchase_price = 1
		edit.hostname = "ODA-LT-1"
		edit.save()
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("IT Asset", doc.name, "purchase_price"), 60000)
		frappe.set_user(self.auditor)
		self.assertTrue(frappe.get_list("IT Asset Event", limit=1))
		self.assertRaises(frappe.PermissionError, lifecycle.return_asset, doc.name)
		self.assertRaises(frappe.PermissionError, lifecycle.verify_asset, doc.name)
		self.assertRaises(frappe.PermissionError, lifecycle.report_lost, doc.name, "x")

	def test_change_history_does_not_leak_the_price(self):
		"""Frappe's own Version rows are shown to anyone who can read the record, so they stay off."""
		doc = make_laptop(purchase_price=60000)
		doc.purchase_price = 61234
		doc.save()
		self.assertFalse(frappe.db.exists("Version", {"ref_doctype": "IT Asset", "docname": doc.name}))
		event = frappe.get_last_doc(
			"IT Asset Event", {"asset": doc.name, "event_type": "Details changed"}, order_by="sequence desc"
		)
		self.assertIn("61234", event.details)

	def test_staff_who_are_holders_still_see_every_allocation(self):
		"""A User Permission on their own Holder record must not hide the register from asset staff."""
		email = "manager.holder@oda.test"
		holder = make_holder(email, "Test Manager")
		frappe.get_doc("User", email).add_roles("IT Asset Manager")
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": email,
				"allow": "IT Asset Holder",
				"for_value": holder,
				"apply_to_all_doctypes": 1,
			}
		).insert()
		row = lifecycle.issue_asset(make_laptop().name, self.asha)
		frappe.set_user(email)
		self.assertTrue(frappe.get_list("IT Asset Allocation", {"name": row}))
		self.assertTrue(frappe.has_permission("IT Asset Allocation", "read", row))

	# ------------------------------------------------ leaving

	def test_exit_with_open_assets(self):
		holder = make_holder("leaver@oda.test", "Leaver One")
		asset = make_laptop().name
		lifecycle.issue_asset(asset, holder)
		doc = frappe.get_doc("IT Asset Holder", holder)
		doc.status = "Left"
		frappe.db.set_single_value("IT Asset Settings", "block_exit_with_open_assets", 1)
		self.assertRaises(frappe.ValidationError, doc.save)
		frappe.db.set_single_value("IT Asset Settings", "block_exit_with_open_assets", 0)
		doc.reload()
		doc.status = "Left"
		doc.save()
		from oda_assets.fleet import compliance_gaps

		self.assertIn(
			"Held by someone who has left", [g["gap"] for g in compliance_gaps() if g["asset"] == asset]
		)

	def test_reports_and_digest_run(self):
		make_laptop()
		weekly_digest()
		for name in ("Fleet Summary", "Compliance Gaps", "Lifecycle", "Access Review"):
			module = "it_asset_" + frappe.scrub(name)
			columns, data = frappe.get_attr(f"oda_assets.oda_assets.report.{module}.{module}.execute")({})[:2]
			self.assertTrue(columns and data, name)
