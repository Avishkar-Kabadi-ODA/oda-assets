"""Every status change goes through here, so an asset and its allocation can never disagree."""

import frappe
from frappe import _
from frappe.utils import getdate, today

from oda_assets.constants import (
	ACTIVE,
	ARCHIVED,
	AVAILABLE,
	DISPOSED,
	IN_REPAIR,
	IN_USE,
	LOST,
	MANAGER,
	OPEN_ALLOCATION,
	RESERVED,
	RETIRED,
	TECHNICIAN,
	TRANSITIONS,
	WIPE_METHODS,
)
from oda_assets.events import log_event


def _asset(name: str):
	"""Load the asset with a row lock, after checking that the user may change it."""
	doc = frappe.get_doc("IT Asset", name, for_update=True)
	doc.check_permission("write")
	return doc


def _past_date(value, label: str, not_before=None):
	value = getdate(value or today())
	if value > getdate(today()):
		frappe.throw(_("{0} cannot be in the future").format(label))
	if not_before and value < getdate(not_before):
		frappe.throw(_("{0} cannot be before {1}").format(label, frappe.format(not_before, "Date")))
	return value


def _need(value, message: str) -> str:
	value = (value or "").strip()
	if not value:
		frappe.throw(message)
	return value


def set_status(
	asset, new_status: str, event: str, allocation=None, holder=None, values: dict | None = None, **details
):
	old = asset.status
	if new_status != old and new_status not in TRANSITIONS[old]:
		frappe.throw(_("{0} is {1}, so it cannot become {2}").format(asset.name, _(old), _(new_status)))
	asset.update(values or {})
	asset.status = new_status
	asset.flags.via_lifecycle = True
	asset.save(ignore_permissions=True)
	log_event(asset.name, event, old, new_status, allocation, holder, **details)


def open_allocation(asset: str):
	name = frappe.db.get_value(
		"IT Asset Allocation", {"asset": asset, "assignment_status": ("in", OPEN_ALLOCATION)}, "name"
	)
	return frappe.get_doc("IT Asset Allocation", name, for_update=True) if name else None


def close_allocation(allocation, status: str, return_date=None, condition: str | None = None):
	allocation.update(
		{
			"assignment_status": status,
			"return_date": return_date,
			"return_condition": condition,
			"returned_to": frappe.session.user,
		}
	)
	allocation.flags.via_lifecycle = True
	allocation.save(ignore_permissions=True)


CLEAR_CUSTODY = {"custodian": None, "custodian_name": None, "current_allocation": None}


# ---------------------------------------------------------------- issue and return


@frappe.whitelist(methods=["POST"])
def issue_asset(
	asset: str,
	holder: str,
	allocation_date: str | None = None,
	expected_return_date: str | None = None,
	accessories: str | None = None,
	issue_condition: str | None = None,
	remarks: str | None = None,
) -> str:
	frappe.only_for((MANAGER, TECHNICIAN))
	doc = frappe.get_doc(
		{
			"doctype": "IT Asset Allocation",
			"asset": asset,
			"holder": holder,
			"allocation_date": allocation_date or today(),
			"expected_return_date": expected_return_date,
			"accessories": accessories,
			"issue_condition": issue_condition,
			"remarks": remarks,
		}
	)
	return doc.insert().name


@frappe.whitelist(methods=["POST"])
def return_asset(asset: str, return_date: str | None = None, condition: str | None = None) -> None:
	doc = _asset(asset)
	allocation = open_allocation(asset)
	if not allocation or allocation.assignment_status != ACTIVE:
		frappe.throw(_("{0} is not issued to anyone").format(asset))
	return_date = _past_date(return_date, _("Return Date"), allocation.allocation_date)
	close_allocation(allocation, ARCHIVED, return_date, condition)
	values = dict(CLEAR_CUSTODY)
	if condition:
		values["condition_notes"] = condition
	if doc.needs_wipe():
		values["wipe_pending"] = 1
	# An asset returned while it is at the repair shop stays in repair.
	set_status(
		doc,
		IN_REPAIR if doc.status == IN_REPAIR else AVAILABLE,
		"Returned",
		allocation.name,
		allocation.holder,
		values,
		return_date=return_date,
		condition=condition,
	)


