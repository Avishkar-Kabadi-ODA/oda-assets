frappe.listview_settings["IT Asset Allocation"] = {
	add_fields: ["assignment_status"],
	get_indicator(doc) {
		const colors = { Active: "blue", Archived: "gray", Reserved: "purple", Retired: "orange" };
		return [
			__(doc.assignment_status),
			colors[doc.assignment_status],
			`assignment_status,=,${doc.assignment_status}`,
		];
	},
};
