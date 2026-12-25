import frappe
from frappe.tests import IntegrationTestCase

from oda_assets.fleet import summary
from oda_assets.migration import Migration, read_table
from oda_assets.tasks import check_integrity
from oda_assets.tests.utils import make_holder

INV = [
	"Asset tag",
	"Status",
	"Manufacturer",
	"Model",
	"Asset type",
	"AssetTypeLookUp",
	"Color",
	"Serial number",
	"Service Tag",
	"Specifications",
	"Purchase date",
	"Purchase price",
	"Order #",
	"Condition notes",
	"Due date",
	"Mac Address",
]
ALL = [
	"ID",
	"Asset Tag",
	"Current Owner",
	"Asset Tag: Model",
	"Asset Tag: Serial number",
	"Assignment Status",
	"Date of allocation",
	"Return date",
	"Asset Tag: AssetTypeLookUp",
]
TYPES = [
	("Laptop", "LT", 49),
	("Headset", "HS", 15),
	("Monitor", "M", 11),
	("Keyboard-Mouse Combo", "KM", 5),
	("Power Utilities", "PB", 4),
	("Docking Station", "DS", 3),
	("Wireless Mouse", "WM", 3),
	("Wired Mouse", "WD", 1),
]
NOT_OWNED = "M-005, M-006, M-007, M-008, M-009, M-010, M-011"


def to_csv(rows):
	import csv
	import io

	out = io.StringIO()
	csv.writer(out).writerows(rows)
	return out.getvalue().encode("utf-8-sig")


def sample():
	"""Made-up rows shaped like the real exports: 91 assets, 84 owned, 69 in service, 51 in use."""
	inventory, allocations, in_use, retired, n = [INV], [ALL], 0, 0, 0
	for kind, prefix, count in TYPES:
		for i in range(1, count + 1):
			n += 1
			tag = f"ODA/PUN/CA/{prefix}-{i:03}"
			foreign = prefix == "M" and i >= 5
			if tag.endswith("LT-036"):
				status = "Reserved"
			elif foreign:
				status = "Available"
			elif in_use < 51:
				status, in_use = "In use", in_use + 1
			elif retired < 15:
				status, retired = "Retired", retired + 1
			else:
				status = "Available"
			dell = kind in ("Laptop", "Monitor") and not foreign
			maker = "Dell " if dell else ("Samsung" if foreign else "HP")
			inventory.append(
				[
					tag,
					status,
					maker,
					"Model X",
					kind,
					kind,
					"Black",
					"" if dell or kind == "Power Utilities" else f"SN{n:04}",
					f"TAG{n:04}" if dell else "",
					"",
					"27/03/2023",
					"0" if n % 30 == 0 else "50,000",
					"PO-1",
					"",
					"26/03/2026" if kind == "Laptop" else "",
					f"02-00-00-00-00-{n:02X}" if kind == "Laptop" else "",
				]
			)
			owner = "Asha Rao" if n % 2 else "ravi@oda.test"
			if n % 3 == 0 and not foreign and status != "Reserved":
				allocations.append(
					[
						len(allocations),
						tag,
						"Someone Gone",
						"",
						"",
						"Archived",
						"01/04/2023",
						"30/06/2023",
						"",
					]
				)
			if status == "In use":
				allocations.append([len(allocations), tag, owner, "", "", "Active", "13/04/2024", "", ""])
			if status == "Reserved":
				allocations.append([len(allocations), tag, "", "", "", "Reserved", "13/04/2024", "", ""])
	return inventory, allocations


