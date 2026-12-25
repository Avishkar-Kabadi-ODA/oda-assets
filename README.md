# ODA Assets (`oda_assets`)

ODA's internal IT asset register, allocation tracker and audit log. It replaces the two SharePoint lists **IT Asset Inventory** and **IT Assets Allocations**.

It runs on Frappe alone, without ERPNext. It needs Frappe 16.68.0 or later, below 17, and was tested on 16.68.0, both by itself and next to ODA Marketing. It overrides no code of Frappe or of another app.

- **How to use it: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)**
- Build plan and what comes next: [docs/PLAN.md](docs/PLAN.md)
- Control mapping: [docs/ISO27001_A8_CONTROL_MATRIX.md](docs/ISO27001_A8_CONTROL_MATRIX.md)

## What replaces what

| SharePoint | ODA Assets | Difference |
|---|---|---|
| IT Asset Inventory | IT Asset | Status and Current Owner are set by actions and cannot be typed |
| IT Assets Allocations | IT Asset Allocation | One row per issue. Closed rows are read-only. One open row per asset, enforced by a unique index |
| Current Owner | IT Asset Holder | One record per person, matched by work email |
| Due Date | Warranty End Date | Renamed |
| Purchase Price 0 | Empty | Shown as a data gap, never as a free asset |
| 7 monitors not owned by ODA | "Owned by ODA" unticked | Stay in the register, left out of fleet figures |
| (none) | IT Asset Event | Append-only, hash-chained log of every change |

## Roles

| Role | Can do |
|---|---|
| IT Asset Manager | Everything, including holders, retire, dispose, prices, settings and import |
| IT Asset User | Register, issue, return, repair, wipe, verify, report lost. Does not see price or order number |
| IT Asset Auditor | Reads everything, including the audit log. Changes nothing |
| Everyone else with a desk login | Sees only their own assets, and acknowledges receipt. MAC address is masked |

System Manager alone gives no access to asset records. Assign one of the roles above.

"Everyone else" is Frappe's built-in `Desk User` role. It cannot be assigned by hand: Frappe gives it to every user who has at least one role with desk access. A person with no such role cannot open the desk, so they get alerts by email only. If they need a login just for this, create a role with **Desk Access** and no permissions, and give them that.

## Install

The repository is private, so sign in to GitHub first with an account that has access. Then get the code into your bench, once:

```bash
bench get-app https://github.com/Avishkar-Kabadi-ODA/oda-assets.git --branch version-0.0.2
```

Back up, then install it on a site:

```bash
bench --site <site> backup --with-files
bench --site <site> install-app oda_assets
```

On a site where the empty app was installed before it had any code, run `bench --site <site> migrate` instead. A one-time patch then adds the roles, types and default settings.

Restart the bench afterwards, so that the web and worker processes load the new code and the audit key.

**Rollback.** `bench --site <site> uninstall-app oda_assets` deletes all asset records. Take a backup first, and do this before removing the code.

## Keep the audit key safe

The audit log is signed with the app's own key, `oda_assets_audit_key` in `site_config.json`. Install creates it once. It does not depend on the site's `encryption_key`.

- **Back it up** with the database, but store it separately. Someone who has both could rewrite the log without a trace. `bench backup` copies `site_config.json` next to the database backup, so move that file elsewhere.
- **Moving or restoring to another site:** copy `oda_assets_audit_key` into the new site's `site_config.json` before running `migrate`. The log then checks out as before.
- **If the key is lost**, changes to assets, the integrity check and `migrate` stop with an error. The app never makes a new key while events exist, because a new key would make every old event look altered.

## Configure

