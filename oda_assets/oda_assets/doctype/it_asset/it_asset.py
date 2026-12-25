import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_years, cint, getdate, today

from oda_assets.constants import AVAILABLE, OUT_OF_SERVICE
from oda_assets.events import log_event
from oda_assets.tags import continue_after, next_tag, peek_tag, split_tag

# Written by lifecycle.py only.
CONTROLLED = (
	"status",
	"custodian",
	"custodian_name",
	"current_allocation",
	"wipe_pending",
	"last_wiped_on",
	"last_wipe_method",
	"last_verified_on",
	"last_verified_by",
	"retired_on",
	"retirement_reason",
	"disposed_on",
	"disposal_method",
	"sanitisation_method",
	"sanitisation_evidence",
	"is_migrated",
	"event_count",
	"last_event_hash",
)
COMPUTED = ("issuable", "has_data_gaps", "data_gaps", "end_of_life_date", "baseline_checked_on")
BASELINE = (
	"operating_system",
	"disk_encrypted",
	"malware_protection",
	"device_managed",
	"screen_lock",
	"last_patched_on",
)
# Fields that only some types use, and the option on the asset type that turns them on.
TYPE_FIELDS = {
	"serial_number": "supports_serial_number",
	"service_tag": "supports_service_tag",
	"mac_address": "supports_mac_address",
	"warranty_end_date": "supports_warranty",
	"specifications": "supports_specifications",
	"classification": "stores_data",
	"wipe_pending": "stores_data",
	"last_wiped_on": "stores_data",
	"last_wipe_method": "stores_data",
	"hostname": "is_endpoint",
	**dict.fromkeys(BASELINE, "is_endpoint"),
	"baseline_checked_on": "is_endpoint",
}
TRIMMED = (
	"asset_tag",
	"model",
	"color",
	"serial_number",
	"service_tag",
	"mac_address",
	"order_number",
	"hostname",
	"location",
)


