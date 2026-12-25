import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, today

from oda_assets.alerts import queue_issue_alert
from oda_assets.constants import ACTIVE, ARCHIVED, AVAILABLE, IN_USE, OPEN_ALLOCATION, RESERVED
from oda_assets.lifecycle import close_allocation, is_held_by, open_allocation, set_status

# The only things a person may still change on an open row.
EDITABLE_WHILE_OPEN = {"expected_return_date", "accessories", "remarks"}
# Written straight to the database by the alerts, so a form that was open meanwhile holds an old value.
SYSTEM_FIELDS = ("last_alert_on",)


class ITAssetAllocation(Document):
	reservation = None  # the reserved row that this issue replaces

	def onload(self):
		self.set_onload(
			"can_acknowledge",
			self.assignment_status == ACTIVE
			and not self.acknowledged
			and is_held_by(self, frappe.session.user),
		)

	def before_insert(self):
		if self.flags.migration:
			return
		self.asset_doc = frappe.get_doc("IT Asset", self.asset, for_update=True)
		self.assignment_status = RESERVED if self.flags.reserve else ACTIVE
		self.update(
			{
				"return_date": None,
				"return_condition": None,
				"returned_to": None,
				"acknowledged": 0,
				"acknowledged_on": None,
				"last_alert_on": None,
				"is_migrated": 0,
				"legacy_id": None,
				"legacy_owner": None,
				"issued_by": frappe.session.user,
			}
		)
		self.check_can_issue()

	def check_can_issue(self):
		asset = self.asset_doc
		if not asset.type_doc().issuable:
			frappe.throw(_("{0} is fixed equipment and is not issued to people").format(asset.asset_type))
		if self.assignment_status == ACTIVE and not self.holder:
			frappe.throw(_("Choose the person who receives the asset"), frappe.MandatoryError)
		if self.holder:
			holder = frappe.db.get_value(
				"IT Asset Holder", self.holder, ["full_name", "status"], as_dict=True
			)
			if not holder or holder.status != "Active":
				frappe.throw(
					_("{0} is not an active holder").format(holder.full_name if holder else self.holder)
				)
		if asset.status == RESERVED and self.assignment_status == ACTIVE:
			self.reservation = self.check_reservation()
		elif asset.status != AVAILABLE:
			frappe.throw(
				_("{0} is {1}. Only an available asset can be issued.").format(asset.name, _(asset.status))
			)
		if self.assignment_status == ACTIVE and asset.wipe_pending:
			frappe.throw(
				_("{0} still holds the previous owner's data. Record the wipe first.").format(asset.name)
			)
		if getdate(self.allocation_date) > getdate(today()):
			frappe.throw(_("Date of Allocation cannot be in the future"))
		last_return = frappe.db.get_value(
			"IT Asset Allocation",
			{"asset": self.asset, "return_date": ("is", "set")},
			"return_date",
			order_by="return_date desc",
		)
		if last_return and getdate(self.allocation_date) < getdate(last_return):
			frappe.throw(
				_("{0} was only returned on {1}").format(self.asset, frappe.format(last_return, "Date"))
			)

	def check_reservation(self):
		"""A reserved asset can go straight to the person it is held for, and to nobody else."""
		row = open_allocation(self.asset)
		if not row or not row.holder:
			frappe.throw(
				_("{0} is reserved, but not for a named person. Release the reservation first.").format(
					self.asset
				)
			)
		if row.holder != self.holder:
			frappe.throw(
				_("{0} is reserved for {1}. Release the reservation first.").format(
					self.asset, row.holder_name
				)
			)
		if getdate(self.allocation_date) < getdate(row.allocation_date):
			frappe.throw(
				_("{0} was only reserved on {1}").format(
					self.asset, frappe.format(row.allocation_date, "Date")
				)
			)
		return row

	def before_save(self):
		if self.is_new() and self.reservation:
			# Close it first, because the unique index allows one open row for each asset.
			close_allocation(self.reservation, ARCHIVED, getdate(self.allocation_date))

	def validate(self):
		if not self.is_new():
			self.protect_history()
		if self.is_new():
			self.fill_snapshot()
		if self.expected_return_date and getdate(self.expected_return_date) < getdate(self.allocation_date):
			frappe.throw(_("Expected Return Date is before Date of Allocation"))
		if self.return_date and getdate(self.return_date) < getdate(self.allocation_date):
			frappe.throw(_("Return Date is before Date of Allocation"))
		self.open_key = self.asset if self.assignment_status in OPEN_ALLOCATION else None

	def protect_history(self):
		if self.flags.via_lifecycle:
			return
		before = self.get_doc_before_save()
		for f in SYSTEM_FIELDS:
			self.set(f, before.get(f))
		for df in self.meta.fields:
			f = df.fieldname
			if df.fieldtype in frappe.model.no_value_fields:
				continue
			if df.fieldtype == "Check":
				same = cint(self.get(f)) == cint(before.get(f))
			else:
				same = str(self.get(f) or "") == str(before.get(f) or "")
			if same:
				continue
			if before.assignment_status not in OPEN_ALLOCATION:
				frappe.throw(_("A closed allocation is history and cannot be edited"))
			if f not in EDITABLE_WHILE_OPEN:
				frappe.throw(_("{0} cannot be edited. Use Return on the asset.").format(_(df.label)))

	def fill_snapshot(self):
		"""Copy the names, so the history still reads correctly after the asset or person changes."""
		asset = getattr(self, "asset_doc", None) or frappe.get_doc("IT Asset", self.asset)
		self.asset_type, self.manufacturer, self.model = asset.asset_type, asset.manufacturer, asset.model
		self.serial_number = asset.service_tag or asset.serial_number
		if self.holder:
			self.holder_name, self.holder_email = frappe.db.get_value(
				"IT Asset Holder", self.holder, ["full_name", "work_email"]
			)

	def after_insert(self):
		if self.flags.migration:
			return
		reserved = self.assignment_status == RESERVED
		set_status(
			self.asset_doc,
			RESERVED if reserved else IN_USE,
			"Reserved" if reserved else "Issued",
			self.name,
			self.holder,
			{
				"custodian": self.holder,
				"custodian_name": self.holder_name,
				"current_allocation": self.name,
			},
			allocation_date=self.allocation_date,
			accessories=self.accessories,
			condition=self.issue_condition,
			remarks=self.remarks,
			reservation=self.reservation and self.reservation.name,
		)
		if not reserved:
			queue_issue_alert(self.name)

	def on_trash(self):
		frappe.throw(_("Allocations are the asset's history and cannot be deleted"))


@frappe.whitelist()
def get_terms() -> str:
	return frappe.db.get_single_value("IT Asset Settings", "acceptable_use_terms") or ""
