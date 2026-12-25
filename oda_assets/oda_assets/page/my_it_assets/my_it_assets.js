frappe.pages["my-it-assets"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("My IT Assets"),
		single_column: true,
	});
	wrapper.my_it_assets = new MyITAssets(page);
};

frappe.pages["my-it-assets"].on_page_show = (wrapper) => wrapper.my_it_assets.refresh();

class MyITAssets {
	constructor(page) {
		this.$body = $('<div class="my-it-assets"></div>').appendTo(page.main);
		this.$body.on("click", "[data-acknowledge]", (e) =>
			this.acknowledge(e.currentTarget.dataset.acknowledge)
		);
		if (frappe.user.has_role(["IT Asset Manager", "IT Asset User", "IT Asset Auditor"])) {
			page.set_primary_action(
				__("Asset Register"),
				() => frappe.set_route("Workspaces", "IT Assets"),
				"laptop"
			);
		}
		page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh-cw");
	}

	async refresh() {
		const { message } = await frappe.call(
			"oda_assets.oda_assets.page.my_it_assets.my_it_assets.get_my_assets"
		);
		if (!message.linked) {
			return this.empty(
				__(
					"Your login is not linked to an asset holder yet. If you have a company device, ask IT to link it."
				)
			);
		}
		if (!message.assets.length) return this.empty(__("No IT assets are issued to you."));
		this.$body.html(message.assets.map((row) => this.card(row)).join(""));
	}

	empty(text) {
		this.$body.html(`<p class="my-it-assets-empty text-muted">${text}</p>`);
	}

	card(row) {
		const esc = (value) => frappe.utils.escape_html(String(value || ""));
		const date = (value) => frappe.datetime.str_to_user(value);
		const reserved = row.assignment_status === "Reserved";
		let state;
		if (reserved)
			state = `<span class="indicator-pill purple">${__("Reserved for you")}</span>`;
		else if (row.acknowledged)
			state = `<span class="indicator-pill green">${__("Acknowledged")}</span>`;
		else state = `<span class="indicator-pill orange">${__("Not acknowledged")}</span>`;
		const facts = [
			[__("Serial number"), esc(row.serial_number)],
			[reserved ? __("Reserved on") : __("Issued on"), date(row.allocation_date)],
			[__("Return by"), row.expected_return_date && date(row.expected_return_date)],
			[__("Accessories"), esc(row.accessories)],
		].filter(([, value]) => value);
		return `
			<div class="my-it-assets-card">
				<div class="my-it-assets-head">
					<a href="/desk/it-asset/${encodeURIComponent(row.asset)}">${esc(row.asset)}</a>
					${state}
				</div>
				<div>${esc([row.asset_type, row.manufacturer, row.model].filter(Boolean).join(", "))}</div>
				<dl>${facts.map(([label, value]) => `<dt>${label}</dt><dd>${value}</dd>`).join("")}</dl>
				${
					reserved || row.acknowledged
						? ""
						: `<button class="btn btn-primary btn-sm" data-acknowledge="${esc(
								row.name
						  )}">${__("Acknowledge Receipt")}</button>`
				}
			</div>`;
	}

	async acknowledge(allocation) {
		const { message: terms } = await frappe.call(
			"oda_assets.oda_assets.doctype.it_asset_allocation.it_asset_allocation.get_terms"
		);
		frappe.confirm(frappe.utils.escape_html(terms), async () => {
			await frappe.call({
				method: "oda_assets.lifecycle.acknowledge",
				args: { allocation },
				freeze: true,
			});
			frappe.show_alert({
				message: __("Thank you. Receipt acknowledged."),
				indicator: "green",
			});
			this.refresh();
		});
	}
}