class TestMigration(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_holder("asha@oda.test", "Asha Rao")
		make_holder("ravi@oda.test", "Ravi Kale")

	def build(self, inventory, allocations):
		return Migration(
			read_table(to_csv(inventory), "a.csv"),
			read_table(to_csv(allocations), "b.csv"),
			"DD/MM/YYYY",
			NOT_OWNED,
		)

	def test_import_matches_the_known_fleet(self):
		before = summary()
		migration = self.build(*sample())
		self.assertEqual(migration.errors, [])
		result = migration.run()
		self.assertEqual(result["assets"], 91)
		after = summary()
		grown = {k: after[k] - before[k] for k in ("total", "in_service", "in_use", "reserved")}
		self.assertEqual(grown, {"total": 84, "in_service": 69, "in_use": 51, "reserved": 1})
		self.assertEqual(dict(migration.figures())["Utilization"], "75.0%")
		self.assertEqual([p for p in check_integrity() if "ODA/PUN/CA" in p], [])
		laptop = frappe.get_doc("IT Asset", "ODA/PUN/CA/LT-001")
		self.assertEqual(
			(laptop.manufacturer, str(laptop.purchase_date), str(laptop.end_of_life_date)),
			("Dell", "2023-03-27", "2027-03-27"),
		)
		# Numbering continues, and the missing prefix was learned.
		self.assertEqual(frappe.db.get_value("IT Asset Type", "Headset", "tag_prefix"), "HS")
		new = frappe.get_doc(
			{
				"doctype": "IT Asset",
				"asset_type": "Headset",
				"manufacturer": "HP",
				"model": "H1",
				"serial_number": "NEWSN",
				"purchase_date": "2026-08-05",
			}
		).insert()
		self.assertEqual(new.name, "ODA/PUN/CA/HS-016")
		# A gap from SharePoint does not block later edits.
		laptop.hostname = "ODA-LT-001"
		laptop.save()
		# Running the same files again changes nothing.
		again = self.build(*sample()).run()
		self.assertEqual((again["assets"], again["allocations"]), (0, 0))

	def test_conflicts_are_reported_and_block_the_import(self):
		inventory, allocations = sample()
		inventory[1][1] = "Available"  # LT-001 has an Active allocation
		n = len(allocations)
		allocations += [
			[n, "ODA/PUN/CA/LT-002", "Asha Rao", "", "", "Active", "01/05/2024", "", ""],
			[n + 1, "ODA/PUN/CA/LT-999", "Asha Rao", "", "", "Archived", "01/05/2024", "02/05/2024", ""],
			[n + 2, "ODA/PUN/CA/LT-003", "Asha Rao", "", "", "Archived", "31/02/2024", "", ""],
		]
		for row in allocations:
			if row[1] == "ODA/PUN/CA/LT-004" and row[5] == "Active":
				row[2] = "Nobody Known"
		migration = self.build(inventory, allocations)
		text = "\n".join(f"{a}: {b}" for a, b in migration.errors)
		for expected in (
			"LT-001: Available, but",
			"LT-002: More than one open",
			"LT-999): Asset Tag is not",
			"cannot read the date",
			"No holder found for Nobody Known",
		):
			self.assertIn(expected, text)
		self.assertRaises(frappe.ValidationError, migration.run)

	def test_excel_files_with_real_dates(self):
		import io
		from datetime import datetime

		from openpyxl import Workbook

		def to_xlsx(rows):
			book, out = Workbook(), io.BytesIO()
			for r in rows:
				book.active.append(r)
			book.save(out)
			return out.getvalue()

		inventory, allocations = sample()
		inventory[1][10], inventory[1][11] = datetime(2023, 3, 16), 54999.5
		allocations[1][0], allocations[1][6] = 1.0, datetime(2024, 4, 5)
		m = Migration(
			read_table(to_xlsx(inventory), "a.xlsx"),
			read_table(to_xlsx(allocations), "b.XLSX"),
			"DD/MM/YYYY",
			NOT_OWNED,
		)
		self.assertEqual(m.errors, [])
		laptop = m.assets["ODA/PUN/CA/LT-001"]
		self.assertEqual((str(laptop["purchase_date"]), laptop["purchase_price"]), ("2023-03-16", 54999.5))
		self.assertEqual((m.rows[0]["legacy_id"], str(m.rows[0]["allocation_date"])), ("1", "2024-04-05"))
		self.assertRaises(frappe.ValidationError, read_table, b"x", "macro.xlsm")

	def test_report_escapes_html(self):
		inventory, allocations = sample()
		allocations[1][2] = "<img src=x onerror=alert(1)>"
		self.assertNotIn("<img", self.build(inventory, allocations).html())