1. **IT Asset Settings:** set Default Accountable Owner and Alert Recipients *before* the import, so every migrated asset gets an owner.
2. **Users:** give the three roles to named people.
3. **IT Asset Holder:** load the people list (next section).
4. **IT Asset Type:** check the tag series and the form fields of each type (see [Asset types and tags](#asset-types-and-tags)).
5. **Email Account:** set up outgoing email in Frappe. Without it, people get only the in-app alert.

## Asset types and tags

A tag is a series plus a number: `ODA/PUN/CA/LT-` and `050`. Each **IT Asset Type** has its own list of **Tag Series**, for example one per office. The first one is the default.

- **New device:** choose the type, then the series. Leave Asset Tag empty and the app takes the next free number.
- **Device that already has a tag:** type it. Any existing tag is accepted, also one that fits no series. A tag can be used only once.
- **Imports** keep every tag as it is. The SharePoint import also adds the series that it finds to the asset types, and numbering continues after the highest tag.

ODA's tag convention is set up on install:

| Group | Types and series |
|---|---|
| `ODA/PUN/CA/`, issued to people | Laptop LT, Laptop Power Adapter LPA, Monitor M, Keyboard-Mouse Combo KM, Wireless Mouse and Wired Mouse MS (one shared series), Headset HP, Docking Station DS, Speaker SP, Power Utilities PB |
| `ODA/PUN/IT/`, network and security equipment | Firewall FW, Network Switch SW, Wireless Access Point AP, Biometric Device BM, Camera SC |
| `ODA/PUN/OE/`, office equipment | Cupboard SU, Fan FN, Water Dispenser WD, Table WT, Glass Table GT, Chair CH, Workstation WS, Projector PJ, Fridge FR, Oven (none) |

**Oven has no series yet**, because the convention gives it WT, which Table already uses. Add a free one to the type before registering an oven.

The type also decides which fields the asset form shows:

| Type | Fields that others do not have |
|---|---|
| Laptop | MAC address, service tag (Dell), specifications, warranty (required), security baseline, classification, wipe |
| Monitor | Service tag (Dell), specifications |
| Docking Station | MAC address (optional), specifications |
| Power adapters and utilities | Specifications. The serial number is optional |
| Network and security equipment | Location, MAC address (optional), specifications, classification, wipe |
| Projector, fridge, oven, water dispenser | Location, specifications. Everything else is optional |
| Furniture and fans | Location. No serial number or warranty, and everything else is optional |

Network and office equipment has **Issued to People** unticked: it has a location instead of an owner, cannot be issued or reserved, and stays out of utilization. Tick it on the type to issue one, for example a projector.

Change this per type under **Fields on the asset form**. The server refuses a value that the type does not use. Values that came from SharePoint, or from before a type was changed, stay visible and are never removed.

New assets in bulk, outside SharePoint, can be loaded with Frappe's **Data Import** and document type **IT Asset**. They all start as Available.

## Load the people list

Use Frappe's **Data Import** with document type **IT Asset Holder**. The person who runs it needs System Manager (for the tool) and IT Asset Manager (for the records).

| Column | Notes |
|---|---|
| User | Their login, if they have one. It lets them see and acknowledge their assets. One holder per login |
| Full Name, Work Email | Taken from the login when User is filled in. Otherwise both are required. The email must be unique |
| Department | Text |
| Status | Active or Left |

When someone leaves, set their Holder to **Left**. Nothing does this automatically until Unity is connected. If they still hold assets, you see a warning and IT gets an email. A setting can block the change until everything is returned.

## Issue, reserve and acknowledge

- **Issue** tells the holder by email and in the app, with a link to acknowledge the asset. The alert goes out after the issue is saved, so a mail problem cannot undo it.
- **Reminders** repeat every 3 days until the holder acknowledges. Change this in IT Asset Settings; 0 turns them off. Allocations imported from SharePoint get no reminders, but the compliance report lists them.
- **Reserve** can name a person. The asset can then be issued to that person directly, and to nobody else until the reservation is released.
- **My IT Assets** in the menu shows each person what they hold.

## Migrate from SharePoint

1. In the Allocations list settings, open the `Current Owner` column and set **Show field** to the work email. Names alone are ambiguous (58 names, 59 emails). A separate `Current Owner Email` column works too.
2. Export both lists to Excel (`.xlsx`) or CSV with every column. Allocations must include `ID`. Excel keeps real dates, so prefer it.
3. **SharePoint Import > New:** attach both files as private, save, then **Dry Run**. Nothing is written.
4. Compare the figures with the current state note: 91 rows, 84 ODA assets, 69 in service, 51 in use, 75.0%. They will differ by whatever changed after 7 December 2026.
5. Fix the errors in SharePoint, export again, repeat until the status is **Ready**, then **Import**.
6. Make the SharePoint lists read-only the same day. Keep them until the next audit is over.

The import runs in one transaction, so it lands completely or not at all. Running it again skips assets that already exist.

| Blocks the import | Only warns |
|---|---|
| In use without an Active allocation, or the reverse | Archived without a Return Date |
| Two open allocations on one asset | Past owner with no Holder record (kept as text) |
| Active allocation whose owner is not found | Active owner whose Holder record is Left |
| Duplicate tag, serial, service tag or MAC | Invalid MAC (moved to Condition Notes) |
| Unreadable or future dates | Price 0 (treated as unknown) |
| Open allocation on a type that is not issued to people | |

`Scrapped` in SharePoint becomes `Disposed`.

## Rules the app enforces

- Return of a data-bearing asset sets **Wipe Pending**, which blocks re-issue until the wipe is recorded. Migrated stock is not flagged, because its history is unknown.
- New assets must have the fields that their type and manufacturer need. Migrated assets may keep old gaps, but a known value cannot be blanked.
- Disposal of a data-bearing asset needs a sanitisation method and evidence.
- An asset with history cannot be deleted. Allocations and audit events cannot be deleted by anyone through the app.

## Scheduled jobs

| When | Job |
|---|---|
| Daily 09:30 | Verifies the audit log and that every status matches its allocation. Emails only on a problem |
| Monday 09:45 | Digest: warranty, end of life, overdue returns, pending wipes, security gaps |
| Daily 10:00 | Reminds holders who have not acknowledged an asset |

## Tests

The tests write to the database. Run them only on an empty test site, never on one with real data:

```bash
bench --site <test-site> set-config allow_tests true
bench --site <test-site> run-tests --app oda_assets
```

## License

Proprietary. See [license.txt](license.txt).
