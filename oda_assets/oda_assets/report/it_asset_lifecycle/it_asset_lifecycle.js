frappe.query_reports["IT Asset Lifecycle"] = {
	filters: [
		{
			fieldname: "asset_type",
			label: __("Asset Type"),
			fieldtype: "Link",
			options: "IT Asset Type",
		},
		{ fieldname: "within_days", label: __("End of Life Within (Days)"), fieldtype: "Int" },
	],
};
