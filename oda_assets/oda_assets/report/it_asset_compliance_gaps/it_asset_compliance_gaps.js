frappe.query_reports["IT Asset Compliance Gaps"] = {
	filters: [
		{
			fieldname: "severity",
			label: __("Severity"),
			fieldtype: "Select",
			options: ["", "High", "Medium", "Low"],
		},
	],
};
