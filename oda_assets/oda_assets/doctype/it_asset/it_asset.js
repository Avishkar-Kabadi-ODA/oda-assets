const API = "oda_assets.lifecycle.";
const WIPE_METHODS = [
	"Clear (overwrite or factory reset)",
	"Purge (cryptographic erase)",
	"Destroy (physical destruction)",
];
const TODAY = () => frappe.datetime.get_today();

function act(frm, label, method, fields, options = {}) {
	const run = (values) =>
		frappe.call({
			method: API + method,
			args: { asset: frm.doc.name, ...values },
			freeze: true,
			callback: (r) => {
				if (r.exc) return;
				frappe.show_alert({ message: __("{0}: done", [__(label)]), indicator: "green" });
				frm.reload_doc();
			},
		});
	frm.add_custom_button(
		__(label),
		() => {
			if (frm.is_dirty()) return frappe.msgprint(__("Save your changes first."));
			if (!fields.length)
				return frappe.confirm(__("{0} {1}?", [__(label), frm.doc.name]), () => run({}));
			const dialog = new frappe.ui.Dialog({
				title: `${__(label)}: ${frm.doc.name}`,
				fields,
				primary_action_label: __(label),
				primary_action(values) {
					dialog.hide();
					run(values);
				},
			});
			dialog.show();
		},
		options.primary ? null : __("Actions")
	);
	if (options.primary) frm.change_custom_button_type(__(label), null, "primary");
}

const reason = (label = "Reason") => ({
	fieldname: "reason",
	label: __(label),
	fieldtype: "Small Text",
	reqd: 1,
});
const holder = (label, options) => ({
	fieldname: "holder",
	label: __(label),
	fieldtype: "Link",
	options: "IT Asset Holder",
	only_select: 1,
	get_query: () => ({ query: "oda_assets.permissions.holder_query" }),
	...options,
});
const day = (fieldname, label) => ({
	fieldname,
	label: __(label),
	fieldtype: "Date",
	default: TODAY(),
	max_date: new Date(),
});

const filled = (value) => value && value !== "Unknown";

// Shows only the fields that this type uses. The server holds the rules and checks them again on save.
async function apply_rules(frm, type_changed) {
	const { name, asset_type, manufacturer, owned_by_oda } = frm.doc;
	const { message: rules } = await frappe.call(
		"oda_assets.oda_assets.doctype.it_asset.it_asset.get_form_rules",
		{ asset_type, manufacturer, owned_by_oda }
	);
	const now = frm.doc;
	const stale =
		now.name !== name || now.asset_type !== asset_type || now.manufacturer !== manufacturer;
	if (!rules || stale) return;

	for (const field of rules.fields) {
		const unused = rules.unused.includes(field);
		if (unused && type_changed && frm.is_new() && filled(now[field]))
			await frm.set_value(field, null);
		// A value that is already there stays visible.
		frm.set_df_property(field, "hidden", unused && !filled(now[field]) ? 1 : 0);
		frm.set_df_property(
			field,
			"reqd",
			rules.required.includes(field) && !now.is_migrated ? 1 : 0
		);
	}
	if (!frm.is_new()) return;
	const series = rules.series.map((row) => row.series);
	frm.series_next = Object.fromEntries(rules.series.map((row) => [row.series, row.next]));
	frm.set_df_property("tag_series", "options", series);
	if (!series.includes(now.tag_series)) await frm.set_value("tag_series", series[0] || null);
	show_next_tag(frm);
}

function show_next_tag(frm) {
	const next = frm.series_next?.[frm.doc.tag_series];
	frm.set_df_property(
		"asset_tag",
		"description",
		next
			? __("Leave empty to use {0}. Type the tag if the device already has one.", [next])
			: frm.doc.asset_type
			? __("This type has no tag series, so type the tag.")
			: __("Choose the asset type first.")
	);
}