@frappe.whitelist(methods=["POST"])
def reserve_asset(asset: str, reason: str, holder: str | None = None) -> str:
	doc = _asset(asset)
	reason = _need(reason, _("Give a reason for holding the asset back"))
	if doc.status != AVAILABLE:
		frappe.throw(_("Only an available asset can be reserved"))
	allocation = frappe.get_doc(
		{
			"doctype": "IT Asset Allocation",
			"asset": asset,
			"holder": holder,
			"allocation_date": today(),
			"remarks": reason,
		}
	)
	allocation.flags.reserve = True
	return allocation.insert(ignore_permissions=True).name


@frappe.whitelist(methods=["POST"])
def release_reservation(asset: str) -> None:
	doc = _asset(asset)
	if doc.status != RESERVED:
		frappe.throw(_("{0} is not reserved").format(asset))
	allocation = open_allocation(asset)
	if allocation:
		close_allocation(allocation, ARCHIVED, getdate(today()))
	set_status(doc, AVAILABLE, "Reservation released", allocation and allocation.name, values=CLEAR_CUSTODY)


def is_held_by(allocation, user: str) -> bool:
	return bool(allocation.holder) and user == frappe.db.get_value(
		"IT Asset Holder", allocation.holder, "user"
	)


@frappe.whitelist(methods=["POST"])
def acknowledge(allocation: str) -> None:
	"""The holder accepts the acceptable use terms. Nobody can do it on their behalf."""
	doc = frappe.get_doc("IT Asset Allocation", allocation, for_update=True)
	if not is_held_by(doc, frappe.session.user):
		frappe.throw(_("Only the person who holds the asset can acknowledge it"), frappe.PermissionError)
	if doc.assignment_status != ACTIVE:
		frappe.throw(_("This allocation is closed"))
	if doc.acknowledged:
		return
	doc.update({"acknowledged": 1, "acknowledged_on": frappe.utils.now_datetime()})
	doc.flags.via_lifecycle = True
	doc.save(ignore_permissions=True)
	log_event(
		doc.asset,
		"Acknowledged",
		allocation=doc.name,
		holder=doc.holder,
		terms=frappe.db.get_single_value("IT Asset Settings", "acceptable_use_terms"),
	)


# ---------------------------------------------------------------- repair


@frappe.whitelist(methods=["POST"])
def send_to_repair(asset: str, details: str) -> None:
	doc = _asset(asset)
	details = _need(details, _("Describe the fault and where the asset is going"))
	if doc.status not in (AVAILABLE, IN_USE):
		frappe.throw(_("Only an asset that is available or in use can go to repair"))
	set_status(doc, IN_REPAIR, "Sent to repair", doc.current_allocation, doc.custodian, details=details)


@frappe.whitelist(methods=["POST"])
def back_from_repair(asset: str, details: str | None = None, storage_replaced: int = 0) -> None:
	doc = _asset(asset)
	if doc.status != IN_REPAIR:
		frappe.throw(_("{0} is not in repair").format(asset))
	allocation = open_allocation(asset)
	values = {}
	if frappe.utils.cint(storage_replaced) and doc.needs_wipe():
		# A new disk starts unencrypted, so the old baseline no longer holds.
		values.update({"disk_encrypted": "Unknown", "malware_protection": "Unknown"})
	set_status(
		doc,
		IN_USE if allocation else AVAILABLE,
		"Back from repair",
		allocation and allocation.name,
		doc.custodian,
		values,
		details=details,
		storage_replaced="yes" if values else None,
	)


# ---------------------------------------------------------------- security


@frappe.whitelist(methods=["POST"])
def record_wipe(asset: str, method: str, wiped_on: str | None = None, evidence: str | None = None) -> None:
	doc = _asset(asset)
	if method not in WIPE_METHODS:
		frappe.throw(_("Choose a wipe method"))
	if doc.current_allocation and doc.status != RESERVED:
		frappe.throw(_("Return the asset before wiping it"))
	wiped_on = _past_date(wiped_on, _("Wiped On"))
	set_status(
		doc,
		doc.status,
		"Data wiped",
		values={
			"wipe_pending": 0,
			"last_wiped_on": wiped_on,
			"last_wipe_method": method,
			"disk_encrypted": "Unknown",
			"malware_protection": "Unknown",
		}
		if doc.is_endpoint()
		else {"wipe_pending": 0, "last_wiped_on": wiped_on, "last_wipe_method": method},
		method=method,
		wiped_on=wiped_on,
		evidence=evidence,
	)


