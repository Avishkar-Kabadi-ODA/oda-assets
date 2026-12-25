# ISO/IEC 27001:2022, Annex A.8 technological controls: `oda_assets`

All 34 controls are listed, with who has to meet each one. **No application can meet all of them alone**: web filtering, network segregation and clock synchronisation belong to devices, networks and servers. ISO 27001 does not ask for that either. It asks for each control to be applied or justified in the Statement of Applicability (clause 6.1.3).

This is input to that statement, not a certificate. The items under "Still to do" were not checked on the live server.

## Weaker than in the ERPNext version

The app no longer reads ERPNext's Employee record. Until Unity is connected (Phase 5 of [the plan](PLAN.md)), two controls depend on a person:

| Control | What changed | What to do until then |
|---|---|---|
| A.5.11 Return of assets | HR marking an Employee as Left used to start the return check. Now an IT Asset Manager has to mark the Holder as Left | Add this step to the exit checklist, and compare the Holder list with HR every month |
| A.5.18 Access rights | The Access Review flags a user who has left only if their Holder record says so | The same monthly comparison, and disable the login on the last day |

Every other control below is met as before, or better.

**Who:** **App** = enforced by this app. **Evidence** = the app records the proof, but something else does the work. **Platform** = the server, image or pipeline that the app runs on. **Org** = company policy or tooling.

| Control | Who | What the app does | Still to do outside the app |
|---|---|---|---|
| A.8.1 User endpoint devices | App, Evidence | Register, custody and acknowledgement for each laptop. Records encryption, malware protection, device management and screen lock. Lost-device alert | Enforce the settings with device management (for example Intune) |
| A.8.2 Privileged access rights | App | Separate Manager, User and Auditor roles. System Manager alone sees no asset records. Access Review report | Run the Access Review every quarter and keep the export. Limit Administrator and server access |
| A.8.3 Information access restriction | App | People without an asset role see only their own assets, on every API. Price and order number are limited to Manager and Auditor | None |
| A.8.4 Access to source code | Platform | None | Private repository, branch protection, one review for each change |
| A.8.5 Secure authentication | Platform | Refuses anonymous access. Access Review flags a site without two-factor login | Turn on two-factor login, or Microsoft sign-in with MFA, for the three asset roles |
| A.8.6 Capacity management | Platform | Small load: about 100 assets and a few hundred events a year | Azure alerts on disk, CPU and memory |
| A.8.7 Protection against malware | Evidence | Records status for each laptop and reports gaps. Import accepts only .xlsx and .csv, up to 10 MB | Endpoint protection on laptops and the VM |
| A.8.8 Technical vulnerabilities | Evidence, Platform | Last Patched On for each laptop, reported when older than the limit. No third-party runtime packages in the app | Monthly Frappe and image updates. Scan the image in the registry |
| A.8.9 Configuration management | Evidence, Platform | Security baseline for each laptop, with the date checked. App configuration is in version control | Keep compose, Nginx and image versions in version control |
| A.8.10 Information deletion | App | Blocks re-issue until a wipe is recorded. Blocks disposal without a sanitisation method and evidence | Decide how long to keep allocations of people who left. The app keeps them indefinitely |
| A.8.11 Data masking | App | MAC address is masked for people without an asset role. Price and order number are hidden from them and from technicians | None |
| A.8.12 Data leakage prevention | App, Org | Technicians and people without an asset role cannot export. Import files must be private | Company DLP rules for email and USB |
| A.8.13 Information backup | Platform | None | Daily backup with files, copied off the VM and encrypted. Test a restore every quarter. Keep `site_config.json`, which holds the audit key, apart from the database backup |
| A.8.14 Redundancy | Platform | None | Record the single server and its nightly shutdown as an accepted risk, or define a recovery time |
| A.8.15 Logging | App, Platform | Append-only log: who, what, when, before and after. Chained hashes reveal edits, gaps and removals. The log still checks out after a move to another site with the same key | Copy logs off the VM (for example to Azure Blob with immutability). Set how long to keep them |
| A.8.16 Monitoring activities | App, Platform | Daily integrity check with email on failure, also when the audit key is missing. Weekly gap digest | Azure Monitor and Nginx alerts. Review failed logins |
| A.8.17 Clock synchronisation | Platform | Audit events are stored in UTC | Confirm time sync on the VM: `timedatectl` |
| A.8.18 Privileged utility programs | Platform | The daily check reveals direct database edits to audit events and to allocation status | Limit `bench console`, System Console and database access. Server Scripts only for administrators |
| A.8.19 Installation of software | Platform, Org | Installed only through the image, never on the live server | Software allow-list on laptops |
| A.8.20 Networks security | Platform | None | Network security group: only 443 from outside. SSH from known addresses |
| A.8.21 Security of network services | Platform | None | TLS 1.2 or later and HSTS in Nginx. Watch certificate expiry |
| A.8.22 Segregation of networks | Platform | None | MariaDB and Redis stay on the internal Docker network, with no published ports |
| A.8.23 Web filtering | Org | Not applicable to an application | Filter on laptops or the office network |
| A.8.24 Use of cryptography | App, Platform | HMAC-SHA-256 on the audit log, with a random 256-bit key of the app's own. The key is never logged or shown, and never replaced while events exist. Records disk encryption for each laptop | Azure disk encryption. Store `oda_assets_audit_key` in Key Vault |
| A.8.25 Secure development life cycle | Platform | Tests, lint and security scan ship with the code (`.github/workflows/ci.yml`) | Make both CI jobs required on `main` |
| A.8.26 Application security requirements | App | This table and the rules in the README are the requirements. Tests cover the main ones | Approve them when you update the Statement of Applicability |
| A.8.27 Secure architecture | App | Checks run on the server, not in the browser. One code path for status changes. Least privilege. Unique index behind the main rule | None |
| A.8.28 Secure coding | App | Parameterised queries, escaped output, typed inputs, POST-only actions. Checked with Ruff and Frappe's Semgrep rules | Keep the CI gate on |
| A.8.29 Security testing | App, Platform | Automated tests for access, tampering, concurrency limits and input handling | Include the app in the yearly penetration test |
| A.8.30 Outsourced development | Org | Not applicable while the app is developed in-house | Record the exclusion. If code was written with an AI assistant, review it like any other contribution |
| A.8.31 Separate environments | Platform | Tests refuse to run unless a site allows them | Keep a test site apart from the live one |
| A.8.32 Change management | App, Platform | Every record change is logged. Versioned releases with a rollback path | A ticket and an approval for each deployment |
| A.8.33 Test information | App | Tests use made-up people and devices only | Anonymise people when you copy production to a test site |
| A.8.34 Audit testing | App | Read-only Auditor role | Give auditors that role, never Administrator |

