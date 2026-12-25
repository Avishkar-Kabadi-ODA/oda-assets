from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from oda_assets import lifecycle
from oda_assets.audit_key import CONFIG_KEY, AuditKeyMissingError, ensure_audit_key
from oda_assets.events import verify_chain
from oda_assets.tasks import daily_integrity_check
from oda_assets.tests.utils import make_laptop


class TestAuditKey(IntegrationTestCase):
	def without_key(self):
		conf = frappe._dict(frappe.conf)
		conf.pop(CONFIG_KEY)
		return patch.object(frappe.local, "conf", conf)

	def test_the_log_does_not_depend_on_the_sites_encryption_key(self):
		asset = make_laptop().name
		with patch.dict(frappe.local.conf, {"encryption_key": "another-site"}):
			self.assertIsNone(verify_chain(asset))
		with patch.dict(frappe.local.conf, {CONFIG_KEY: "another-app-key"}):
			self.assertIn("altered", verify_chain(asset))

	def test_a_missing_key_stops_every_change(self):
		asset = make_laptop().name
		with self.without_key():
			self.assertRaises(AuditKeyMissingError, lifecycle.verify_asset, asset)
			self.assertRaises(AuditKeyMissingError, verify_chain, asset)
			with patch("oda_assets.tasks.notify") as notify:
				daily_integrity_check()
			self.assertIn(CONFIG_KEY, notify.call_args.args[1][0])

	def test_the_key_is_created_once_and_never_replaced(self):
		make_laptop()
		with patch("oda_assets.audit_key.update_site_config") as write:
			ensure_audit_key()
			write.assert_not_called()  # it exists
			with patch("frappe.get_site_config", return_value={}):
				self.assertRaises(AuditKeyMissingError, ensure_audit_key)
				write.assert_not_called()  # it is lost, and there are events
				with patch("frappe.db.count", return_value=0), patch("frappe.db.exists", return_value=None):
					ensure_audit_key()
		write.assert_called_once()
		self.assertEqual(len(write.call_args.args[1]), 64)
