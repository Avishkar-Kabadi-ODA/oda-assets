app_name = "oda_assets"
app_title = "ODA Assets"
app_publisher = "Optimum Data Analytics"
app_description = "Track ODA's IT assets: who has them, their condition and their full history."
app_email = "devices@optimumdataanalytics.com"
app_license = "Proprietary"

app_logo_url = "/assets/oda_assets/images/oda_assets.svg"

add_to_apps_screen = [
	{
		"name": "oda_assets",
		"logo": "/assets/oda_assets/images/oda_assets.svg",
		"title": "ODA Assets",
		# The one page that every role may open. The dock icon takes asset staff to their dashboard.
		"route": "/desk/my-it-assets",
		"has_permission": "oda_assets.permissions.has_app_permission",
	}
]

after_install = "oda_assets.install.after_install"
after_migrate = "oda_assets.install.after_migrate"

permission_query_conditions = {
	"IT Asset": "oda_assets.permissions.asset_query",
	"IT Asset Allocation": "oda_assets.permissions.allocation_query",
}

has_permission = {
	"IT Asset": "oda_assets.permissions.asset_has_permission",
	"IT Asset Allocation": "oda_assets.permissions.allocation_has_permission",
}

# Audit events must survive the deletion of the record they describe.
ignore_links_on_delete = ["IT Asset Event"]

# Fixed morning times, because the server is off from 10 PM.
scheduler_events = {
	"cron": {
		"30 9 * * *": ["oda_assets.tasks.daily_integrity_check"],
		"45 9 * * 1": ["oda_assets.tasks.weekly_digest"],
		"0 10 * * *": ["oda_assets.alerts.remind_unacknowledged"],
	}
}
