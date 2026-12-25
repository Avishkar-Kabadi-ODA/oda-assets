"""Fleet figures and security gaps. Reports, number cards and the digest all read from here."""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, getdate, today

from oda_assets.constants import ACTIVE, AVAILABLE, IN_REPAIR, IN_SERVICE, IN_USE, LOST, RESERVED, STAFF_ROLES


def summary(asset_type: str | None = None) -> dict:
	filters = {"owned_by_oda": 1}
	if asset_type:
		filters["asset_type"] = asset_type
	else:
		# Headline figures describe what people carry. A chair or a firewall would distort utilization.
		filters["issuable"] = 1
	rows = frappe.get_all(
		"IT Asset", filters=filters, fields=["status", "purchase_date", "purchase_price", "issuable"]
	)
	in_service = [r for r in rows if r.status in IN_SERVICE]
	count = lambda s: sum(r.status == s for r in in_service)  # noqa: E731
	issuable = sum(r.issuable for r in in_service) - count(RESERVED)
	ages = [date_diff(today(), r.purchase_date) / 365.25 for r in in_service if r.purchase_date]
	return {
		"total": len(rows),
		"in_service": len(in_service),
		"in_use": count(IN_USE),
		"available": count(AVAILABLE),
		"in_repair": count(IN_REPAIR),
		"reserved": count(RESERVED),
		"utilization": flt(100 * count(IN_USE) / issuable, 1) if issuable else 0,
		"value": sum(flt(r.purchase_price) for r in rows),
		"unpriced": sum(not flt(r.purchase_price) for r in rows),
		"average_age": flt(sum(ages) / len(ages), 2) if ages else 0,
	}


def compliance_gaps() -> list[dict]:
	"""One row per asset and gap, each with the Annex A control it relates to."""
	s = frappe.get_single("IT Asset Settings")
	types = {
		t.name: t for t in frappe.get_all("IT Asset Type", fields=["name", "is_endpoint", "stores_data"])
	}
	unacknowledged = set(
		frappe.get_all(
			"IT Asset Allocation", filters={"assignment_status": ACTIVE, "acknowledged": 0}, pluck="asset"
		)
	)
	left = set(frappe.get_all("IT Asset Holder", filters={"status": "Left"}, pluck="name"))
	gaps = []
	for a in frappe.get_all("IT Asset", fields=["*"], order_by="name"):
		t = types[a.asset_type]

		def add(gap, control, severity, a=a):
			gaps.append(
				{
					"asset": a.name,
					"asset_type": a.asset_type,
					"custodian_name": a.custodian_name,
					"gap": gap,
					"control": control,
					"severity": severity,
				}
			)

		if a.status == LOST and t.stores_data and not a.incident_reference:
			add(_("Lost without an incident reference"), "A.5.24, A.8.1", "High")
		if a.status not in IN_SERVICE:
			continue
		if a.custodian in left:
			add(_("Held by someone who has left"), "A.5.11", "High")
		if a.wipe_pending:
			add(_("Waiting for a data wipe"), "A.8.10, A.7.14", "Medium")
		if a.has_data_gaps:
			add(_("Register details missing"), "A.5.9", "Low")
		if not a.accountable_owner:
			add(_("No accountable owner"), "A.5.9", "Medium")
		if a.name in unacknowledged:
			add(_("Acceptable use not acknowledged"), "A.5.10", "Low")
		if not a.last_verified_on or date_diff(today(), a.last_verified_on) > cint(
			s.verification_interval_days
		):
			add(_("Physical verification overdue"), "A.5.9", "Low")
		if t.stores_data and not a.classification:
			add(_("No information classification"), "A.5.12", "Medium")
		if t.is_endpoint and a.status == IN_USE and a.owned_by_oda:
			if a.disk_encrypted != "Yes":
				add(_("Disk encryption not confirmed"), "A.8.24, A.8.1", "High")
			if a.malware_protection != "Yes":
				add(_("Malware protection not confirmed"), "A.8.7", "High")
			if a.device_managed != "Yes":
				add(_("Not confirmed in device management"), "A.8.9, A.8.19", "Medium")
			if a.screen_lock != "Yes":
				add(_("Screen lock not confirmed"), "A.8.1", "Medium")
			if not a.last_patched_on or date_diff(today(), getdate(a.last_patched_on)) > cint(
				s.patch_max_age_days
			):
				add(_("Patching out of date or unknown"), "A.8.8", "High")
	return gaps


def _card(value, fieldtype="Int", route=None):
	return {"value": value, "fieldtype": fieldtype, **({"route": route} if route else {})}


@frappe.whitelist()
def utilization_card(filters: str | dict | None = None) -> dict:
	frappe.only_for(STAFF_ROLES)
	return _card(summary()["utilization"], "Percent")


@frappe.whitelist()
def gaps_card(filters: str | dict | None = None) -> dict:
	frappe.only_for(STAFF_ROLES)
	return _card(len(compliance_gaps()), "Int", ["query-report", "IT Asset Compliance Gaps"])
