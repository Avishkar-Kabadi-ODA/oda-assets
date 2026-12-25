import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from oda_assets import lifecycle
from oda_assets.events import verify_chain
from oda_assets.tests.utils import make_holder, make_laptop, wipe


class TestReservation(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.asha = make_holder("asha@oda.test", "Asha Rao")
		self.ravi = make_holder("ravi@oda.test", "Ravi Kale")
		self.asset = make_laptop().name

	def status(self):
		return frappe.db.get_value("IT Asset", self.asset, "status")

	def test_reserved_asset_goes_only_to_its_person(self):
		reserved = lifecycle.reserve_asset(self.asset, "Joins Monday", self.asha)
		self.assertRaisesRegex(
			frappe.ValidationError, "reserved for Asha Rao", lifecycle.issue_asset, self.asset, self.ravi
		)
		self.assertRaises(
			frappe.ValidationError, lifecycle.issue_asset, self.asset, self.asha, add_days(today(), -1)
		)
		self.assertEqual(self.status(), "Reserved")
		issued = lifecycle.issue_asset(self.asset, self.asha)
		self.assertEqual(self.status(), "In use")
		self.assertEqual(frappe.db.get_value("IT Asset", self.asset, "current_allocation"), issued)
		self.assertEqual(
			frappe.get_all(
				"IT Asset Allocation",
				{"asset": self.asset},
				["name", "assignment_status", "open_key"],
				order_by="name",
				as_list=True,
			),
			((reserved, "Archived", None), (issued, "Active", self.asset)),
		)
		event = frappe.get_last_doc(
			"IT Asset Event", {"asset": self.asset, "event_type": "Issued"}, order_by="sequence desc"
		)
		self.assertEqual((event.from_status, event.to_status), ("Reserved", "In use"))
		self.assertIn(reserved, event.details)
		self.assertIsNone(verify_chain(self.asset))

	def test_reservation_without_a_person_must_be_released(self):
		lifecycle.reserve_asset(self.asset, "Spare")
		self.assertRaisesRegex(
			frappe.ValidationError, "not for a named person", lifecycle.issue_asset, self.asset, self.asha
		)

	def test_reservation_does_not_get_around_the_wipe(self):
		lifecycle.issue_asset(self.asset, self.ravi)
		lifecycle.return_asset(self.asset)
		lifecycle.reserve_asset(self.asset, "Next user", self.asha)
		self.assertRaisesRegex(frappe.ValidationError, "wipe", lifecycle.issue_asset, self.asset, self.asha)
		wipe(self.asset)
		lifecycle.issue_asset(self.asset, self.asha)
		self.assertEqual(self.status(), "In use")
