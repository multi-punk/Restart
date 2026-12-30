# Restart

An Endstone plugin that schedules clean server restarts. The server process does
not restart itself: `server.shutdown()` performs a clean shutdown, so configure
an external supervisor (for example systemd or a container restart policy) to
start it again.

## Configuration

On enable, Endstone's `save_default_config()` installs the packaged defaults as
`<plugin data folder>/config.toml` when that file does not already exist. The
plugin reads and validates this TOML on enable. Existing TOML always takes
precedence and is never overwritten.

If `config.toml` is absent, the plugin automatically migrates the first legacy
JSON file found at `<plugin data folder>/conf.json`, then
`plugins/configuration/restart/conf.json` relative to the server working
directory. Existing values (including nested values) are retained, absent keys
are filled from defaults, and the source JSON is left untouched. Invalid
configuration causes startup to fail with a descriptive error; settings are
not silently reset. A legacy `sound: null` becomes `sound = ""`; both disable
the notification sound.

```toml
sound = ""
interval = 7200 # seconds between automatic restarts

[messages]
kick = "Kick!"

[messages.restart]
count = 10
delay = 1 # seconds between restart broadcasts
text = "Restart!"

[vote]
voted = "Voted for {type}"
start = "Starting restart"
delay = "Restart was delayed"
notification = "Restart notification"

[night]
start = "23:00"
end = "05:00"

[toast]
title = "Restart"
message = "Restart in {minutes}"

[hub]
ip = "127.0.0.1"
port = 25565
```

`interval` must be positive finite seconds; `messages.restart.count` a positive
integer; `messages.restart.delay` nonnegative finite seconds; `hub.port` an
integer from 1 through 65535. Night times must use valid 24-hour `HH:MM`
format. Nighttime uses server-local time and supports ranges crossing midnight.
Equal start and end times disable the night window.
Automatic restart initiation is suppressed during the configured night window;
an already-started countdown continues, and an operator may manually start one
at any time.

## Commands

- `/reboot start` — operator (or console) starts a clean shutdown countdown.
- `/reboot yes` and `/reboot no` — players vote during the one-minute vote.

`/restart` works as an alias only on Endstone 0.11.16 and older. Endstone 0.11.17
added its own console-only `/restart`, which plugins cannot replace.

Undecided online players count as yes; a tie passes. A majority of no votes
postpones the restart, resets votes and starts a fresh automatic interval.
Repeated starts do not create duplicate countdowns.
