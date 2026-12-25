"""SharePoint migration: read the two list exports, check everything, then import in one transaction."""

import csv
import hashlib
import io
import re
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate, today

from oda_assets.constants import (
	ACTIVE,
	ARCHIVED,
	AVAILABLE,
	DISPOSED,
	IN_REPAIR,
	IN_SERVICE,
	IN_USE,
	LOST,
	OPEN_ALLOCATION,
	RESERVED,
	RETIRED,
)

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 5000

# SharePoint column header (lower case, letters and digits only) -> field
INVENTORY = {
	"assettag": "asset_tag",
	"status": "status",
	"manufacturer": "manufacturer",
	"model": "model",
	"assettype": "asset_type",
	"assettypelookup": "asset_type_fallback",
	"color": "color",
	"serialnumber": "serial_number",
	"servicetag": "service_tag",
	"specifications": "specifications",
	"purchasedate": "purchase_date",
	"purchaseprice": "purchase_price",
	"order": "order_number",
	"ordernumber": "order_number",
	"conditionnotes": "condition_notes",
	"duedate": "warranty_end_date",
	"macaddress": "mac_address",
}
ALLOCATIONS = {
	"id": "legacy_id",
	"assettag": "asset_tag",
	"currentowner": "owner",
	"currentowneremail": "owner_email",
	"owneremail": "owner_email",
	"assignmentstatus": "assignment_status",
	"dateofallocation": "allocation_date",
	"returndate": "return_date",
}
STATUS = {
	"available": AVAILABLE,
	"in use": IN_USE,
	"in repair": IN_REPAIR,
	"reserved": RESERVED,
	"retired": RETIRED,
	"disposed": DISPOSED,
	"scrapped": DISPOSED,
	"lost": LOST,
}
ASSIGNMENT = {"active": ACTIVE, "archived": ARCHIVED, "reserved": RESERVED, "retired": RETIRED}
FORMATS = {"DD/MM/YYYY": "%d/%m/%Y", "MM/DD/YYYY": "%m/%d/%Y", "YYYY-MM-DD": "%Y-%m-%d"}


def clean(value) -> str:
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return " ".join(str(value).replace("\u200b", "").split())


def read_table(content: bytes, filename: str) -> list[dict]:
	if len(content) > MAX_BYTES:
		frappe.throw(_("{0} is larger than 10 MB").format(filename))
	if filename.lower().endswith(".csv"):
		try:
			text = content.decode("utf-8-sig")
		except UnicodeDecodeError:
			text = content.decode("cp1252")
		lines = text.splitlines(keepends=True)
		# SharePoint's "CSV with schema" export puts one schema line above the header.
		if lines and lines[0].lstrip('"').startswith("ListSchema"):
			lines = lines[1:]
		rows = list(csv.reader(io.StringIO("".join(lines))))
	elif filename.lower().endswith(".xlsx"):
		from openpyxl import load_workbook

		sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
		rows = [list(r) for r in sheet.iter_rows(values_only=True)]
	else:
		frappe.throw(_("{0}: use an .xlsx or .csv file").format(filename))
	rows = [r for r in rows if any(clean(c) for c in r)]
	if len(rows) < 2:
		frappe.throw(_("{0} has no data rows").format(filename))
	if len(rows) > MAX_ROWS:
		frappe.throw(_("{0} has more than {1} rows").format(filename, MAX_ROWS))
	header = [re.sub(r"[^a-z0-9]", "", clean(h).lower()) for h in rows[0]]
	return [dict(zip(header, r, strict=False)) | {"_row": i} for i, r in enumerate(rows[1:], 2)]


