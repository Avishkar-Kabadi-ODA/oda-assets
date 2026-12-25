frappe.listview_settings["IT Asset"] = {
	hide_name_column: true,
	// Every tag starts with the same site code, so the list shows only the part that differs.
	formatters: { asset_tag: (value) => frappe.utils.escape_html((value || "").split("/").pop()) },
	add_fields: ["status", "wipe_pending", "has_data_gaps"],
	get_indicator(doc) {
		const colors = {
			Available: "green",
			"In use": "blue",
			"In repair": "orange",
			Reserved: "purple",
			Retired: "gray",
			Lost: "red",
			Disposed: "gray",
		};
		if (doc.wipe_pending) return [__("Wipe pending"), "orange", "wipe_pending,=,1"];
		return [__(doc.status), colors[doc.status], `status,=,${doc.status}`];
	},
};
