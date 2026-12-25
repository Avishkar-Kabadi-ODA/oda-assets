import frappe
from frappe import _
from frappe.utils import add_days, cint, escape_html, getdate, today

from oda_assets import alerts
from oda_assets.audit_key import AuditKeyMissingError
from oda_assets.constants import ACTIVE, IN_SERVICE, IN_USE, MANAGER, OPEN_ALLOCATION, RESERVED
from oda_assets.events import verify_chain


def recipients() -> list[str]:
	configured = (frappe.db.get_single_value("IT Asset Settings", "alert_recipients") or "").split()
	if configured:
		return configured
	holders = frappe.get_all("Has Role", filters={"role": MANAGER, "parenttype": "User"}, pluck="parent")
	names = [u for u in set(holders) if u not in ("Administrator", "Guest")]
	return (
		frappe.get_all("User", filters={"name": ("in", names), "enabled": 1}, pluck="email") if names else []
	)


def notify(subject: str, lines: list[str]) -> None:
	"""Queue an email. A mail problem must never undo the action that caused it."""
	to = recipients()
	if not to:
		return
	alerts.attempt(
		frappe.sendmail,
		recipients=to,
		subject=subject,
		message="<ul>" + "".join(f"<li>{escape_html(x)}</li>" for x in lines) + "</ul>",
	)


def find_status_drift() -> list[str]:
	"""Assets whose status disagrees with their allocations. Always empty unless the database was edited."""
	open_rows = {
		r.asset: r
		for r in frappe.get_all(
			"IT Asset Allocation",
			filters={"assignment_status": ("in", OPEN_ALLOCATION)},
			fields=["asset", "assignment_status", "name"],
		)
	}
	problems = []
	for a in frappe.get_all("IT Asset", fields=["name", "status", "current_allocation"]):
		row = open_rows.get(a.name)
		if a.status == IN_USE and (not row or row.assignment_status != ACTIVE):
			problems.append(f"{a.name}: in use, but no active allocation")
		elif row and row.assignment_status == ACTIVE and a.status not in (IN_USE, "In repair"):
			problems.append(f"{a.name}: {a.status}, but allocation {row.name} is active")
		elif row and row.assignment_status == RESERVED and a.status != RESERVED:
			problems.append(f"{a.name}: {a.status}, but allocation {row.name} is reserved")
		elif (row.name if row else None) != (a.current_allocation or None):
			problems.append(f"{a.name}: current allocation link is wrong")
	return problems


def check_integrity() -> list[str]:
	names = set(frappe.db.sql_list("select distinct asset from `tabIT Asset Event`")) | set(
		frappe.get_all("IT Asset", pluck="name")
	)
	broken = [f"{n}: {p}" for n in sorted(names) if (p := verify_chain(n))]
	return broken + find_status_drift()


@frappe.whitelist(methods=["POST"])
def run_integrity_check() -> list[str]:
	frappe.only_for((MANAGER, "IT Asset Auditor"))
	return check_integrity()


def daily_integrity_check():
	try:
		problems = check_integrity()
	except AuditKeyMissingError as e:
		problems = [str(e)]
	if problems:
		frappe.log_error(title="ODA Assets: integrity check failed", message="\n".join(problems))
		notify(_("IT asset records failed the integrity check"), problems[:50])


def weekly_digest():
	settings = frappe.get_single("IT Asset Settings")
	if not cint(settings.send_weekly_digest):
		return
	from oda_assets.fleet import compliance_gaps

	horizon = add_days(today(), cint(settings.warranty_alert_days))
	lines = []
	scope = {"status": ("in", IN_SERVICE), "owned_by_oda": 1}
	for field, label in (("warranty_end_date", _("Warranty ends")), ("end_of_life_date", _("End of life"))):
		rows = frappe.get_all(
			"IT Asset",
			filters={**scope, field: ("between", [today(), horizon])},
			fields=["name", field],
			order_by=field,
		)
		if len(rows) > 10:
			lines.append(
				_("{0} by {1}: {2} assets").format(label, frappe.format(getdate(horizon), "Date"), len(rows))
			)
		else:
			lines += [f"{label}: {r.name} ({frappe.format(r[field], 'Date')})" for r in rows]
	for r in frappe.get_all(
		"IT Asset Allocation",
		filters={"assignment_status": ACTIVE, "expected_return_date": ("<", today())},
		fields=["asset", "holder_name", "expected_return_date"],
	):
		lines.append(_("Overdue return: {0} from {1}").format(r.asset, r.holder_name))
	wipes = frappe.get_all("IT Asset", filters={"wipe_pending": 1}, pluck="name")
	if wipes:
		lines.append(_("Waiting for a wipe: {0}").format(", ".join(wipes)))
	counts = {}
	for g in compliance_gaps():
		counts[g["gap"]] = counts.get(g["gap"], 0) + 1
	lines += [f"{gap}: {n}" for gap, n in sorted(counts.items(), key=lambda x: -x[1])]
	if lines:
		notify(_("IT assets: weekly summary"), lines)
