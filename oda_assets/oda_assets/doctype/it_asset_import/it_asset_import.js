frappe.ui.form.on("IT Asset Import", {
	refresh(frm) {
		// The server builds this report and escapes every value from the files.
		frm.get_field("report_view").$wrapper.html(
			frm.doc.report_html || `<p class="text-muted">${__("Save, then choose Dry Run.")}</p>`
		);
		if (frm.is_new() || frm.doc.status === "Imported") return;
		const run = (method, message) =>
			frm
				.call({ method, doc: frm.doc, freeze: true, freeze_message: message })
				.then(() => frm.reload_doc());
		frm.add_custom_button(__("Dry Run"), () => {
			if (frm.is_dirty()) return frappe.msgprint(__("Save your changes first."));
			run("dry_run", __("Checking both files"));
		});
		if (frm.doc.status === "Ready") {
			frm.add_custom_button(__("Import"), () =>
				frappe.confirm(__("Import the assets and allocations shown in the report?"), () =>
					run("run_import", __("Importing"))
				)
			).addClass("btn-primary");
		}
	},
});