class ITAsset(Document):
	def autoname(self):
		"""An existing tag is taken as it is. Without one, the chosen series gives the next number."""
		tag = " ".join((self.asset_tag or "").split()).upper()
		if tag:
			series = (split_tag(tag) or [None])[0]
			known = {row.series for row in self.type_doc().tag_series}
			self.tag_series = series if series in known else None
			if frappe.flags.in_import:
				continue_after([tag])
		else:
			tag = self.next_tag()
		self.asset_tag = self.name = tag

	def next_tag(self) -> str:
		rows = self.type_doc().tag_series
		if not rows:
			frappe.throw(
				_("Add a tag series to the asset type {0}, or type the asset tag").format(self.asset_type)
			)
		chosen = (self.tag_series or rows[0].series).strip().upper()
		row = next((r for r in rows if r.series == chosen), None)
		if not row:
			frappe.throw(_("{0} is not a tag series of {1}").format(self.tag_series, self.asset_type))
		self.tag_series = row.series
		return next_tag(row.series, row.digits)

	def type_doc(self):
		return frappe.get_cached_doc("IT Asset Type", self.asset_type)

	def is_endpoint(self) -> bool:
		return bool(self.type_doc().is_endpoint)

	def stores_data(self) -> bool:
		return bool(self.type_doc().stores_data)

	def needs_wipe(self) -> bool:
		return self.stores_data() and bool(
			cint(frappe.db.get_single_value("IT Asset Settings", "require_wipe_before_reissue"))
		)

	def before_insert(self):
		if not self.flags.migration:
			for f in CONTROLLED:
				self.set(f, None)
			self.status = AVAILABLE
		if not self.accountable_owner:
			self.accountable_owner = frappe.db.get_single_value(
				"IT Asset Settings", "default_accountable_owner"
			)

	def validate(self):
		self.protect_controlled_fields()
		self.normalise()
		self.check_duplicates()
		self.check_dates()
		self.check_type_fields()
		self.check_required()
		self.compute()

	def protect_controlled_fields(self):
		if self.is_new() or self.flags.via_lifecycle:
			return
		before = self.get_doc_before_save()
		self.tag_series = before.tag_series
		for f in CONTROLLED:
			if cint(self.meta.get_field(f).fieldtype in ("Check", "Int")):
				changed = cint(self.get(f)) != cint(before.get(f))
			else:
				changed = str(self.get(f) or "") != str(before.get(f) or "")
			if changed:
				if f in ("event_count", "last_event_hash"):
					self.set(f, before.get(f))  # moves on its own whenever an event is written
				else:
					frappe.throw(
						_("{0} is set by the lifecycle actions and cannot be edited").format(
							_(self.meta.get_label(f))
						)
					)
		if before.status == "Disposed":
			frappe.throw(_("A disposed asset is a closed record and cannot be edited"))

	def normalise(self):
		for f in TRIMMED:
			if self.get(f):
				self.set(f, " ".join(str(self.get(f)).split()))
		for f in ("serial_number", "service_tag"):
			if self.get(f):
				self.set(f, self.get(f).upper())
		if self.mac_address:
			digits = re.sub(r"[^0-9A-Fa-f]", "", self.mac_address).upper()
			if len(digits) != 12 or re.search(r"[^0-9A-Fa-f:.\-\s]", self.mac_address):
				frappe.throw(
					_("{0}: {1} is not a valid MAC address").format(self.asset_tag, self.mac_address)
				)
			self.mac_address = ":".join(digits[i : i + 2] for i in range(0, 12, 2))

	def check_duplicates(self):
		for f in ("serial_number", "service_tag", "mac_address"):
			if not self.get(f):
				continue
			filters = {f: self.get(f), "name": ("!=", self.name)}
			if f == "serial_number":
				filters["manufacturer"] = self.manufacturer
			other = frappe.db.get_value("IT Asset", filters, "name")
			if other:
				frappe.throw(
					_("{0}: {1} {2} is already on {3}").format(
						self.name, _(self.meta.get_label(f)), self.get(f), other
					),
					frappe.DuplicateEntryError,
				)

	def check_dates(self):
		if self.purchase_date and getdate(self.purchase_date) > getdate(today()):
			frappe.throw(_("{0}: Purchase Date cannot be in the future").format(self.asset_tag))
		if (
			self.purchase_date
			and self.warranty_end_date
			and getdate(self.warranty_end_date) < getdate(self.purchase_date)
		):
			frappe.throw(_("{0}: Warranty End Date is before Purchase Date").format(self.asset_tag))
		if self.last_patched_on and getdate(self.last_patched_on) > getdate(today()):
			frappe.throw(_("{0}: Last Patched On cannot be in the future").format(self.asset_tag))

	def unused_fields(self) -> list[str]:
		"""Fields that make no sense for this type, such as the MAC address of a mouse."""
		t = self.type_doc()
		unused = [f for f, option in TYPE_FIELDS.items() if not t.get(option)]
		return [*unused, "location"] if t.issuable else unused

	def check_type_fields(self):
		"""Nobody can add a value that the type does not use. Values from an import or an old type may stay."""
		if self.flags.migration or self.flags.via_lifecycle:
			return
		before = self.get_doc_before_save()
		wrong = [
			f
			for f in self.unused_fields()
			if f not in CONTROLLED + COMPUTED
			and self.get(f) not in (None, "", "Unknown")
			and str(self.get(f)) != str((before and before.get(f)) or "")
		]
		if wrong:
			frappe.throw(
				_("Not used for {0}: {1}").format(
					self.asset_type, ", ".join(_(self.meta.get_label(f)) for f in wrong)
				)
			)

	def uses_service_tag(self) -> bool:
		return bool(
			self.type_doc().supports_service_tag
			and self.manufacturer
			and frappe.get_cached_value("IT Asset Manufacturer", self.manufacturer, "uses_service_tag")
		)

	def needed_fields(self) -> list[str]:
		"""Which facts this type and manufacturer must have. Client-owned devices only need an identity."""
		t = self.type_doc()
		needed = ["manufacturer", "model"] if t.requires_details else []
		if self.uses_service_tag():
			needed.append("service_tag")
		elif t.requires_serial_number:
			needed.append("serial_number")
		if t.requires_mac_address:
			needed.append("mac_address")
		if self.owned_by_oda:
			if t.requires_details:
				needed.append("purchase_date")
			if t.requires_warranty:
				needed.append("warranty_end_date")
		return needed

	def missing_fields(self) -> list[str]:
		return [f for f in self.needed_fields() if not self.get(f)]

	def check_required(self):
		missing = self.missing_fields()
		if not missing or self.flags.migration or self.flags.via_lifecycle:
			return
		if self.is_migrated:
			# Old gaps may stay until someone fills them, but a known value may not be removed.
			before = self.get_doc_before_save()
			missing = [f for f in missing if before and before.get(f)]
		if missing:
			frappe.throw(
				_("Required for {0} {1}: {2}").format(
					self.manufacturer or "",
					self.asset_type,
					", ".join(_(self.meta.get_label(f)) for f in missing),
				),
				frappe.MandatoryError,
			)

	def compute(self):
		t = self.type_doc()
		self.issuable = t.issuable
		years = cint(t.useful_life_years)
		if not years and t.requires_details:
			years = cint(frappe.db.get_single_value("IT Asset Settings", "useful_life_years")) or 4
		self.end_of_life_date = (
			add_years(getdate(self.purchase_date), years) if self.purchase_date and years else None
		)
		gaps = [self.meta.get_label(f) for f in self.missing_fields()]
		if not self.purchase_price:
			self.purchase_price = None
			if self.owned_by_oda and t.requires_details:
				gaps.append("Purchase Price")
		self.data_gaps = ", ".join(gaps)
		self.has_data_gaps = int(bool(gaps))
		before = self.get_doc_before_save()
		if self.is_endpoint() and not self.flags.migration and not self.flags.via_lifecycle:
			default = {f: "Unknown" for f in BASELINE if self.meta.get_field(f).fieldtype == "Select"}
			if any(
				str(self.get(f) or default.get(f, ""))
				!= str((before and before.get(f)) or default.get(f, ""))
				for f in BASELINE
			):
				self.baseline_checked_on = today()

	def after_insert(self):
		log_event(
			self.name,
			"Migrated" if self.flags.migration else "Registered",
			None,
			self.status,
			self.current_allocation,
			self.custodian,
		)

	def on_update(self):
		before = self.get_doc_before_save()
		if not before or self.flags.via_lifecycle:
			return
		changes = {}
		for df in self.meta.fields:
			f = df.fieldname
			if df.fieldtype in frappe.model.no_value_fields or f in CONTROLLED or f in COMPUTED:
				continue
			old, new = before.get(f), self.get(f)
			if df.fieldtype in ("Currency", "Check", "Int"):
				old, new = frappe.utils.flt(old), frappe.utils.flt(new)
			if str(old or "") != str(new or ""):
				changes[f] = [str(old or ""), str(new or "")]
		if changes:
			log_event(self.name, "Details changed", self.status, self.status, changes=changes)

	def on_trash(self):
		if frappe.db.exists("IT Asset Allocation", {"asset": self.name}) or self.status in OUT_OF_SERVICE:
			frappe.throw(_("{0} has a history and cannot be deleted. Retire it instead.").format(self.name))
		log_event(
			self.name,
			"Deleted",
			self.status,
			None,
			asset_type=self.asset_type,
			model=self.model,
			serial_number=self.serial_number or self.service_tag,
		)

	def before_rename(self, *args, **kwargs):
		frappe.throw(_("Asset tags cannot be renamed"))


