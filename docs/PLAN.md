# ODA IT Assets: build plan

Checked on 25 December 2026 against version 1.0.0 of the original, ERPNext-based app.

**Status on 25 December 2026: phases 1 to 3 are built and tested on throwaway sites. In phase 4 only the private
repository exists. Phase 5 has not started.**
Nothing has been applied to a live site.

**Goal:** an internal app to track ODA's IT assets. It runs on Frappe alone, without ERPNext, and
can connect to Unity (ODA's ERPNext site) later without being rebuilt.

## Where the app stood

Most of it was built already, so this plan changed the existing app instead of starting again.

| Already working | |
|---|---|
| Asset register | Types, manufacturers, automatic tags, duplicate checks, missing-data flags |
| Life of an asset | Issue, return, reserve, repair, wipe, verify, lost, retire, dispose |
| History | One record per issue, and an audit log that shows if someone altered it |
| Access | Manager, technician and auditor roles. Employees see only their own assets |
| Reports | Fleet summary, compliance gaps, lifecycle, access review |
| SharePoint import | Dry run first, then everything or nothing |

### What was tested before the work began

| Test | Result |
|---|---|
| The app's 24 tests, on Frappe 16.68.0 with ERPNext 16.64.1 | All pass |
| Install on Frappe alone, with the ERPNext requirement removed | Installs. Registering and reserving work |
| Issue, import, compliance report and employee access on Frappe alone | Fail: there is no Employee list |
| App menu on Frappe 16.68 | Missing: the app uses a menu format that this version no longer reads |
| Audit log checked with another site's key | Every asset is reported as altered |

No screens were tested in a browser, and no real SharePoint export was used.

## Main decision: our own people list instead of ERPNext

The app does not use ERPNext's Asset module. It needs ERPNext only for the Employee record: who holds
an asset, whether they have left, and which login is theirs.

A small record of our own, **IT Asset Holder**, replaces it:

| Field | Use |
|---|---|
| Full name, department | Shown on assets and reports |
| Work email (unique) | Matches people in the SharePoint import, and later in Unity |
| User | Their login, so they can see and acknowledge their assets. Optional. Fills in the name and email |
| Status: Active, Left | Stops new issues to people who have left, and starts the return check |

Assets always point to a Holder, with or without Unity. Connecting Unity then only means keeping this
list up to date. Asset records, history and reports stay as they are.

## Phase 1: remove ERPNext (done)

1. Add IT Asset Holder and allow it to be loaded from a spreadsheet.
2. Point assets and allocations at Holder. Rename the `employee` fields to `holder` now, while there is
   no live data.
3. Replace the Employee lookups in permissions, issue, acknowledgement, import, reports and exit checks.
   The dependency is in 12 files.
4. Give employee access through Frappe's standard `Desk User` role, still limited to their own records.
5. Move the leaver warning, email and optional block from Employee to Holder.
6. Remove ERPNext from `hooks.py`, `pyproject.toml`, the CI job and the README.

**Done when:** the app installs on a site with only Frappe, and all tests pass there.

## Phase 2: match the current Frappe version (done)

1. Replace the old menu and desktop icon files with the current format, as in ODA Marketing.
2. Require the Frappe version that was tested.
3. Check each form, action and report in a browser, once per role.

**Done when:** each role can do its work from the menu.

## Phase 3: fix the gaps found in the review (done)

| Gap | Change |
|---|---|
| Nobody tells the employee that an asset was issued to them. They have to find and acknowledge it alone | Send an email and an in-app alert with a link. Remind them if they do not respond |
| Employees have no menu entry for their assets | Add a "My IT Assets" page |
| A reserved asset must be released before it can be issued, even to the person it is held for | Allow issue directly from Reserved to that person |
| The reserve popup does not ask who the asset is for | Add the person as an optional field |
| The audit log depends on the site's own encryption key, so moving to Unity would make it look altered | Give the app its own key, stored in the site config. **Do this before any real data is added** |

**Done when:** each change has a test, and the audit log still checks out after a restore to a second
site with the same app key.

### Decisions made while building

| Subject | Decision |
|---|---|
| Alert timing | A background job sends it after the issue is saved. If it is lost, the daily reminder catches up |
| Reminders | Every 3 days, one email per person. The interval is a setting. Imported allocations are left out |
| Issue from Reserved | Closes the reservation row and opens a new one, so there is still one row per issue |
| Missing audit key | Changes, the integrity check and `migrate` stop with an error. No new key is made while events exist |
| Desk User | Frappe gives it only to users with a role that has desk access. A holder with no such role gets email without a link, and saving the Holder shows a warning |
| App tile | Opens My IT Assets, the one page every role may open. The dock icon opens the dashboard for asset staff |
| Employee ID | Left out until Unity is connected, because nobody should have to type it |
| Tag series | A list per asset type instead of one prefix. ODA's tag convention is the starting list. Any existing tag is accepted, and imports add the series they find |
| Fixed equipment | Furniture and network equipment has a location, is not issued and stays out of utilization |
| Asset form | Shows only the fields that the type uses. The type holds the options, and the server enforces them |
| Access Review report | Returned an error for managers and auditors in the original. Fixed |

## Phase 4: go live

1. Put the code in a private repository (done), and make the CI checks required on `main`.
2. Add the app to the Docker image, next to ODA Marketing.
3. Load the people list with Data Import, then dry-run the two SharePoint exports. Fix errors in SharePoint and repeat.
4. Let IT try it on a test site with a copy of the data.
5. Import on the live site, make the SharePoint lists read-only and back up the database, files and
   `site_config.json`.

**Done when:** the totals match SharePoint, and one asset of each type has been checked by hand.

## Phase 5: connect Unity

| Option | How it works | When to choose it |
|---|---|---|
| **A. Install the app in Unity** (recommended) | Move the asset data and the app's audit key to the Unity site. When HR changes an Employee, the Holder updates at once | ODA wants one site and one login |
| **B. Keep separate sites** | A scheduled job reads employees from Unity's API with a read-only account | Unity must not carry extra apps |

Steps for both:

1. Add the employee ID to the Holder. It is filled from Frappe HR when a User is chosen (Employee has the same
   User), together with department and status. Match existing Holders to Employees by work
   email. List anyone who does not match, for a person to fix.
2. Unity then owns name, department and status, and those fields become read-only here.
3. When HR marks someone as Left, the existing return check and alert run. Blocking the exit until assets
   are returned is possible only with option A.
4. Rehearse on a copy of Unity, including the way back.

The version difference must be settled first. The original README said Unity runs Frappe 16.25.0, while
this app and ODA Marketing need 16.68 or later, and the menu format differs between the two.

## Left out on purpose

- **Accounting:** depreciation, purchase orders and invoices. ERPNext's Asset module does this, and
  finance can use it separately in Unity if they need it.
- **Possible later:** equipment requests, QR labels, repair costs and vendors, software licences.

## Decisions needed

| # | Question | Suggested answer | Needed before |
|---|---|---|---|
| 1 | Where will it run first? | On the same Frappe site as ODA Marketing | Phase 4 |
| 2 | Which Frappe version does Unity run now, and when will it be upgraded? | Upgrade Unity before connecting | Phase 5 |
| 3 | Who supplies the first people list? | HR export: name, work email, department, status | Phase 4 |
| 4 | Who are the IT manager, technicians and auditor? | Named people, with a different person as auditor | Phase 4 |
| 5 | Should an exit be blocked while assets are still out? | Start with a warning | Phase 4 |

Phases 1 to 3 needed none of these answers.
