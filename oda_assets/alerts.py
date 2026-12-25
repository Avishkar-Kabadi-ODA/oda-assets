"""Tell people about the assets they hold, by email and in the app, and remind them to acknowledge."""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, escape_html, get_url, get_url_to_form, today

from oda_assets.constants import ACTIVE

FIELDS = (
	"name",
	"asset",
	"asset_type",
	"model",
	"serial_number",
	"accessories",
	"holder",
	"last_alert_on",
)


def attempt(send, *args, **kwargs) -> bool:
	"""Run a delivery. A failure is logged and never undoes, or shows up in, the action that caused it."""
	messages = len(frappe.local.message_log)
	frappe.db.savepoint("oda_assets_alert")
	try:
		send(*args, **kwargs)
		return True
	except Exception:
		frappe.db.rollback(save_point="oda_assets_alert")
		del frappe.local.message_log[messages:]
		frappe.log_error(title="ODA Assets: alert failed")
		return False


def queue_issue_alert(allocation: str) -> None:
	"""Send after the issue is safely stored. If even queueing fails, the daily reminder catches up."""

	def queue():
		try:
			frappe.enqueue("oda_assets.alerts.send_issue_alert", queue="short", allocation=allocation)
		except Exception:
			frappe.logger("oda_assets").exception(f"Could not queue the issue alert for {allocation}")

	frappe.db.after_commit.add(queue)


def send_issue_alert(allocation: str) -> None:
	rows = _unacknowledged({"name": allocation, "last_alert_on": ("is", "not set")})
	if rows:
		_tell(rows[0].holder, rows, _("{0} was issued to you").format(rows[0].asset))


def remind_unacknowledged() -> None:
	"""Daily. Imported allocations are left out: nobody was asked to acknowledge those in the app."""
	every = cint(frappe.db.get_single_value("IT Asset Settings", "acknowledgement_reminder_days"))
	if not every:
		return
	due = {}
	for row in _unacknowledged({"is_migrated": 0, "creation": ("<", today())}):
		if not row.last_alert_on or date_diff(today(), row.last_alert_on) >= every:
			due.setdefault(row.holder, []).append(row)
	for holder, rows in due.items():
		_tell(holder, rows, _("Please acknowledge the IT assets issued to you"))


def _unacknowledged(filters: dict) -> list[dict]:
	return frappe.get_all(
		"IT Asset Allocation",
		filters={"assignment_status": ACTIVE, "acknowledged": 0, "holder": ("is", "set"), **filters},
		fields=list(FIELDS),
		order_by="allocation_date, name",
	)


def _tell(holder: str, rows: list[dict], subject: str) -> None:
	person = frappe.db.get_value(
		"IT Asset Holder", holder, ["full_name", "work_email", "user", "status"], as_dict=True
	)
	if person.status != "Active":
		return
	can_sign_in = person.user and frappe.db.exists(
		"User", {"name": person.user, "enabled": 1, "user_type": "System User"}
	)
	link = (
		get_url_to_form("IT Asset Allocation", rows[0].name)
		if len(rows) == 1
		else get_url("/desk/my-it-assets")
	)
	sent = attempt(
		frappe.sendmail,
		recipients=[person.work_email],
		subject=subject,
		message=_message(person, rows, link if can_sign_in else None),
	)
	if can_sign_in:
		sent = attempt(_notify_in_app, person.user, rows, subject) or sent
	if sent:
		for row in rows:
			frappe.db.set_value(
				"IT Asset Allocation", row.name, "last_alert_on", today(), update_modified=False
			)


def _notify_in_app(user: str, rows: list[dict], subject: str) -> None:
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	# Frappe sends no email of its own for the type "Alert", so nobody is mailed twice.
	alert = {"type": "Alert", "subject": escape_html(subject), "app": "oda_assets"}
	if len(rows) == 1:
		alert.update({"document_type": "IT Asset Allocation", "document_name": rows[0].name})
	else:
		alert["link"] = "/desk/my-it-assets"
	make_notification_logs(frappe._dict(alert), [user])


def _message(person, rows: list[dict], link: str | None) -> str:
	items = "".join(
		"<li>{}</li>".format(
			escape_html(
				", ".join(
					str(v) for v in (r.asset, r.asset_type, r.model, r.serial_number, r.accessories) if v
				)
			)
		)
		for r in rows
	)
	if link:
		request = _("Check the details, then acknowledge that you received it and accept the terms of use.")
		button = f'<p><a href="{escape_html(link)}">{_("Open and acknowledge")}</a></p>'
	else:
		request = _("You have no login for this app, so please confirm to IT that you received it.")
		button = ""
	return "<p>{}</p><p>{}</p><ul>{}</ul><p>{}</p>{}<p>{}</p>".format(
		_("Hello {0},").format(escape_html(person.full_name)),
		_("IT has recorded the following as issued to you:"),
		items,
		request,
		button,
		_("If something is wrong, tell IT straight away."),
	)