frappe.ui.form.on("IT Asset", {
	asset_type: (frm) => apply_rules(frm, true),
	manufacturer: (frm) => apply_rules(frm, true),
	owned_by_oda: (frm) => apply_rules(frm),
	tag_series: (frm) => show_next_tag(frm),
	refresh(frm) {
		apply_rules(frm);
		frm.set_query("asset_type", () => ({ filters: { disabled: 0 } }));
		if (frm.is_new()) return;
		const status = frm.doc.status;
		const manager = frappe.user.has_role("IT Asset Manager");
		if (!manager && !frappe.user.has_role("IT Asset User")) return;
		const in_service = ["Available", "In use", "In repair", "Reserved"].includes(status);
		const issued = frm.doc.current_allocation && ["In use", "In repair"].includes(status);

		if (frm.doc.wipe_pending) {
			frm.dashboard.set_headline(
				__(
					"This asset still holds the previous owner's data. Record the wipe before issuing it again."
				),
				"orange"
			);
		}

		// A reserved asset can go straight to the person it is held for. The server checks who that is.
		const held = status === "Reserved" && frm.doc.custodian;
		if (((status === "Available" && frm.doc.issuable) || held) && !frm.doc.wipe_pending) {
			act(
				frm,
				"Issue",
				"issue_asset",
				[
					holder("Issue To", {
						reqd: 1,
						...(held && { default: frm.doc.custodian, read_only: 1 }),
					}),
					day("allocation_date", "Date of Allocation"),
					{
						fieldname: "expected_return_date",
						label: __("Expected Return Date"),
						fieldtype: "Date",
					},
					{
						fieldname: "accessories",
						label: __("Accessories Issued"),
						fieldtype: "Small Text",
					},
					{
						fieldname: "issue_condition",
						label: __("Condition"),
						fieldtype: "Small Text",
						default: frm.doc.condition_notes,
					},
				],
				{ primary: true }
			);
		}
		if (issued) {
			act(
				frm,
				"Return",
				"return_asset",
				[
					day("return_date", "Return Date"),
					{
						fieldname: "condition",
						label: __("Condition at Return"),
						fieldtype: "Small Text",
					},
				],
				{ primary: status === "In use" }
			);
		}
		if (frm.doc.wipe_pending || (["Available", "Retired"].includes(status) && !issued)) {
			act(
				frm,
				"Record Wipe",
				"record_wipe",
				[
					{
						fieldname: "method",
						label: __("Method"),
						fieldtype: "Select",
						options: WIPE_METHODS,
						reqd: 1,
					},
					day("wiped_on", "Wiped On"),
					{
						fieldname: "evidence",
						label: __("Evidence"),
						fieldtype: "Data",
						description: __("Tool report or ticket number"),
					},
				],
				{ primary: !!frm.doc.wipe_pending }
			);
		}
		if (status === "Available" && frm.doc.issuable)
			act(frm, "Reserve", "reserve_asset", [
				holder("Reserve For", {
					description: __(
						"Optional. The asset can then be issued to this person directly."
					),
				}),
				reason(),
			]);
		if (status === "Reserved")
			act(frm, "Release Reservation", "release_reservation", [], { primary: !held });
		if (["Available", "In use"].includes(status)) {
			act(frm, "Send to Repair", "send_to_repair", [
				{
					fieldname: "details",
					label: __("Fault and Repairer"),
					fieldtype: "Small Text",
					reqd: 1,
				},
			]);
		}
		if (status === "In repair") {
			act(
				frm,
				"Back from Repair",
				"back_from_repair",
				[
					{ fieldname: "details", label: __("Work Done"), fieldtype: "Small Text" },
					{
						fieldname: "storage_replaced",
						label: __("Disk or mainboard was replaced"),
						fieldtype: "Check",
					},
				],
				{ primary: true }
			);
		}
		if (!["Lost", "Disposed"].includes(status)) {
			act(frm, "Mark Verified", "verify_asset", [
				{ fieldname: "notes", label: __("Where it was seen"), fieldtype: "Data" },
			]);
		}
		if (in_service) {
			act(frm, "Report Lost", "report_lost", [
				reason("What happened"),
				{
					fieldname: "incident_reference",
					label: __("Incident Reference"),
					fieldtype: "Data",
					description: __("Helpdesk ticket, if there is one already"),
				},
			]);
		}
		if (manager && in_service) act(frm, "Retire", "retire_asset", [reason()]);
		if (manager && ["Lost", "Retired"].includes(status)) {
			act(frm, "Return to Service", "return_to_service", [reason()]);
			act(
				frm,
				"Dispose",
				"dispose_asset",
				[
					{
						fieldname: "disposal_method",
						label: __("Disposal Method"),
						fieldtype: "Select",
						reqd: 1,
						options: [
							"E-waste recycler",
							"Sold",
							"Donated",
							"Returned to vendor",
							"Written off",
						],
					},
					day("disposed_on", "Disposed On"),
					{
						fieldname: "sanitisation_method",
						label: __("How the Data Was Destroyed"),
						fieldtype: "Select",
						options: ["", ...WIPE_METHODS],
					},
					{
						fieldname: "sanitisation_evidence",
						label: __("Certificate or Evidence"),
						fieldtype: "Small Text",
					},
				],
				{ primary: status === "Retired" }
			);
		}
	},
});
