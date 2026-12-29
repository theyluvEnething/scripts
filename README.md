# scripts

My own command-line tools for the Windows PC and the Mac: local ports, Wake-on-LAN,
every way from the Mac into the PCs, battery logging, and small fixes for whatever
each system lacks. Tools that run on both systems live in `shared/`, everything
tied to one system in `windows/` or `macos/`.

## Install

On Windows, add `windows\bin` to your user `PATH`. The tools need Python 3.11 or
later and nothing beyond its standard library.

On macOS, add `macos/bin` to your `PATH` (mac-setup's `.zshrc` does this). Each
launcher runs its tool with `uv run --project shared`, so the first run creates
`shared/.venv` from `shared/pyproject.toml` and nothing goes into the system
Python.

Then run any command by name (e.g. `ports`, `show-port 5000`). `scripts` lists them all.

## Layout

```
shared/          Python tools that run on Windows and macOS, one .py per command
shared/run.py    the Windows runner every .bat launcher calls
shared/utilkit/  shared library imported by every tool
shared/tests/    unit tests
windows/         Windows-only tools: admin, app-profile, restart-fortnite, t3-pair
windows/bin/     .bat launchers, the folder Windows has on PATH
macos/run        the macOS runner every launcher calls
macos/power-log/ logs battery drain and the apps behind it every 5 minutes
macos/pc/        pc, every way from the Mac into the Windows PC
macos/record/    record, the Mac's microphone recorder
macos/bin/       launchers, the folder the Mac has on PATH
```

Every launcher is the same line and passes its own file name to its platform's runner, so a
new command needs only its tool file and a copy of any launcher named after it.

## Usage counts

The runners add a line to a per-machine log for every run before starting the command:
`~/.local/state/scripts/usage.tsv` on the Mac, `%LOCALAPPDATA%\scripts\usage.tsv` on Windows.
Each line holds the time, the command, the subcommand for `pc` and `vienna` (no other
arguments), and whether a person typed it (`terminal`) or an agent or program ran it (`script`).

| Command | Description |
| --- | --- |
| `scripts` | List every command on this machine with its runs, how many you typed, its last run and what it does. Also the index when a name slips your mind. |
| `scripts --all` | The same for the Mac plus the Windows PCs over SSH (`pc`, `vienna`); a PC that does not answer is skipped. |

## Commands

### Ports

| Command | Description |
| --- | --- |
| `ports` | List every listening TCP port with the process that owns it and its executable. |
| `show-port <PORT>` | Show what is listening on a port, with its memory, CPU, threads and uptime (read-only). Alias: `check-port`. |
| `stop-port <PORT>` | Stop whatever owns a port and report it. `--dry-run` to preview. |

Port lookups use PowerShell (`Get-NetTCPConnection`) on Windows and `ss` or `lsof` with `ps` on
the Mac, so the tools work the same from `cmd`, PowerShell or a Unix terminal. On the Mac
`stop-port` asks the process to quit, so a server can close its files, and force-kills it only
if it is still running after 3 seconds; it says which it did. Windows force-stops at once.

### Wake-on-LAN

| Command | Description |
| --- | --- |
| `wake <NAME\|MAC>` | Turn on a sleeping or shut-down computer on the same network. |

Names go in `~/.config/utilkit/config.toml` as a `[wake]` table, e.g. `pc = "34:5a:60:57:c2:e6"`.
The target needs Wake-on-LAN enabled in its BIOS and network adapter, and the packet only
reaches the local network, so from outside home a device there has to send it.

### The Windows PC (macOS)

| Command | Description |
| --- | --- |
| `pc` | Open PowerShell on the PC (`ssh pc`). |
| `pc status` | Check every way in: Tailscale's path and latency, SSH, T3 Code and the days left on the Mac's T3 pairing, Sunshine and the PC's monitors, RustDesk. Exits 1 if anything needs attention. |
| `pc screen` | Stream the PC's desktop to Moonlight: 1080p 120 FPS on the home LAN, 1080p 60 FPS direct over the internet, 720p 30 FPS through a Tailscale relay. |
| `pc rustdesk` | Connect to the PC with RustDesk: the main PC over Tailscale, the Vienna PC by its RustDesk ID. |
| `pc wake` | Same as `wake pc`. |
| `pc get <file>` | Copy a file from the PC (`~\` is the PC user's home) to `~/.cache/pc-edit/` and print the copy's path, so Mac tools can edit it. Bytes, line endings and non-ASCII paths come through unchanged. |
| `pc put <copy>` | Show the diff and write an edited copy back to the PC. Refuses, writing nothing, if the PC's file changed since `pc get`. |
| `ssh pc t3-pair` | Print a fresh T3 Code pairing link for the Mac, valid for 30 minutes and good once. Use it when `pc status` says the pairing has ended, and paste the link into T3's Settings, Connections, Add environment. `\| pbcopy` puts it on the clipboard. `--label` and `--ttl` change its name and lifetime. Runs on the PC. |

Everything runs over Tailscale and `ssh pc`; the setup itself lives in mac-setup (README, "The
Windows PC") and new-pc-setup (`scripts/remote-access.ps1`).

### App profiles (Windows)

| Command | Description |
| --- | --- |
| `app-profile add claude Work` | Add "Claude - Work" to the Start menu: the same app with its own sign-in and data. `chatgpt` works too. |
| `app-profile rename claude Work Studio` | Change the name. Sign-in and chats stay. |
| `app-profile sync claude Work` | Close that app, copy my settings and chat list from the first profile, and open it again. Sign in there first. Permission modes are not copied. |
| `app-profile remove claude Studio` | Take the entry away. Its data stays in `~/AppProfiles`. |
| `app-profile list` | Show every profile. |

### Recording (macOS)

| Command | Description |
| --- | --- |
| `record [FILE.m4a]` | Record the microphone, with no time limit, until Ctrl-C or until the lid closes. The default file is `~/Files/Recording <date> <time>.m4a`. |

Closing the lid ends the recording even when something such as Awake keeps the Mac running.
After 15 seconds without any sound it warns and keeps recording; a file that is silent to the end
makes it exit 1.
Needs `ffmpeg`.

### Windows

| Command | Description |
| --- | --- |
| `admin` | Open an elevated Command Prompt in the current directory. |

### Fortnite / UEFN

| Command | Description |
| --- | --- |
| `restart-fortnite` | Close every leftover `EpicWebHelper.exe`. `--dry-run` to preview. |

A crashed UEFN session leaves its `EpicWebHelper.exe` processes running, which
blocks the next launch until they are ended by hand in Task Manager.
`restart-fortnite` ends them the same way — a polite close, then a terminate for
anything that ignores it — so the editor can be started fresh. Windows only.

### power-log (macOS)

`macos/power-log/install.sh` runs `power-log` every 5 minutes through a
LaunchAgent. Each run adds a line to `~/Library/Logs/power-log.log` with the
battery percentage, the battery's raw charge in mAh, its power in watts
(negative while discharging), charger, lid and lid sleep, and the eight apps
with the highest Energy Impact at that moment, as Activity Monitor shows it, by full name. A gap between
lines means the Mac slept. The log keeps about 1–2 MB. `install.sh
--uninstall` removes it.

## Architecture

Shared logic lives in `shared/utilkit/` so the tools don't duplicate it:

- `config.py`: reads `~/.config/utilkit/config.toml`.
- `ports.py` / `platform_ps.py`: port lookup and process control per platform.
- `ui.py`: shared colors, tables and cards, with an ASCII fallback on legacy consoles.
- `usage.py`: writes and reads the usage log.

## Tests

```
python -m unittest discover -s shared/tests                                  # Windows
uv run --project shared python -m unittest discover -s shared/tests          # macOS
```

## Disclaimer

`stop-port` and `restart-fortnite` stop processes without asking; use `--dry-run`
first if unsure.