class Migration:
	def __init__(
		self, inventory: list[dict], allocations: list[dict], date_format="DD/MM/YYYY", not_owned=""
	):
		self.date_format = FORMATS[date_format]
		self.not_owned = [x.strip().upper() for x in re.split(r"[,\n]", not_owned or "") if x.strip()]
		self.errors, self.warnings = [], []
		self.assets, self.rows = {}, []
		self.new_manufacturers = {}
		self.load_reference_data()
		self.read_inventory(inventory)
		self.read_allocations(allocations)
		self.cross_check()

	def error(self, where, message):
		self.errors.append((where, message))

	def warn(self, where, message):
		self.warnings.append((where, message))

	def load_reference_data(self):
		self.types = {t.name.lower(): t for t in frappe.get_all("IT Asset Type", fields=["*"])}
		self.manufacturers = {m.lower(): m for m in frappe.get_all("IT Asset Manufacturer", pluck="name")}
		self.by_email, self.by_name = {}, {}
		for h in frappe.get_all(
			"IT Asset Holder", fields=["name", "full_name", "work_email", "user", "status"]
		):
			for email in {clean(h.work_email).lower(), clean(h.user).lower()} - {""}:
				self.by_email.setdefault(email, []).append(h)
			self.by_name.setdefault(clean(h.full_name).lower(), []).append(h)

	def columns(self, rows, mapping, required, label) -> list[dict]:
		missing = [r for r in required if not any(mapping.get(h) == r for h in rows[0])]
		if missing:
			frappe.throw(_("{0}: these columns were not found: {1}").format(label, ", ".join(missing)))
		return [{mapping[h]: v for h, v in r.items() if h in mapping} | {"_row": r["_row"]} for r in rows]

	def to_date(self, value, where, label):
		if isinstance(value, datetime):
			return value.date()
		if isinstance(value, date):
			return value
		text = clean(value)
		if not text:
			return None
		text = re.split(r"[ T]", text)[0]
		# An ISO date is unambiguous, so accept it whatever format was chosen.
		for fmt in ("%Y-%m-%d", self.date_format):
			try:
				return datetime.strptime(text, fmt).date()
			except ValueError:
				continue
		self.error(where, _("{0}: cannot read the date {1}").format(label, text))
		return None

	# ------------------------------------------------------------ inventory

	def read_inventory(self, rows):
		rows = self.columns(
			rows, INVENTORY, ("asset_tag", "status", "asset_type", "manufacturer"), _("Inventory")
		)
		seen = {"serial_number": {}, "service_tag": {}, "mac_address": {}}
		for r in rows:
			tag = clean(r["asset_tag"]).upper()
			where = tag or _("Inventory row {0}").format(r["_row"])
			if not tag:
				self.error(where, _("Asset Tag is empty"))
				continue
			if tag in self.assets:
				self.error(where, _("Asset Tag appears twice"))
				continue
			a = {
				f: clean(r.get(f)) or None
				for f in ("model", "color", "serial_number", "service_tag", "order_number", "mac_address")
			}
			for f in ("specifications", "condition_notes"):
				a[f] = str(r.get(f) or "").strip() or None
			a["asset_tag"] = tag
			a["status"] = STATUS.get(clean(r["status"]).lower())
			if not a["status"]:
				self.error(where, _("Unknown Status: {0}").format(clean(r["status"]) or _("empty")))
			type_name = clean(r["asset_type"]) or clean(r.get("asset_type_fallback"))
			kind = self.types.get(type_name.lower())
			if kind:
				a["asset_type"] = kind.name
			else:
				self.error(
					where,
					_("Unknown Asset Type: {0}. Add it under IT Asset Type first.").format(
						type_name or _("empty")
					),
				)
			maker = clean(r["manufacturer"])
			if maker:
				a["manufacturer"] = self.manufacturers.get(
					maker.lower()
				) or self.new_manufacturers.setdefault(maker.lower(), maker)
			else:
				self.error(where, _("Manufacturer is empty"))
			a["purchase_date"] = self.to_date(r.get("purchase_date"), where, _("Purchase Date"))
			a["warranty_end_date"] = self.to_date(r.get("warranty_end_date"), where, _("Due Date"))
			if a["purchase_date"] and a["purchase_date"] > getdate(today()):
				self.error(where, _("Purchase Date is in the future. Check the date format."))
			if a["purchase_date"] and a["warranty_end_date"] and a["warranty_end_date"] < a["purchase_date"]:
				self.error(where, _("Due Date (warranty end) is before Purchase Date"))
			a["purchase_price"] = self.to_price(r.get("purchase_price"), where)
			a["owned_by_oda"] = int(not any(tag == x or tag.endswith("/" + x) for x in self.not_owned))
			self.check_identifiers(a, where, seen)
			self.assets[tag] = a

	def to_price(self, value, where):
		if isinstance(value, int | float):
			price = flt(value)
		else:
			text = re.sub(r"(?i)[₹,\s]|rs\.?|inr", "", clean(value))
			try:
				price = float(text) if text else 0
			except ValueError:
				self.error(where, _("Cannot read the price {0}").format(clean(value)))
				return None
		if price < 0:
			self.error(where, _("Purchase Price is negative"))
		if not price and clean(value):
			self.warn(where, _("Price 0 was treated as unknown"))
		return price or None

	def check_identifiers(self, a, where, seen):
		mac = a["mac_address"]
		if mac:
			digits = re.sub(r"[^0-9A-Fa-f]", "", mac)
			if len(digits) != 12 or re.search(r"[^0-9A-Fa-f:.\-\s]", mac):
				self.warn(
					where,
					_("MAC address {0} is not valid. It is kept in Condition Notes instead.").format(mac),
				)
				a["condition_notes"] = f"{a['condition_notes'] or ''}\nMAC in SharePoint: {mac}".strip()
				a["mac_address"] = None
			else:
				a["mac_address"] = ":".join(digits[i : i + 2] for i in range(0, 12, 2)).upper()
		for f, known in seen.items():
			if not a.get(f):
				continue
			a[f] = a[f].upper()
			key = (a[f], a.get("manufacturer") if f == "serial_number" else "")
			if key in known:
				self.error(
					where, _("{0} {1} is also on {2}").format(f.replace("_", " ").title(), a[f], known[key])
				)
			known[key] = a["asset_tag"]

	# ------------------------------------------------------------ allocations

	def read_allocations(self, rows):
		rows = self.columns(
			rows,
			ALLOCATIONS,
			("legacy_id", "asset_tag", "owner", "assignment_status", "allocation_date"),
			_("Allocations"),
		)
		seen = set()
		for r in rows:
			legacy_id = clean(r["legacy_id"])
			# A person or lookup exported raw looks like "Name;#12".
			tag = clean(r["asset_tag"]).split(";#")[0].upper()
			where = _("Allocation {0} ({1})").format(legacy_id or _("row {0}").format(r["_row"]), tag or "?")
			if not legacy_id or legacy_id in seen:
				self.error(where, _("ID is empty or appears twice"))
				continue
			seen.add(legacy_id)
			if tag not in self.assets:
				self.error(where, _("Asset Tag is not in the inventory file"))
				continue
			status = ASSIGNMENT.get(clean(r["assignment_status"]).lower())
			if not status:
				self.error(
					where,
					_("Unknown Assignment Status: {0}").format(clean(r["assignment_status"]) or _("empty")),
				)
				continue
			row = {
				"legacy_id": legacy_id,
				"asset": tag,
				"assignment_status": status,
				"allocation_date": self.to_date(r["allocation_date"], where, _("Date of Allocation")),
				"return_date": self.to_date(r.get("return_date"), where, _("Return Date")),
				"where": where,
			}
			self.resolve_owner(row, clean(r["owner"]).split(";#")[0], clean(r.get("owner_email")).lower())
			self.check_allocation_dates(row)
			self.rows.append(row)

	def resolve_owner(self, row, owner, email):
		if "@" in owner and not email:
			email = owner.lower()
		row["legacy_owner"] = f"{owner} <{email}>" if email and email != owner.lower() else owner
		matches = self.by_email.get(email) if email else None
		if not matches and owner:
			matches = self.by_name.get(owner.lower())
			if matches and email:
				self.warn(
					row["where"],
					_("{0} was matched by name, because no holder has the email {1}").format(owner, email),
				)
		status = row["assignment_status"]
		if matches and len(matches) == 1:
			row["holder"], row["holder_name"] = matches[0].name, matches[0].full_name
			row["holder_email"] = matches[0].work_email
			if status == ACTIVE and matches[0].status != "Active":
				self.warn(
					row["where"],
					_("{0} still holds this asset, but the holder record is {1}").format(
						owner, matches[0].status
					),
				)
			return
		problem = (
			_("{0} matches {1} holders. Add a Current Owner Email column.").format(owner, len(matches))
			if matches
			else _("No holder found for {0}").format(row["legacy_owner"] or _("an empty owner"))
		)
		row["holder_name"] = owner or None
		if status == ACTIVE:
			self.error(row["where"], problem)
		else:
			self.warn(row["where"], _("{0}. The name is kept as text.").format(problem))

	def check_allocation_dates(self, row):
		start, end = row["allocation_date"], row["return_date"]
		if not start:
			self.error(row["where"], _("Date of Allocation is empty"))
		elif start > getdate(today()):
			self.error(row["where"], _("Date of Allocation is in the future. Check the date format."))
		if start and end and end < start:
			self.error(row["where"], _("Return Date is before Date of Allocation"))
		if row["assignment_status"] == ARCHIVED and not end:
			self.warn(row["where"], _("Archived without a Return Date"))
		if row["assignment_status"] in OPEN_ALLOCATION and end:
			self.error(row["where"], _("{0}, but it has a Return Date").format(row["assignment_status"]))

	# ------------------------------------------------------------ both lists together

	def cross_check(self):
		open_rows = {}
		for r in self.rows:
			if r["assignment_status"] in OPEN_ALLOCATION:
				open_rows.setdefault(r["asset"], []).append(r)
		for tag, a in self.assets.items():
			rows = open_rows.get(tag, [])
			if len(rows) > 1:
				ids = ", ".join(r["legacy_id"] for r in rows)
				self.error(
					tag,
					_("More than one open allocation (IDs {0}). Close all but one in SharePoint.").format(
						ids
					),
				)
				continue
			state = rows[0]["assignment_status"] if rows else None
			status = a["status"]
			a["open_row"] = rows[0] if rows else None
			if status == IN_USE and state != ACTIVE:
				self.error(tag, _("In use, but it has no Active allocation"))
			elif state == ACTIVE and status and status not in (IN_USE, IN_REPAIR):
				self.error(tag, _("{0}, but allocation {1} is Active").format(status, rows[0]["legacy_id"]))
			elif state == RESERVED and status and status != RESERVED:
				self.error(tag, _("{0}, but allocation {1} is Reserved").format(status, rows[0]["legacy_id"]))
			elif status == RESERVED and not state:
				self.warn(tag, _("Reserved without a Reserved allocation row"))

	def figures(self) -> list[tuple]:
		owned = [a for a in self.assets.values() if a["owned_by_oda"]]
		in_service = [a for a in owned if a["status"] in IN_SERVICE]
		in_use = sum(a["status"] == IN_USE for a in in_service)
		issuable = len(in_service) - sum(a["status"] == RESERVED for a in in_service)
		return [
			(_("Rows in the inventory file"), len(self.assets)),
			(_("ODA assets"), len(owned)),
			(_("In service"), len(in_service)),
			(_("In use"), in_use),
			(_("Active allocations"), sum(r["assignment_status"] == ACTIVE for r in self.rows)),
			(_("All allocation rows"), len(self.rows)),
			(_("Utilization"), f"{100 * in_use / issuable:.1f}%" if issuable else "-"),
			(
				_("Inventory value"),
				frappe.utils.fmt_money(sum(a["purchase_price"] or 0 for a in owned), 0, "INR"),
			),
		]

	def html(self) -> str:
		def table(title, rows):
			body = "".join(
				f"<tr><td>{escape_html(str(a))}</td><td>{escape_html(str(b))}</td></tr>" for a, b in rows
			)
			return f"<h4>{escape_html(title)}</h4><table class='table table-bordered'><tbody>{body}</tbody></table>"

		out = table(_("What will be imported"), self.figures())
		if self.new_manufacturers:
			out += table(
				_("New manufacturers"), [(m, _("will be created")) for m in self.new_manufacturers.values()]
			)
		if self.errors:
			out += table(
				_("Errors: fix these in SharePoint and export again ({0})").format(len(self.errors)),
				self.errors,
			)
		if self.warnings:
			out += table(
				_("Warnings: these do not stop the import ({0})").format(len(self.warnings)), self.warnings
			)
		return out

	# ------------------------------------------------------------ write

	def run(self) -> dict:
		if self.errors:
			frappe.throw(_("The dry run found errors. Nothing was imported."))
		result = {"assets": 0, "allocations": 0, "skipped": 0}
		for name in self.new_manufacturers.values():
			frappe.get_doc({"doctype": "IT Asset Manufacturer", "manufacturer_name": name}).insert(
				ignore_permissions=True
			)
		self.learn_prefixes()
		created = set()
		for tag, a in self.assets.items():
			if frappe.db.exists("IT Asset", tag):
				result["skipped"] += 1
				continue
			doc = frappe.get_doc(
				{"doctype": "IT Asset", "is_migrated": 1, **{k: v for k, v in a.items() if k != "open_row"}}
			)
			if a["open_row"]:
				doc.custodian = a["open_row"].get("holder")
				doc.custodian_name = a["open_row"]["holder_name"]
			doc.flags.migration = True
			doc.insert(ignore_permissions=True)
			created.add(tag)
			result["assets"] += 1
		for r in sorted(self.rows, key=lambda r: (r["allocation_date"], cint(r["legacy_id"]))):
			# An asset that already lives in the register keeps its own history. Do not mix old rows into it.
			if r["asset"] not in created:
				result["skipped"] += 1
				continue
			doc = frappe.get_doc(
				{
					"doctype": "IT Asset Allocation",
					"is_migrated": 1,
					**{k: v for k, v in r.items() if k != "where"},
				}
			)
			doc.holder_email = r.get("holder_email")
			doc.flags.migration = True
			doc.insert(ignore_permissions=True)
			if doc.assignment_status in OPEN_ALLOCATION:
				frappe.db.set_value(
					"IT Asset", doc.asset, "current_allocation", doc.name, update_modified=False
				)
			result["allocations"] += 1
		self.sync_series()
		return result

	def learn_prefixes(self):
		"""Take the tag prefix of a type from its existing tags, when they all agree."""
		found = {}
		for a in self.assets.values():
			if m := re.search(r"/([A-Z]+)-\d+$", a["asset_tag"]):
				found.setdefault(a["asset_type"], set()).add(m.group(1))
		for kind, prefixes in found.items():
			if len(prefixes) == 1 and not frappe.db.get_value("IT Asset Type", kind, "tag_prefix"):
				doc = frappe.get_doc("IT Asset Type", kind)
				doc.tag_prefix = prefixes.pop()
				doc.save(ignore_permissions=True)

	def sync_series(self):
		"""Continue numbering after the highest migrated tag."""
		highest = {}
		for tag in self.assets:
			if m := re.match(r"^(.*-)(\d+)$", tag):
				highest[m.group(1)] = max(highest.get(m.group(1), 0), int(m.group(2)))
		for series, number in highest.items():
			current = frappe.db.sql("select current from `tabSeries` where name = %s for update", series)
			if not current:
				frappe.db.sql("insert into `tabSeries` (name, current) values (%s, %s)", (series, number))
			elif cint(current[0][0]) < number:
				frappe.db.sql("update `tabSeries` set current = %s where name = %s", (number, series))


def files_hash(*contents: bytes) -> str:
	h = hashlib.sha256()
	for c in contents:
		h.update(hashlib.sha256(c).digest())
	return h.hexdigest()
