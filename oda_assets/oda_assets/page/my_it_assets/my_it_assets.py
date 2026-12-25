import frappe

from oda_assets.constants import OPEN_ALLOCATION
from oda_assets.permissions import holder_of


@frappe.whitelist()
def get_my_assets() -> dict:
	"""What the signed-in person holds. The filter is explicit, because asset staff may read every row."""
	holder = holder_of(frappe.session.user)
	if not holder:
		return {"linked": False, "assets": []}
	assets = frappe.get_all(
		"IT Asset Allocation",
		filters={"holder": holder, "assignment_status": ("in", OPEN_ALLOCATION)},
		fields=[
			"name",
			"asset",
			"asset_type",
			"manufacturer",
			"model",
			"serial_number",
			"accessories",
			"assignment_status",
			"allocation_date",
			"expected_return_date",
			"acknowledged",
			"acknowledged_on",
			"is_migrated",
		],
		order_by="acknowledged, allocation_date desc, name",
	)
	return {"linked": True, "assets": assets}
