MANAGER = "IT Asset Manager"
TECHNICIAN = "IT Asset User"
AUDITOR = "IT Asset Auditor"
STAFF_ROLES = (MANAGER, TECHNICIAN, AUDITOR)

AVAILABLE = "Available"
IN_USE = "In use"
IN_REPAIR = "In repair"
RESERVED = "Reserved"
RETIRED = "Retired"
LOST = "Lost"
DISPOSED = "Disposed"

IN_SERVICE = (AVAILABLE, IN_USE, IN_REPAIR, RESERVED)
OUT_OF_SERVICE = (RETIRED, LOST, DISPOSED)

# Allocation "Assignment Status" values. Archived is the only returned status.
ACTIVE = "Active"
ARCHIVED = "Archived"
OPEN_ALLOCATION = (ACTIVE, RESERVED)

WIPE_METHODS = (
	"Clear (overwrite or factory reset)",
	"Purge (cryptographic erase)",
	"Destroy (physical destruction)",
)

# Allowed status changes. Anything else is refused by lifecycle.set_status.
TRANSITIONS = {
	AVAILABLE: {IN_USE, IN_REPAIR, RESERVED, RETIRED, LOST},
	IN_USE: {AVAILABLE, IN_REPAIR, RETIRED, LOST},
	IN_REPAIR: {AVAILABLE, IN_USE, RETIRED, LOST},
	RESERVED: {AVAILABLE, IN_USE, RETIRED, LOST},
	RETIRED: {DISPOSED, AVAILABLE},
	LOST: {AVAILABLE, DISPOSED},
	DISPOSED: set(),
}
