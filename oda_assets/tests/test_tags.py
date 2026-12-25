import json
from unittest.mock import patch

import frappe
from frappe.desk.form.save import savedocs
from frappe.tests import IntegrationTestCase

from oda_assets import lifecycle
from oda_assets.fleet import summary
from oda_assets.install import ASSET_TYPES
from oda_assets.oda_assets.doctype.it_asset.it_asset import get_form_rules
from oda_assets.tests.test_migration import ALL, INV, Migration, read_table, to_csv
from oda_assets.tests.utils import make_holder, make_laptop, make_user

BASE = "ODA/PUN/CA/"


def make(kind, **kw):
	return frappe.get_doc(
		{
			"doctype": "IT Asset",
			"asset_type": kind,
			"manufacturer": "HP",
			"model": "X",
			"serial_number": frappe.generate_hash(length=10),
			"purchase_date": "2026-08-05",
			**kw,
		}
	)


class TestTagsAndTypes(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	tearDown = setUp

	def add_series(self, kind, *series):
		doc = frappe.get_doc("IT Asset Type", kind)
		for s in series:
			doc.append("tag_series", {"series": s})
		return doc.save()

	def test_every_type_has_a_series(self):
		"""ODA's own convention. Only Oven has no series yet."""
		for kind, (series, *_options) in ASSET_TYPES.items():
			found = [r.series for r in frappe.get_doc("IT Asset Type", kind).tag_series]
			self.assertEqual(found[:1], [f"ODA/PUN/{series}"] if series else [], kind)
		wired, wireless = (make(k).insert().name for k in ("Wired Mouse", "Wireless Mouse"))
		self.assertEqual(int(wireless[-3:]), int(wired[-3:]) + 1)
		self.assertRaises(frappe.ValidationError, make("Oven").insert)

	def test_fixed_equipment_has_a_place_and_no_owner(self):
		before = summary()
		chair = frappe.get_doc(
			{
				"doctype": "IT Asset",
				"asset_type": "Chair",
				"location": "Floor 2",
				"purchase_date": "2020-01-01",
			}
		).insert()
		self.assertRegex(chair.name, r"^ODA/PUN/OE/CH-\d{3}$")
		self.assertEqual((chair.issuable, chair.end_of_life_date, chair.has_data_gaps), (0, None, 0))
		self.assertEqual(summary(), before)
		asha = make_holder("asha@oda.test", "Asha Rao")
		self.assertRaisesRegex(
			frappe.ValidationError, "fixed equipment", lifecycle.issue_asset, chair.name, asha
		)
		self.assertRaises(frappe.ValidationError, lifecycle.reserve_asset, chair.name, "x")
		rules = get_form_rules("Chair")
		self.assertEqual(rules["required"], [])
		self.assertNotIn("location", rules["unused"])
		self.assertIn("serial_number", rules["unused"])
		self.assertRaises(frappe.ValidationError, make("Headset", location="Floor 2").insert)
		self.assertRaises(frappe.MandatoryError, make("Headset", manufacturer=None).insert)
		firewall = get_form_rules("Firewall", "SonicWall")
		self.assertIn("serial_number", firewall["required"])
		self.assertNotIn("mac_address", firewall["unused"] + firewall["required"])
		# When the type changes to issued, its assets follow.
		kind = frappe.get_doc("IT Asset Type", "Chair")
		kind.issuable = 1
		kind.save()
		self.assertEqual(frappe.db.get_value("IT Asset", chair.name, "issuable"), 1)

	def test_the_chosen_series_gives_the_number(self):
		self.add_series("Keyboard-Mouse Combo", "oda/mum/km-", "ODA/BLR/KM")
		rules = get_form_rules("Keyboard-Mouse Combo", "HP")
		self.assertEqual([r["series"] for r in rules["series"]], [BASE + "KM-", "ODA/MUM/KM-", "ODA/BLR/KM"])
		self.assertEqual(rules["series"][1]["next"], "ODA/MUM/KM-001")
		self.assertEqual(
			make("Keyboard-Mouse Combo", tag_series="ODA/MUM/KM-").insert().name, "ODA/MUM/KM-001"
		)
		self.assertEqual(
			make("Keyboard-Mouse Combo", tag_series="ODA/MUM/KM-").insert().name, "ODA/MUM/KM-002"
		)
		# No choice means the first series. The number shown before is the number given.
		shown = get_form_rules("Keyboard-Mouse Combo", "HP")["series"][0]["next"]
		self.assertEqual(make("Keyboard-Mouse Combo").insert().name, shown)
		self.assertRaises(
			frappe.ValidationError, make("Keyboard-Mouse Combo", tag_series=BASE + "LT-").insert
		)

	def test_any_existing_tag_is_accepted(self):
		for typed, kept, series in (
			(" oda/pun/ca/hp-700 ", BASE + "HP-700", BASE + "HP-"),
			("ODA/OLD/HEADSET-7", "ODA/OLD/HEADSET-7", None),
			("RECEPTION", "RECEPTION", None),
			("SN123456789012345", "SN123456789012345", None),
		):
			# The form always sends a series too. The typed tag wins.
			doc = make("Headset", asset_tag=typed, tag_series=BASE + "HP-").insert()
			self.assertEqual((doc.name, doc.tag_series), (kept, series))
		self.assertRaises(frappe.DuplicateEntryError, make("Headset", asset_tag="RECEPTION").insert)
		# A number that is already in use is skipped.
		self.add_series("Headset", "ZZ-")
		make("Headset", asset_tag="ZZ-001").insert()
		self.assertEqual(make("Headset", tag_series="ZZ-").insert().name, "ZZ-002")

	def test_bad_series_are_refused(self):
		self.assertRaises(frappe.ValidationError, self.add_series, "Headset", "ODA/2026")
		self.assertRaises(frappe.ValidationError, self.add_series, "Headset", BASE + "HP-")

	def test_fields_follow_the_type(self):
		mouse, laptop = get_form_rules("Wireless Mouse", "HP"), get_form_rules("Laptop", "Dell")
		for f in (
			"mac_address",
			"service_tag",
			"specifications",
			"hostname",
			"disk_encrypted",
			"classification",
		):
			self.assertIn(f, mouse["unused"])
			self.assertNotIn(f, laptop["unused"])
		self.assertNotIn("serial_number", mouse["unused"])
		self.assertEqual(set(mouse["required"]), {"manufacturer", "model", "serial_number", "purchase_date"})
		self.assertTrue({"service_tag", "mac_address", "warranty_end_date"} <= set(laptop["required"]))
		self.assertIn("service_tag", get_form_rules("Laptop", "HP")["unused"])
		self.assertIn("serial_number", get_form_rules("Laptop", "HP")["required"])
		self.assertNotIn("purchase_date", get_form_rules("Laptop", "HP", 0)["required"])
		dock = get_form_rules("Docking Station", "HP")
		self.assertNotIn("mac_address", dock["unused"] + dock["required"])
		self.assertEqual(get_form_rules()["series"], [])

	def test_the_server_refuses_fields_the_type_does_not_use(self):
		for extra in (
			{"mac_address": "02:00:00:00:00:01"},
			{"hostname": "MOUSE"},
			{"disk_encrypted": "Yes"},
			{"classification": "Internal"},
		):
			self.assertRaisesRegex(
				frappe.ValidationError, "Not used for", make("Wireless Mouse", **extra).insert
			)
		make("Docking Station", mac_address="02:00:00:00:00:02").insert()
		# A value from before the type was changed may stay, but not be replaced by another one.
		laptop = make_laptop(asset_tag="ODA/OLD/1", hostname="OLD")
		laptop.asset_type = "Monitor"
		sent = json.loads(frappe.as_json(laptop))
		savedocs(frappe.as_json(sent), "Save")
		laptop.reload()
		self.assertEqual(laptop.hostname, "OLD")
		laptop.hostname = "NEW"
		self.assertRaises(frappe.ValidationError, laptop.save)

	def test_series_is_not_an_edit(self):
		"""Changing it later has no effect and writes no event."""
		frappe.set_user(make_user("ittech@oda.test", "IT Asset User"))
		doc = make("Headset").insert()
		sent = json.loads(frappe.as_json(doc))
		sent["tag_series"] = "SOMETHING-"
		savedocs(frappe.as_json(sent), "Save")
		self.assertEqual(
			frappe.db.get_value("IT Asset", doc.name, ["tag_series", "event_count"]), (BASE + "HP-", 1)
		)

	def test_ordinary_user_gets_no_series(self):
		frappe.set_user(make_user("nobody@oda.test", "Test Desk Role"))
		self.assertEqual(get_form_rules("Laptop", "Dell")["series"], [])

	def test_sharepoint_import_learns_every_series(self):
		def line(tag, kind="Speaker"):
			n = frappe.generate_hash(length=8)
			return [tag, "Available", "HP", "M", kind, "", "", n, "", "", "", "", "", "", "", ""]

		tags = ["ODA/MUM/SPK-0007", "ODA/MUM/SPK-0009", "ODA/DEL/SPK-1", "FRONT DESK", "CLIENT-1"]
		inventory = [INV, *(line(t) for t in tags)]
		make_holder("asha@oda.test", "Asha Rao")
		allocations = [
			ALL,
			["1", tags[0], "asha@oda.test", "", "", "Archived", "01/04/2023", "30/06/2023", ""],
		]
		m = Migration(
			read_table(to_csv(inventory), "a.csv"),
			read_table(to_csv(allocations), "b.csv"),
			"DD/MM/YYYY",
			"CLIENT-1",
		)
		self.assertEqual(m.errors, [])
		self.assertIn("ODA/MUM/SPK-, ODA/DEL/SPK-", m.html())
		self.assertEqual(m.run()["assets"], 5)
		rows = [(r.series, r.digits) for r in frappe.get_doc("IT Asset Type", "Speaker").tag_series]
		# The series that is really used comes first, and the client's own tag is not a series of ours.
		self.assertEqual(rows, [("ODA/MUM/SPK-", 4), (BASE + "SP-", 3), ("ODA/DEL/SPK-", 1)])
		self.assertEqual(make("Speaker").insert().name, "ODA/MUM/SPK-0010")

	def test_standard_data_import(self):
		self.add_series("Headset", "ODA/IMP/HP-")
		frappe.set_user(make_user("importer@oda.test", "System Manager", "IT Asset Manager"))
		rows = [
			"Asset Type,Tag Series,Asset Tag,Manufacturer,Model,Serial Number,Purchase Date",
			"Headset,,ODA/IMP/HP-020,HP,Import A,IMPA,2026-08-05",
			"Headset,ODA/IMP/HP-,,HP,Import B,IMPB,2026-08-05",
			"Headset,,OLD HEADSET,HP,Import C,IMPC,2026-08-05",
		]
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "assets.csv", "is_private": 1, "content": "\n".join(rows)}
		).insert()
		doc = frappe.get_doc(
			{
				"doctype": "Data Import",
				"reference_doctype": "IT Asset",
				"import_type": "Insert New Records",
				"import_file": file.file_url,
				"mute_emails": 1,
			}
		).insert()
		with patch("frappe.db.commit"), patch("frappe.db.rollback"):
			importer = doc.get_importer()
			importer.import_data()
		found = dict(
			frappe.get_all("IT Asset", {"serial_number": ("like", "IMP%")}, ["model", "name"], as_list=True)
		)
		self.assertEqual(
			found,
			{"Import A": "ODA/IMP/HP-020", "Import B": "ODA/IMP/HP-021", "Import C": "OLD HEADSET"},
			importer.import_file.get_warnings(),
		)
