#!/usr/bin/env python3
"""app-profile: extra Claude and ChatGPT apps in the Start menu, each with its own sign-in.

    app-profile add claude Work       adds "Claude - Work"
    app-profile add chatgpt 2         adds "ChatGPT - 2"
    app-profile rename claude 2 Work
    app-profile list
    app-profile remove claude Work    takes the entry away and keeps its data

The entry "Claude" or "ChatGPT" that the Store made stays the first profile. Data lies in
~/AppProfiles, outside AppData, because Windows shows a Store app a private copy of AppData.
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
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
    """config.toml without the parts that belong to the first profile."""
    kept, skip = [], False
    for line in text.splitlines(keepends=True):
        if line.startswith("["):
            skip = bool(OWN_TABLES.match(line))
        if not skip and not line.startswith("notify"):
            kept.append(line)
    return "".join(kept)


def prepare_codex(home):
    """A ChatGPT profile starts with my settings and shares my instructions and skills."""
    if home.exists():
        return
    home.mkdir()
    if (CODEX / "config.toml").exists():
        settings = codex_settings((CODEX / "config.toml").read_text(encoding="utf-8"))
        (home / "config.toml").write_text(settings, encoding="utf-8")
    for shared in ("AGENTS.md", "skills", "agents", "rules"):
        if (CODEX / shared).exists():
            (home / shared).symlink_to(CODEX / shared, target_is_directory=(CODEX / shared).is_dir())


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
        prepare_codex(folder / "codex")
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
    for action in ("add", "rename", "remove"):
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
    elif args.action == "remove":
        remove(args.app, args.name)
    else:
        show()


if __name__ == "__main__":
    main()
