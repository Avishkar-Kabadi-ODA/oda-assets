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

frappe.ui.form.on("IT Asset", {
	refresh(frm) {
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
		if ((status === "Available" || held) && !frm.doc.wipe_pending) {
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
		if (status === "Available")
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
