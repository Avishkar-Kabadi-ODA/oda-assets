from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from oda_assets import alerts, lifecycle
from oda_assets.tests.utils import make_holder, make_laptop


class TestAlerts(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.holder = make_holder("asha@oda.test", "Asha Rao")
		self.asset = make_laptop().name
		frappe.db.set_single_value("IT Asset Settings", "acknowledgement_reminder_days", 3)

	def issue(self, holder=None):
		return lifecycle.issue_asset(self.asset, holder or self.holder)

	def in_app(self, row):
		return frappe.get_all(
			"Notification Log", {"document_name": row}, ["for_user", "type", "document_type"], as_list=True
		)

	def alert_date(self, row):
		return str(frappe.db.get_value("IT Asset Allocation", row, "last_alert_on") or "")

	def test_issue_queues_the_alert_for_after_the_commit(self):
		with patch.object(frappe.db.after_commit, "_functions", type(frappe.db.after_commit._functions)()):
			with patch("frappe.enqueue") as enqueue:
				row = self.issue()
				enqueue.assert_not_called()
				frappe.db.after_commit.run()
			self.assertEqual(enqueue.call_args.args[0], "oda_assets.alerts.send_issue_alert")
			self.assertEqual(enqueue.call_args.kwargs["allocation"], row)
			with patch("frappe.enqueue", side_effect=ConnectionError("queue is down")):
				alerts.queue_issue_alert(row)
				frappe.db.after_commit.run()  # must not raise: the issue is already stored

	def test_holder_gets_one_email_and_one_in_app_alert(self):
		row = self.issue()
		with patch("frappe.sendmail") as sendmail:
			alerts.send_issue_alert(row)
			alerts.send_issue_alert(row)
		sendmail.assert_called_once()
		self.assertEqual(sendmail.call_args.kwargs["recipients"], ["asha@oda.test"])
		self.assertIn(f"/desk/it-asset-allocation/{row}", sendmail.call_args.kwargs["message"])
		self.assertEqual(self.in_app(row), (("asha@oda.test", "Alert", "IT Asset Allocation"),))
		self.assertEqual(self.alert_date(row), today())

	def test_a_failed_email_changes_nothing_else(self):
		row = self.issue()
		frappe.clear_messages()
		with patch("frappe.sendmail", side_effect=frappe.OutgoingEmailError("no mail server")):
			alerts.send_issue_alert(row)
		self.assertEqual(frappe.db.get_value("IT Asset", self.asset, "status"), "In use")
		self.assertEqual(len(self.in_app(row)), 1)
		self.assertEqual(frappe.get_message_log(), [])

	def test_no_link_for_someone_who_cannot_sign_in(self):
		holder = make_holder("nologin@oda.test", "No <b>Login</b>", login=False)
		row = self.issue(holder)
		with patch("frappe.sendmail") as sendmail:
			alerts.send_issue_alert(row)
		message = sendmail.call_args.kwargs["message"]
		self.assertNotIn("href", message)
		self.assertNotIn("<b>Login", message)
		self.assertFalse(self.in_app(row))

	def test_reminders_repeat_until_acknowledged(self):
		def remind():
			with patch("frappe.sendmail") as sendmail:
				alerts.remind_unacknowledged()
			return [c for c in sendmail.call_args_list if self.asset in c.kwargs["message"]]

		row = self.issue()
		self.assertEqual(remind(), [])  # issued today, so the first alert is still on its way
		values = {"creation": add_days(today(), -4), "last_alert_on": add_days(today(), -2)}
		frappe.db.set_value("IT Asset Allocation", row, values, update_modified=False)
		self.assertEqual(remind(), [])
		frappe.db.set_value("IT Asset Allocation", row, "last_alert_on", None, update_modified=False)
		self.assertEqual(len(remind()), 1)  # the first alert was lost
		self.assertEqual(remind(), [])
		frappe.db.set_value("IT Asset Allocation", row, "last_alert_on", add_days(today(), -3))
		frappe.db.set_single_value("IT Asset Settings", "acknowledgement_reminder_days", 0)
		self.assertEqual(remind(), [])
		frappe.db.set_single_value("IT Asset Settings", "acknowledgement_reminder_days", 3)
		self.assertEqual(len(remind()), 1)
		frappe.db.set_value("IT Asset Allocation", row, "last_alert_on", add_days(today(), -9))
		frappe.set_user("asha@oda.test")
		lifecycle.acknowledge(row)
		frappe.set_user("Administrator")
		self.assertEqual(remind(), [])

	def test_an_alert_does_not_block_a_form_that_was_open(self):
		row = self.issue()
		stale = frappe.get_doc(frappe.parse_json(frappe.as_json(frappe.get_doc("IT Asset Allocation", row))))
		with patch("frappe.sendmail"):
			alerts.send_issue_alert(row)
		stale.remarks = "Has a dock too"
		stale.save()
		self.assertEqual(self.alert_date(row), today())
