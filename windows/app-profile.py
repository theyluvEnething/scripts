#!/usr/bin/env python3
"""app-profile: extra Claude and ChatGPT apps in the Start menu, each with its own sign-in.

    app-profile add claude Work       adds "Claude - Work"
    app-profile add chatgpt 2         adds "ChatGPT - 2"
    app-profile rename claude 2 Work
    app-profile sync claude 2         closes it, copies my settings from the first profile, reopens it
    app-profile list
    app-profile remove claude Work    takes the entry away and keeps its data

The entry "Claude" or "ChatGPT" that the Store made stays the first profile. Data lies in
~/AppProfiles, outside AppData, because Windows shows a Store app a private copy of AppData.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tomllib
from contextlib import closing
from pathlib import Path

from utilkit import ui

ROOT = Path.home() / "AppProfiles"
MENU = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
ALIASES = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps"
CODEX = Path.home() / ".codex"
# alias: the Store's launch command, whose path stays the same when the app updates.
APPS = {
    "claude": {"title": "Claude", "alias": "claude-desktop.exe", "package": "Claude",
               "icon": "assets/Square44x44Logo.targetsize-256_altform-unplated.png"},
    "chatgpt": {"title": "ChatGPT", "alias": "chatgpt-desktop.exe", "package": "OpenAI.Codex",
                "icon": "app/resources/icon-chatgpt.ico"},
}
# The ChatGPT app writes these itself, with paths into the profile they belong to.
OWN_TABLES = re.compile(r"\[(mcp_servers\.node_repl|marketplaces\.openai-bundled)[\].]")


CLAUDE_SWITCHES = ("chicagoEnabled", "coworkBrowserToolsEnabled", "coworkPreferredBrowser",
                   "coworkScheduledTasksEnabled", "ccdScheduledTasksEnabled", "coworkWebSearchEnabled",
                   "sidebarMode")
CLAUDE_BASICS = ("locale", "terminalCliPowerShellPath", "bootFrameLayout")
# Permission modes stay a choice made inside each app, and the others describe one window.
CLAUDE_PRIVATE = re.compile(r"permission|auto-entry-warning|denial|paneStore|serene|goblet|mitten|ultrathink")
CHATGPT_SETTINGS = ("appearance-accents", "app-shell-bottom-panel-launcher-visible",
                    "composer-auto-context-enabled", "composer-model-picker-selection-mode-v1",
                    "composer-recent-model-configurations-v1", "electron:window-zoom",
                    "home-composer-mode-v1", "sidebar-collapsed-sections-v1",
                    "unified-floating-composer-dock-position-v1")


def powershell(script, **values):
    run = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                         env={**os.environ, **values}, capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError(run.stderr.strip())
    return run.stdout.strip()


def profiles(app):
    """Name and folder of each profile. The name can change, the folder never does."""
    found = {}
    for marker in sorted((ROOT / app).glob("*/name.txt")):
        found[marker.read_text(encoding="utf-8")] = marker.parent
    return found


def shortcut(app, name):
    return MENU / f"{APPS[app]['title']} - {name}.lnk"


def write_icon(app, target):
    package = powershell("(Get-AppxPackage $env:PACKAGE).InstallLocation", PACKAGE=APPS[app]["package"])
    source = Path(package) / APPS[app]["icon"]
    data = source.read_bytes()
    if source.suffix == ".png":
        # An .ico may hold a PNG as it is, after a header; 0 stands for 256 pixels.
        data = struct.pack("<3H4B2H2I", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(data), 22) + data
    target.write_bytes(data)


def codex_settings(text):
    """config.toml as the part I set and the part the app wrote for its own profile."""
    mine, own, skip = [], [], False
    for line in text.splitlines(keepends=True):
        if line.startswith("["):
            skip = bool(OWN_TABLES.match(line))
        if line.startswith("notify"):
            own.insert(0, line)
        else:
            (own if skip else mine).append(line)
    return "".join(mine), "".join(own)


def sync_codex(home):
    """Codex settings, browser and computer-use rules; instructions and skills are shared."""
    home.mkdir(exist_ok=True)
    target = home / "config.toml"
    mine, _ = codex_settings((CODEX / "config.toml").read_text(encoding="utf-8"))
    own = codex_settings(target.read_text(encoding="utf-8"))[1] if target.exists() else ""
    notify = own.splitlines(keepends=True)[0] if own.startswith("notify") else ""
    merged = notify + mine.rstrip() + "\n\n" + own[len(notify):]
    tomllib.loads(merged)
    target.write_text(merged, encoding="utf-8")
    for shared in ("AGENTS.md", "skills", "agents", "rules"):
        if (CODEX / shared).exists() and not os.path.lexists(home / shared):
            (home / shared).symlink_to(CODEX / shared, target_is_directory=(CODEX / shared).is_dir())
    for name in ("browser/config.toml", "computer-use/config.toml"):
        if (CODEX / name).exists():
            (home / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(CODEX / name, home / name)
    # The Windows sandbox has one pair of users for the whole computer. A second setup would give
    # them new passwords, so every profile uses the finished one.
    for name in (".sandbox/setup_marker.json", ".sandbox-secrets/sandbox_users.json", "cap_sid"):
        if (CODEX / name).exists():
            (home / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(CODEX / name, home / name)
    if (home / ".sandbox-secrets").exists():
        powershell("Get-Acl -LiteralPath $env:FROM | Set-Acl -LiteralPath $env:TO",
                   FROM=str(CODEX / ".sandbox-secrets"), TO=str(home / ".sandbox-secrets"))


def sync_chatgpt(folder):
    sync_codex(folder / "codex")
    store = ".codex-global-state.sqlite"
    if not (folder / "codex" / store).exists():
        return "Codex settings. Sign in there and run sync again for the look of the app"
    owner = "select value from settings where scope='global' and key='electron-renderer-content-owner'"
    with closing(sqlite3.connect(f"{(CODEX / store).as_uri()}?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(folder / "codex" / store)) as target, target:
        first, second = source.execute(owner).fetchone(), target.execute(owner).fetchone()
        if not first or not second:
            return "Codex settings. Sign in there and run sync again for the look of the app"
        scope = "electron-owner-atoms:"
        marks = ",".join("?" * len(CHATGPT_SETTINGS))
        rows = source.execute(f"select key, value from settings where scope=? and key in ({marks})",
                              (scope + json.loads(first[0]), *CHATGPT_SETTINGS)).fetchall()
        target.executemany("insert or replace into settings values (?, ?, ?)",
                           [(scope + json.loads(second[0]), key, value) for key, value in rows])
    return f"Codex settings and {len(rows)} app settings"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def claude_account(data):
    basics = read_json(data / "config.json")
    return basics.get("lastKnownAccountUuid"), basics.get("lastActiveOrgUuid")


def sync_claude(folder):
    """Switches, sidebar and chat list. Claude Code's own settings, MCP servers, plugins, skills
    and transcripts are in ~/.claude, which every profile reads."""
    data = folder / "data"
    main = next((Path(os.environ["LOCALAPPDATA"]) / "Claude-Data").glob("claude_*"))
    old, new = claude_account(main), claude_account(data)
    if not all(new):
        ui.error("Sign in there first, then run sync again.")
        sys.exit(1)

    basics, source = read_json(data / "config.json"), read_json(main / "config.json")
    basics.update({key: source[key] for key in CLAUDE_BASICS if key in source})
    write_json(data / "config.json", basics)

    settings = read_json(data / "claude_desktop_config.json")
    source = read_json(main / "claude_desktop_config.json")
    if "mcpServers" in source:
        settings["mcpServers"] = source["mcpServers"]
    mine, theirs = source["preferences"], settings.setdefault("preferences", {})
    theirs.update({key: mine[key] for key in CLAUDE_SWITCHES if key in mine})
    sidebar = theirs.setdefault("epitaxyPrefs", {})
    for key, value in mine.get("epitaxyPrefs", {}).items():
        if CLAUDE_PRIVATE.search(key):
            continue
        if key == "dframe-code-sections":
            if "/".join(old) in value:
                sidebar[key] = {**sidebar.get(key, {}), "/".join(new): value["/".join(old)]}
        elif old[0] in key:
            sidebar[key.replace(old[0], new[0]).replace(old[1], new[1])] = value
        elif not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", key):
            sidebar[key] = value
    write_json(data / "claude_desktop_config.json", settings)

    chats = data / "claude-code-sessions" / new[0] / new[1]
    chats.mkdir(parents=True, exist_ok=True)
    copied = 0
    for path in (main / "claude-code-sessions" / old[0] / old[1]).glob("local_*.json"):
        if (chats / path.name).exists() or (chats / f"deleted_{path.stem[6:]}").exists():
            continue
        chat = read_json(path)
        if chat.get("permissionMode") == "bypassPermissions":
            chat["permissionMode"] = "default"
            chat.pop("bypassChosenInApp", None)
        write_json(chats / path.name, chat)
        copied += 1
    return f"app settings, sidebar and {copied} chats"


def stop(folder):
    """Ends the app of this profile and what it started. Closing its window only hides it."""
    powershell("Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'claude.exe', 'chatgpt.exe' "
               "-and $_.CommandLine -like \"*$env:DATA*\" -and $_.CommandLine -notlike '*--type=*' } | "
               "ForEach-Object { taskkill.exe /PID $_.ProcessId /T /F | Out-Null }; Start-Sleep 2; exit 0",
               DATA=str(folder / "data"))


def sync(app, name):
    folder = existing(app, name)
    stop(folder)
    done = sync_claude(folder) if app == "claude" else sync_chatgpt(folder)
    os.startfile(shortcut(app, name))
    print(f"{APPS[app]['title']} - {name} now has my {done}.")


def add(app, name):
    alias = ALIASES / APPS[app]["alias"]
    if not os.path.lexists(alias):
        ui.error(f"{APPS[app]['title']} from the Microsoft Store is not installed.")
        sys.exit(1)
    folder = profiles(app).get(name)
    if not folder:
        number = 2
        while (ROOT / app / str(number)).exists():
            number += 1
        folder = ROOT / app / str(number)
        folder.mkdir(parents=True)
    data = folder / "data"
    data.mkdir(exist_ok=True)
    write_icon(app, folder / "app.ico")

    target, arguments = str(alias), f'--user-data-dir="{data}"'
    if app == "chatgpt":
        if not (folder / "codex").exists():
            sync_codex(folder / "codex")
        # ChatGPT reads its two folders from variables, which a shortcut cannot set.
        start = folder / "start.vbs"
        start.write_text(
            'Set shell = CreateObject("WScript.Shell")\n'
            'Set variables = shell.Environment("Process")\n'
            f'variables("CODEX_HOME") = "{folder / "codex"}"\n'
            f'variables("CODEX_ELECTRON_USER_DATA_PATH") = "{data}"\n'
            f'shell.Run """{alias}"" --user-data-dir=""{data}""", 1, False\n', encoding="utf-16")
        target, arguments = str(Path(os.environ["SystemRoot"]) / "System32/wscript.exe"), f'"{start}"'
    powershell("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK);"
               "$s.TargetPath = $env:TARGET; $s.Arguments = $env:ARGUMENTS;"
               "$s.IconLocation = $env:ICON; $s.WorkingDirectory = $env:USERPROFILE; $s.Save()",
               LINK=str(shortcut(app, name)), TARGET=target, ARGUMENTS=arguments,
               ICON=str(folder / "app.ico"))
    (folder / "name.txt").write_text(name, encoding="utf-8")
    print(f"{shortcut(app, name).stem} is in the Start menu. Data: {folder}")


def existing(app, name):
    folder = profiles(app).get(name)
    if not folder:
        ui.error(f"There is no {APPS[app]['title']} - {name}. See app-profile list.")
        sys.exit(1)
    return folder


def rename(app, name, new):
    folder = existing(app, name)
    if new in profiles(app) or shortcut(app, new).exists():
        ui.error(f"{APPS[app]['title']} - {new} exists already.")
        sys.exit(1)
    shortcut(app, name).rename(shortcut(app, new))
    (folder / "name.txt").write_text(new, encoding="utf-8")
    print(f"{APPS[app]['title']} - {name} is now {APPS[app]['title']} - {new}.")


def remove(app, name):
    folder = existing(app, name)
    shortcut(app, name).unlink(missing_ok=True)
    print(f"The entry is gone. Its chats and sign-in are still in {folder}.")
    print("Add the same name again to bring it back, or delete that folder.")


def show():
    for app in APPS:
        print(f"{APPS[app]['title']}  (first profile, from the Store)")
        for name, folder in profiles(app).items():
            note = "" if shortcut(app, name).exists() else "  (not in the Start menu)"
            print(f"{APPS[app]['title']} - {name}  {folder}{note}")


def name_of(text):
    if not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f%]*[^<>:"/\\|?*\x00-\x1f%. ]', text):
        raise argparse.ArgumentTypeError("a name cannot hold < > : \" / \\ | ? * %, nor end in a dot")
    return text


def main():
    parser = argparse.ArgumentParser(prog="app-profile", description="Extra Claude and ChatGPT apps, "
                                     "each with its own sign-in and Start menu entry.")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("add", "rename", "sync", "remove"):
        sub = actions.add_parser(action)
        sub.add_argument("app", choices=APPS)
        sub.add_argument("name", type=name_of)
        if action == "rename":
            sub.add_argument("new", type=name_of)
    actions.add_parser("list")
    args = parser.parse_args()
    if args.action == "add":
        add(args.app, args.name)
    elif args.action == "rename":
        rename(args.app, args.name, args.new)
    elif args.action == "sync":
        sync(args.app, args.name)
    elif args.action == "remove":
        remove(args.app, args.name)
    else:
        show()


if __name__ == "__main__":
    main()
