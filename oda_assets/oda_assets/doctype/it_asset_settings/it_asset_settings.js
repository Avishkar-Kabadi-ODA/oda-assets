frappe.ui.form.on("IT Asset Settings", {
	refresh(frm) {
		if (!frappe.user.has_role(["IT Asset Manager", "IT Asset Auditor"])) return;
		frm.add_custom_button(__("Check Integrity"), () =>
			frappe.call({
				method: "oda_assets.tasks.run_integrity_check",
				freeze: true,
				callback: ({ message }) =>
					frappe.msgprint({
						title: __("Integrity Check"),
						indicator: message.length ? "red" : "green",
						message: message.length
							? message.map(frappe.utils.escape_html).join("<br>")
							: __(
									"The audit log is intact, and every status matches its allocation."
							  ),
					}),
			})
		);
	},
});
