# ODA Assets: user guide

How to do the everyday jobs. For installation, settings and the import, see the [README](../README.md).

| You are | Read |
|---|---|
| Anyone who has ODA equipment | [Your own assets](#your-own-assets) |
| IT technician (role IT Asset User) | [Daily IT work](#daily-it-work) |
| IT manager (role IT Asset Manager) | Daily IT work, then [Manager tasks](#manager-tasks) |
| Auditor (role IT Asset Auditor) | [Audit and reports](#audit-and-reports) |

## Your own assets

When IT issues you an asset, you get an email. If you have a login, you also get an alert in the app.

1. Open the link in the message, or sign in and open **ODA Assets**. It starts on **My IT Assets**.
2. Check that the asset, serial number and accessories match what you received.
3. Select **Acknowledge Receipt**, read the terms and confirm.

Until you acknowledge, you get a reminder every few days. If something is wrong or missing, tell IT before you acknowledge.

You see only your own assets. If the page says nothing is issued to you but you do have equipment, ask IT to check that your login is linked to your Holder record.

If a device is lost or stolen, tell IT at once. IT records it in the app.

## Daily IT work

### How it fits together

- **Asset:** one device. **Holder:** one person. **Allocation:** one period in which a person holds a device.
- You never type a status or an owner. You use the buttons on the asset, and the app updates both and writes the history.
- The main action is a button of its own. The others are under **Actions**. You see only the actions that the asset's status allows.
- Save your changes before you use an action.

### Register an asset

1. Open **Assets** and add a new one.
2. Choose **Asset Type** and **Manufacturer**. The form then shows only the fields that this device needs. A mouse has no MAC address, for example.
3. Choose the **Tag Series**. Leave **Asset Tag** empty to take the next number, which is shown under the field. If the device already has a tag, type that tag.
4. Fill in the rest and save.

Furniture, network and other fixed equipment has a **Location** instead of an owner. It has no **Issue** button.

The asset starts as **Available**.

### Issue and return

| Job | Steps |
|---|---|
| Issue | Open an available asset, select **Issue**, choose the person, add accessories and condition |
| Hold for later | **Actions > Reserve**. Give a reason and, if you know it, the person |
| Issue a reserved asset | If it is reserved for a person, select **Issue**. If not, select **Release Reservation** first |
| Take back | Select **Return** and describe the condition |

If the person is not in the list, a manager must add them as a Holder first. People marked as Left cannot be chosen.

### Wipe before the next person

A returned device that stores data shows an orange message and cannot be issued. Wipe it, then select **Record Wipe** and enter the method and the evidence, such as a ticket number.

### Other actions

| Action | Use it when |
|---|---|
| Send to Repair | The device goes for repair. The owner stays the same |
| Back from Repair | It returns. Tick **Disk or mainboard was replaced** if that applies |
| Mark Verified | You have physically seen the device |
| Report Lost | It is lost or stolen. Add the helpdesk ticket if there is one |

### What each status means

| Status | Meaning |
|---|---|
| Available | In stock. It may still need a wipe |
| Reserved | Held for a person or a purpose |
| In use | Issued to someone |
| In repair | Away for repair |
| Lost | Reported lost or stolen |
| Retired | Out of service, still kept |
| Disposed | Gone for good. This cannot be undone |

## Manager tasks

### Add a person, or record that they left

1. Open **Holders**, add a new one and choose their login in **User**. The name and email are filled in from it.
2. If they have no login, leave **User** empty and type the name and email. Add the department if you like.
3. When they leave, set **Status** to **Left**. **Nobody else does this for you: the app is not connected to HR yet.**

If a leaver still has assets, you see a warning and the alert recipients get an email. Take each asset back with **Return**. To refuse the change until everything is back, turn on **Block Leaving While Assets Are Open** in Settings.

To load many people at once, see [Load the people list](../README.md#load-the-people-list).

### Take an asset out of service

1. **Actions > Retire**, with a reason.
2. When it leaves ODA, select **Dispose** and choose the method. A device that stored data also needs how the data was destroyed, and the evidence.

A lost asset can also be disposed of. If a lost or retired asset comes back, use **Actions > Return to Service**.

### Add a tag series or an asset type

1. Open **Types** and choose the type, or add a new one.
2. Under **Tag Series**, add a row with everything before the number, such as `ODA/MUM/CA/LT-`. The first row is the default.
3. Under **Fields on the asset form**, tick what this kind of device has.
4. Untick **Issued to People** for furniture and fixed equipment.

### Settings worth checking

| Setting | Effect |
|---|---|
| Alert Recipients | Who gets the weekly digest and the problem emails |
| Remind Holders to Acknowledge Every (Days) | 0 turns reminders off |
| Terms Shown to the Holder | The text people accept when they acknowledge |
| Default Accountable Owner | Set this before the SharePoint import |

## Audit and reports

| Open | To see |
|---|---|
| Fleet Summary | How many assets there are, by type and status. Managers and auditors only |
| Compliance Gaps | What needs attention, such as missing information or unacknowledged assets |
| Lifecycle | Warranty and end-of-life dates |
| Access Review | Who can see and change asset records. Managers and auditors only |
| Audit Log | Every change, with who made it and when. It cannot be edited |

To check that nobody has altered the audit log, open **Settings** and select **Check Integrity**. The app also checks this every day and emails the alert recipients if it finds a problem.

## Common problems

| Problem | What to do |
|---|---|
| There is no **Issue** button | Check the status. Record the wipe, or release the reservation. Fixed equipment is never issued |
| The menu shows only **My IT Assets** | Your login has no asset role. Ask your administrator |
| Someone cannot sign in to the desk | Their login needs at least one role with desk access. See [Roles](../README.md#roles) |
| No emails arrive | Outgoing email must be set up in Frappe. In-app alerts still work |
| "Save your changes first" | Save the form, then use the action again |
| An error says the audit key is missing | Stop, and restore the key. See [Keep the audit key safe](../README.md#keep-the-audit-key-safe) |
