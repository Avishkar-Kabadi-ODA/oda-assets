"""Asset tags. A tag is a series plus a number: ODA/PUN/CA/LT- and 050. Any other text is accepted too."""

import re
from collections import Counter

import frappe
from frappe.model.naming import getseries
from frappe.utils import cint


def split_tag(tag: str) -> tuple[str, str] | None:
	"""The series and the number, or None for a tag that does not end in a short number."""
	m = re.match(r"^(.*\D)(\d{1,6})$", tag or "")
	return m.groups() if m else None


def next_tag(series: str, digits: int) -> str:
	"""Take the next free number of a series."""
	while True:
		tag = series + getseries(series, digits)
		if not frappe.db.exists("IT Asset", tag):
			return tag


def peek_tag(series: str, digits: int) -> str:
	"""What next_tag would give now. Takes nothing."""
	row = frappe.db.sql("select current from `tabSeries` where name = %s", series)
	number = cint(row[0][0]) if row else 0
	while True:
		number += 1
		tag = f"{series}{number:0{digits}}"
		if not frappe.db.exists("IT Asset", tag):
			return tag


def continue_after(tags) -> None:
	"""Make each series carry on after the highest of these tags."""
	highest = {}
	for series, number in [parts for tag in tags if (parts := split_tag(tag))]:
		highest[series] = max(highest.get(series, 0), int(number))
	for series, number in highest.items():
		current = frappe.db.sql("select current from `tabSeries` where name = %s for update", series)
		if not current:
			frappe.db.sql("insert into `tabSeries` (name, current) values (%s, %s)", (series, number))
		elif cint(current[0][0]) < number:
			frappe.db.sql("update `tabSeries` set current = %s where name = %s", (number, series))


def find_series(tags_by_type: dict[str, list[str]]) -> dict[str, list[dict]]:
	"""The series that these tags use, per asset type, most used first."""
	found = {}
	for kind, tags in tags_by_type.items():
		parts = [p for tag in tags if (p := split_tag(tag))]
		found[kind] = [
			{"series": series, "digits": min(len(n) for s, n in parts if s == series)}
			for series, _count in Counter(s for s, _n in parts).most_common()
		]
	return found


def unknown_series(found: dict[str, list[dict]]) -> dict[str, list[dict]]:
	out = {}
	for kind, rows in found.items():
		known = set(frappe.get_all("IT Asset Tag Series", {"parent": kind}, pluck="series"))
		if new := [r for r in rows if r["series"] not in known]:
			out[kind] = new
	return out


def learn_series(found: dict[str, list[dict]]) -> None:
	"""Add the series that are not on the asset type yet. One that is really used becomes the default."""
	for kind, rows in unknown_series(found).items():
		doc = frappe.get_doc("IT Asset Type", kind)
		default = doc.tag_series[0].series if doc.tag_series else None
		used = {r["series"] for r in found[kind]}
		for row in rows:
			doc.append("tag_series", row)
		in_use = default in used or (
			default and frappe.db.exists("IT Asset", {"asset_type": kind, "tag_series": default})
		)
		if not in_use:
			first = found[kind][0]["series"]
			doc.tag_series.sort(key=lambda r: r.series != first)
			for i, row in enumerate(doc.tag_series, 1):
				row.idx = i
		doc.save(ignore_permissions=True)