@frappe.whitelist(methods=["POST"])
def verify_asset(asset: str, notes: str | None = None) -> None:
	doc = _asset(asset)
	if doc.status in (LOST, DISPOSED):
		frappe.throw(_("{0} is {1}").format(asset, _(doc.status)))
	set_status(
		doc,
		doc.status,
		"Physically verified",
		doc.current_allocation,
		doc.custodian,
		{"last_verified_on": today(), "last_verified_by": frappe.session.user},
		notes=notes,
	)


# ---------------------------------------------------------------- end of life (managers only)


def _take_out_of_service(asset: str, status: str, event: str, reason: str, values=None, **details):
	doc = _asset(asset)
	allocation = open_allocation(asset)
	holder = doc.custodian
	if allocation:
		# Closed without a return, so Return Date stays empty.
		close_allocation(allocation, RETIRED)
	set_status(
		doc,
		status,
		event,
		allocation and allocation.name,
		holder,
		{**CLEAR_CUSTODY, "retired_on": today(), "retirement_reason": reason, **(values or {})},
		reason=reason,
		**details,
	)
	return doc, holder


@frappe.whitelist(methods=["POST"])
def retire_asset(asset: str, reason: str) -> None:
	frappe.only_for(MANAGER)
	_take_out_of_service(asset, RETIRED, "Retired", _need(reason, _("Give a reason")))


@frappe.whitelist(methods=["POST"])
def report_lost(asset: str, reason: str, incident_reference: str | None = None) -> None:
	"""Technicians can report a loss too, because speed matters more than approval here."""
	frappe.only_for((MANAGER, TECHNICIAN))
	doc, holder = _take_out_of_service(
		asset,
		LOST,
		"Reported lost",
		_need(reason, _("Describe what happened")),
		{"incident_reference": incident_reference},
		incident_reference=incident_reference,
	)
	from oda_assets.tasks import notify

	notify(
		_("Lost IT asset: {0}").format(asset),
		[
			_("Asset: {0} ({1})").format(asset, doc.asset_type),
			_("Last held by: {0}").format(
				(holder and frappe.db.get_value("IT Asset Holder", holder, "full_name")) or _("nobody")
			),
			_("Disk encrypted: {0}").format(doc.disk_encrypted if doc.is_endpoint() else _("not applicable")),
			_("What happened: {0}").format(reason),
			_("Incident reference: {0}").format(incident_reference or _("none yet, raise a Helpdesk ticket")),
			_("If it held company data: lock or wipe it remotely and revoke the person's sessions."),
		],
	)


@frappe.whitelist(methods=["POST"])
def return_to_service(asset: str, reason: str) -> None:
	"""For an asset that was found again or retired by mistake."""
	frappe.only_for(MANAGER)
	doc = _asset(asset)
	if doc.status not in (LOST, RETIRED):
		frappe.throw(_("Only a lost or retired asset can return to service"))
	set_status(
		doc,
		AVAILABLE,
		"Returned to service",
		values={"retired_on": None, "retirement_reason": None, "wipe_pending": int(doc.needs_wipe())},
		reason=_need(reason, _("Give a reason")),
	)


@frappe.whitelist(methods=["POST"])
def dispose_asset(
	asset: str,
	disposal_method: str,
	disposed_on: str | None = None,
	sanitisation_method: str | None = None,
	sanitisation_evidence: str | None = None,
) -> None:
	frappe.only_for(MANAGER)
	doc = _asset(asset)
	if doc.status not in (RETIRED, LOST):
		frappe.throw(_("Retire the asset before disposing of it"))
	disposal_method = _need(disposal_method, _("Choose how the asset was disposed of"))
	# A lost asset is written off: there is nothing left to wipe.
	if doc.stores_data() and doc.status != LOST:
		if sanitisation_method not in WIPE_METHODS:
			frappe.throw(_("This asset stores data. Choose how the data was destroyed."))
		_need(
			sanitisation_evidence,
			_("Enter the certificate number or other evidence that the data was destroyed"),
		)
	set_status(
		doc,
		DISPOSED,
		"Disposed",
		values={
			"disposed_on": _past_date(disposed_on, _("Disposed On")),
			"disposal_method": disposal_method,
			"sanitisation_method": sanitisation_method,
			"sanitisation_evidence": sanitisation_evidence,
			"wipe_pending": 0,
		},
		disposal_method=disposal_method,
		sanitisation_method=sanitisation_method,
		sanitisation_evidence=sanitisation_evidence,
	)
