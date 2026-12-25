from oda_assets.install import after_install


def execute():
	"""For a site where the app was installed as an empty scaffold. A new site runs after_install instead."""
	after_install()
