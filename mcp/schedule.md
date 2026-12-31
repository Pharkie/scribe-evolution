# Automations on your own device

Scribe Evolution accepts a finished message. Your phone or computer decides
when to create it and which information to use. A local print needs a reachable
printer. A Mac running the example below must be awake at delivery time.

## Send one slip from a phone

Open **Settings → Automations** on the printer and copy the print URL.
In Apple Shortcuts, prepare the text first. Add **Get Contents of URL**,
select POST, add your [access key](permissions.md) as `X-Scribe-Key` if the
board needs one, add the header `X-Scribe-Request` with value `1` and choose
a JSON request body. Set the text field `message` to the output variable.
A successful empty HTTP 200 means queued. It cannot confirm paper output.
Use a personal automation for specific times, for example 09:00 and 15:00
on workdays. Run this on a trusted local network. Direct HTTP calls are
independent of Codex permissions.

An agent with the local print grant can also preview and print the same text
through [MCP](README.md). For a remote contact use the separate MQTT
permission and a verified contact. The scheduler below only prints locally.

## Try the Mac scheduler

Create a Shortcut called **Desk Joke** that returns one short plain-text joke.
It can pick a random item from a list or ask your usual agent. Leave the
printing step out of this Shortcut. Check any provider costs before running.
From the project root with Node.js 22.7 or later, run

```sh
npm ci --prefix mcp
export SCRIBE_ALLOW_SHORTCUT=1
export SCRIBE_LISTENER_SHORTCUT='Desk Joke'
node mcp/schedule.js --preview
```

Preview invokes the source once and displays the layout without contacting
the printer. For a file instead, unset both variables and set
`SCRIBE_LISTENER_BRIEFING` to an absolute text file path. The file is read
afresh each time. See [other sources](listener.md).

After [connecting a profile](setup.md), review the selected printer and
grant local printing if desired. This also enables local printing for other
agents using this profile. The following example runs in the foreground
for up to eight hours. The first joke arrives after a random 120–240 minutes.
Each accepted slip starts a fresh random delay.

```sh
node mcp/setup.js show
node mcp/setup.js allow local
node mcp/schedule.js --run random 8
```

For a workday reminder, create **Workday Note** with a prompt such as
“Look at my next meeting and open tasks. Suggest one helpful action in two
lines. Omit names and meeting details.” Start this example at 09:00 for one
slip around 15:00. A longer run repeats every six hours.

```sh
SCRIBE_LISTENER_SHORTCUT='Workday Note' node mcp/schedule.js --run six-hour 9
```

Allow 5–24 hours for random mode or 7–24 hours for six-hour mode. The runner
exits when no more slips fit before expiry. Stop with Ctrl-C. A changed
profile stops future sends. Missed slots over a minute late are skipped.
A failure stops the run without an automatic retry. Check the request ID
before resending if delivery is uncertain. The runner installs no background
service and keeps no prompt or text in its action history.

## Moving from Unbidden Ink

Update firmware and web assets together. On-board schedules stop, old
Unbidden Ink button actions become None and the old AI endpoints disappear.
Set a gesture to Agent Event to [trigger a host routine](listener.md).
Managed profiles ignore the retired `paid` permission. Remove it manually
from any standalone `SCRIBE_ALLOW` list.

The upgrade leaves retired NVS entries untouched. It does not erase old
provider credentials or remove them from private build files or backups.
Revoke any provider key dedicated to the old feature if it is no longer
needed. An older firmware image could read old settings again.
