frappe.ui.form.on("IT Asset Holder", {
	async user(frm) {
		const user = frm.doc.user;
		if (!user) return;
		const { message } = await frappe.call(
			"oda_assets.oda_assets.doctype.it_asset_holder.it_asset_holder.get_user_details",
			{ user }
		);
		// Another login may have been chosen in the meantime.
		if (message && frm.doc.user === user) frm.set_value(message);
	},
});