## Asset controls outside A.8 that the app also covers

An auditor will ask about these first, because they are about the asset register itself.

| Control | How |
|---|---|
| A.5.9 Inventory of assets | Complete register, accountable owner, physical verification interval, data gap report |
| A.5.10 Acceptable use | The holder is told about each asset by email and in the app, is reminded until they respond, and accepts the terms. The accepted text goes into the audit log. Allocations imported from SharePoint are not reminded, only reported |
| A.5.11 Return of assets | Warning and email, or block, when a holder is marked Left with assets still open. See the note at the top |
| A.5.12 Classification | Classification field on each asset, with a gap report |
| A.5.18 Access rights | Access Review report |
| A.5.24 Incident management | Lost asset: immediate alert and incident reference |
| A.5.33 Protection of records | Closed allocations and audit events cannot be edited or deleted in the app |
| A.7.14 Secure disposal or re-use | Wipe before re-issue, evidence before disposal |

## Evidence for the auditor

| Question | Where |
|---|---|
| Show me the inventory | IT Asset list, export |
| Who had this laptop in May? | IT Asset > History > IT Asset Allocation |
| How do you know the log is genuine? | IT Asset Settings > Check Integrity |
| Which laptops are not compliant? | IT Asset Compliance Gaps |
| Who can change these records? | IT Asset Access Review |
| How do you dispose of devices? | IT Asset, status Disposed, Retirement and Disposal tab |