@frappe.whitelist()
def get_form_rules(
	asset_type: str | None = None, manufacturer: str | None = None, owned_by_oda: int | str = 1
) -> dict:
	"""What the form shows for this type. The same rules are enforced when the asset is saved."""
	frappe.has_permission("IT Asset", "read", throw=True)
	rules = {
		"fields": [*TYPE_FIELDS, "location", "manufacturer", "model", "purchase_date"],
		"unused": [*TYPE_FIELDS, "location"],
	}
	if not asset_type or not frappe.db.exists("IT Asset Type", asset_type):
		return {**rules, "required": [], "series": []}
	doc = frappe.new_doc("IT Asset")
	doc.update({"asset_type": asset_type, "manufacturer": manufacturer, "owned_by_oda": cint(owned_by_oda)})
	rules["unused"] = doc.unused_fields()
	if not doc.uses_service_tag():
		rules["unused"].append("service_tag")
	rules["required"] = doc.needed_fields()
	if not manufacturer and doc.type_doc().supports_service_tag:
		# The manufacturer decides which of the two is needed.
		rules["required"] = [f for f in rules["required"] if f != "serial_number"]
	rules["series"] = []
	if frappe.has_permission("IT Asset", "create"):
		rules["series"] = [
			{"series": r.series, "next": peek_tag(r.series, r.digits)} for r in doc.type_doc().tag_series
		]
	return rules
