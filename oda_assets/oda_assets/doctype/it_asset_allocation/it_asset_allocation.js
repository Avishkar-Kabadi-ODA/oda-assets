frappe.ui.form.on("IT Asset Allocation", {
	setup(frm) {
		frm.set_query("asset", () => ({
			filters: { status: "Available", wipe_pending: 0, issuable: 1 },
		}));
		frm.set_query("holder", () => ({ query: "oda_assets.permissions.holder_query" }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		if (!["Active", "Reserved"].includes(frm.doc.assignment_status)) frm.disable_form();
		if (frm.doc.assignment_status !== "Active") return;
		if (frm.doc.__onload?.can_acknowledge) {
			frm.add_custom_button(__("Acknowledge Receipt"), async () => {
				const { message: terms } = await frappe.call(
					"oda_assets.oda_assets.doctype.it_asset_allocation.it_asset_allocation.get_terms"
				);
				frappe.confirm(frappe.utils.escape_html(terms), () =>
					frappe.call({
						method: "oda_assets.lifecycle.acknowledge",
						args: { allocation: frm.doc.name },
						freeze: true,
						callback: () => frm.reload_doc(),
					})
				);
			}).addClass("btn-primary");
		}
		if (frappe.user.has_role(["IT Asset Manager", "IT Asset User"])) {
			frm.add_custom_button(__("Open Asset"), () =>
				frappe.set_route("Form", "IT Asset", frm.doc.asset)
			);
		}
	},
});
